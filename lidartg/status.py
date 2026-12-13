"""Central project-status store, written by the pipeline scripts themselves.

``project_status.json`` (project root) is the single source of truth for the
dashboard. Writers take a lock file and write atomically (temp file + replace),
so neither the monitor nor a concurrent script ever sees a half-written file.
The full activity history is also appended to ``logs/activity.jsonl``.

Phase status is only ever set to COMPLETED by a script that finished *and*
whose validation checks all passed; a failed check marks the phase FAILED.

Usage inside a script::

    with status.task("04_decode_packets.py", phase=3,
                     activity="Decoding RoboSense E1R MSOP packets",
                     inputs=["../e1r_....pcap"], outputs=["data/extracted/"]) as t:
        t.progress(done, total, "frame 120/3000")   # throttled, also heartbeats
        t.event("Decoded first packet successfully")
        t.stat("frames_decoded", 3000)
        t.check("all frames have 288 packets", ok, detail)
"""
from __future__ import annotations

import contextlib
import json
import os
import socket
import sys
import tempfile
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

from . import paths

STATUS_FILE = paths.PROJECT_ROOT / "project_status.json"
LOCK_FILE = paths.PROJECT_ROOT / "project_status.lock"
ACTIVITY_LOG = paths.LOGS / "activity.jsonl"
MAX_EVENTS = 1000
HEARTBEAT_S = 20
PROGRESS_WRITE_S = 5

PROJECT_NAME = "LiDAR Vehicle Detection and Tailgating Analysis"

# phase id -> (name, scripts whose successful run completes the phase)
PHASES: dict[int, tuple[str, list[str]]] = {
    1: ("Data discovery and inspection", ["01_inspect_data.py", "02_decompress.py"]),
    2: ("Sensor identification", ["03_identify_sensor.py"]),
    3: ("PCAP packet decoding", ["04_decode_packets.py", "04a_decoder_debug.py"]),
    4: ("Point-cloud generation", ["05_generate_frames.py"]),
    5: ("Representative frame analysis", ["06_analyze_frames.py"]),
    6: ("Point-cloud preprocessing", ["07_preprocess.py"]),
    7: ("Ground segmentation", ["08_ground_segmentation.py"]),
    8: ("3D object detection", ["09_detect_objects.py"]),
    9: ("Multi-object tracking", ["10_track_objects.py"]),
    10: ("Direction classification", ["11_direction_classification.py"]),
    11: ("Vehicle size classification", ["12_vehicle_classification.py"]),
    12: ("Direction-wise vehicle counting", ["13_vehicle_counting.py"]),
    13: ("Traffic analytics", ["13b_traffic_analytics.py"]),
    14: ("Tailgating analysis", ["14_tailgating_analysis.py"]),
    15: ("Validation and performance evaluation", ["16_validate.py"]),
    16: ("Final report generation", ["15_generate_report.py"]),
}

NOT_STARTED, IN_PROGRESS, COMPLETED, FAILED, BLOCKED = (
    "NOT_STARTED", "IN_PROGRESS", "COMPLETED", "FAILED", "BLOCKED")


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


# ----------------------------------------------------------------- storage
def _empty() -> dict:
    return {
        "project": {"name": PROJECT_NAME, "root": str(paths.PROJECT_ROOT),
                    "created": now_iso(), "start_time": None},
        "overall_status": "IDLE",
        "current": None,
        "last_success": None,
        "phases": {str(k): {"id": k, "name": v[0], "scripts": v[1], "status": NOT_STARTED,
                            "start": None, "end": None, "duration_s": None,
                            "outputs": [], "script_runs": {}, "checks": [], "message": None}
                   for k, v in PHASES.items()},
        "stats": {},
        "events": [],
        "errors": [],
        "warnings": [],
        "last_update": now_iso(),
        "heartbeat": now_iso(),
    }


@contextlib.contextmanager
def _locked(timeout: float = 15.0):
    t0 = time.time()
    while True:
        try:
            fd = os.open(LOCK_FILE, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()}".encode())
            os.close(fd)
            break
        except FileExistsError:
            try:  # break stale locks (holder crashed)
                if time.time() - LOCK_FILE.stat().st_mtime > 30:
                    LOCK_FILE.unlink(missing_ok=True)
                    continue
            except FileNotFoundError:
                continue
            if time.time() - t0 > timeout:
                raise TimeoutError("status lock busy")
            time.sleep(0.05)
    try:
        yield
    finally:
        LOCK_FILE.unlink(missing_ok=True)


def read() -> dict:
    """Read the status file; tolerant of missing/corrupt files."""
    for _ in range(20):
        try:
            with open(STATUS_FILE, "r", encoding="utf-8") as f:
                d = json.load(f)
            # forward-compat: make sure every phase exists
            base = _empty()
            for k, v in base["phases"].items():
                d.setdefault("phases", {}).setdefault(k, v)
            for k, v in base.items():
                d.setdefault(k, v)
            return d
        except FileNotFoundError:
            return _empty()
        except (json.JSONDecodeError, PermissionError):
            time.sleep(0.05)
    # Corrupt beyond retry: keep a copy, start fresh rather than crash
    try:
        STATUS_FILE.replace(STATUS_FILE.with_suffix(".corrupt.json"))
    except OSError:
        pass
    return _empty()


def _write(d: dict) -> None:
    d["last_update"] = now_iso()
    fd, tmp = tempfile.mkstemp(dir=STATUS_FILE.parent, prefix=".status_", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1, default=str)
    for i in range(50):  # Windows: replace fails while a reader holds the file open
        try:
            os.replace(tmp, STATUS_FILE)
            return
        except PermissionError:
            time.sleep(0.05)
    os.unlink(tmp)
    raise PermissionError("could not replace status file")


def update(fn) -> dict:
    """Apply fn(status_dict) under the lock and write atomically."""
    with _locked():
        d = read()
        fn(d)
        _write(d)
        return d


def _append_event(d: dict, msg: str, level: str = "info", source: str | None = None, **extra) -> None:
    ev = {"t": now_iso(), "level": level, "msg": msg,
          "source": source or (d.get("current") or {}).get("script") or "pipeline", **extra}
    d["events"].append(ev)
    d["events"] = d["events"][-MAX_EVENTS:]
    try:
        paths.LOGS.mkdir(parents=True, exist_ok=True)
        with open(ACTIVITY_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(ev) + "\n")
    except OSError:
        pass


def recompute_overall(d: dict) -> None:
    ph = d["phases"].values()
    done = sum(p["status"] == COMPLETED for p in ph)
    d["progress"] = {"completed_phases": done, "total_phases": len(PHASES),
                     "percent": round(100.0 * done / len(PHASES), 1),
                     "basis": "phases whose scripts ran and passed validation / 16"}
    working_tasks = [t for t in ((d.get("tasks") or {}).get("tasks") or {}).values()
                     if t.get("status") == "IN_PROGRESS" and t.get("agent") != "ORCH"]
    if (d.get("current") and d["current"].get("state") == "RUNNING") or d.get("active"):
        d["overall_status"] = "RUNNING"
    elif working_tasks and done < len(PHASES):
        d["overall_status"] = "AGENTS_WORKING"
    elif done == len(PHASES):
        d["overall_status"] = "COMPLETED"
    elif any(p["status"] in (FAILED, BLOCKED) for p in ph):
        d["overall_status"] = "BLOCKED"
    else:
        d["overall_status"] = "IDLE"


# -------------------------------------------------------------- public API
def event(msg: str, level: str = "info", source: str | None = None, **extra) -> None:
    def f(d):
        _append_event(d, msg, level, source, **extra)
        if level == "warning":
            d["warnings"].append({"t": now_iso(), "msg": msg, "source": source})
            d["warnings"] = d["warnings"][-200:]
    update(f)


def set_stats(**kv) -> None:
    def f(d):
        d["stats"].update(kv)
        d["stats"]["_updated"] = now_iso()
    update(f)


def set_phase(phase: int, state: str, message: str | None = None) -> None:
    """Manual override, e.g. BLOCKED with reason (never used to fake COMPLETED)."""
    if state == COMPLETED:
        raise ValueError("phases are only completed by a validated script run")

    def f(d):
        p = d["phases"][str(phase)]
        p["status"], p["message"] = state, message
        _append_event(d, f"Phase {phase} ({p['name']}) set to {state}: {message}",
                      "warning" if state in (BLOCKED, FAILED) else "info", "manual")
        recompute_overall(d)
    update(f)


SUGGESTIONS = [
    (ModuleNotFoundError, "Install the missing package (pip install -r requirements.txt) and re-run the script."),
    (FileNotFoundError, "A required input is missing; run the preceding pipeline script(s) first."),
    (MemoryError, "Reduce batch/chunk size in configs, or process fewer frames at once."),
    (PermissionError, "A file is locked by another program (viewer/editor); close it and re-run."),
    (KeyboardInterrupt, "Run was interrupted by the user; re-run the script to resume."),
]


def suggestion_for(exc: BaseException) -> str:
    for cls, s in SUGGESTIONS:
        if isinstance(exc, cls):
            return s
    return "Inspect the traceback in logs/<script>.log, fix the cause and re-run this script."


class Task:
    def __init__(self, script, phase, activity, inputs=None, outputs=None):
        self.script, self.phase, self.activity = script, phase, activity
        self.inputs, self.outputs = list(inputs or []), list(outputs or [])
        self.checks: list[dict] = []
        self.incomplete_msg: str | None = None
        self.t0 = time.time()
        self._last_prog = 0.0
        self._stop = threading.Event()
        self._hb = threading.Thread(target=self._heartbeat, daemon=True)

    # -- lifecycle
    def start(self):
        def f(d):
            if d["project"].get("start_time") is None:
                d["project"]["start_time"] = now_iso()
            p = d["phases"][str(self.phase)]
            if p["status"] != IN_PROGRESS:
                p["start"] = now_iso()
            p["status"], p["end"], p["duration_s"], p["message"] = IN_PROGRESS, None, None, None
            p["checks"] = [c for c in p["checks"] if c.get("script") != self.script]
            p["script_runs"][self.script] = {"state": "RUNNING", "start": now_iso()}
            d["current"] = {"script": self.script, "phase": self.phase, "phase_name": p["name"],
                            "activity": self.activity, "inputs": self.inputs, "outputs": self.outputs,
                            "pid": os.getpid(), "host": socket.gethostname(), "state": "RUNNING",
                            "start": now_iso(), "progress": None,
                            "message": "RUNNING — INTERNAL PROGRESS NOT AVAILABLE",
                            "heartbeat": now_iso()}
            d.setdefault("active", {})[str(os.getpid())] = d["current"]
            d["heartbeat"] = now_iso()
            _append_event(d, f"Started {self.script}: {self.activity}", source=self.script)
            recompute_overall(d)
        update(f)
        self._hb.start()
        return self

    def _heartbeat(self):
        while not self._stop.wait(HEARTBEAT_S):
            def f(d):
                if d.get("current") and d["current"].get("pid") == os.getpid():
                    d["current"]["heartbeat"] = now_iso()
                a = d.get("active", {}).get(str(os.getpid()))
                if a:
                    a["heartbeat"] = now_iso()
                d["heartbeat"] = now_iso()
            try:
                update(f)
            except Exception:  # never let monitoring break processing
                pass

    def progress(self, done: int | float | None, total: int | float | None, msg: str = "", force=False):
        if not force and time.time() - self._last_prog < PROGRESS_WRITE_S:
            return
        self._last_prog = time.time()

        def f(d):
            pct = None if not total else round(100.0 * done / total, 1)
            for c in (d.get("current") or {}, d.get("active", {}).get(str(os.getpid())) or {}):
                if c.get("pid") != os.getpid():
                    continue
                c["progress"] = {"done": done, "total": total, "percent": pct}
                c["message"] = msg or (f"{done}/{total}" if total else "RUNNING — INTERNAL PROGRESS NOT AVAILABLE")
                c["heartbeat"] = d["heartbeat"] = now_iso()
        try:
            update(f)
        except Exception:
            pass

    def event(self, msg, level="info", **extra):
        event(msg, level, self.script, **extra)

    def stat(self, key, value):
        set_stats(**{key: value})

    def output(self, path):
        self.outputs.append(str(path))

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        self.checks.append({"script": self.script, "name": name, "ok": bool(ok), "detail": str(detail)})
        if not ok:
            self.event(f"Validation check failed: {name} ({detail})", "warning")
        return ok

    def incomplete(self, msg: str):
        """Finish successfully but leave the phase IN_PROGRESS (partial run)."""
        self.incomplete_msg = msg

    # -- end states
    def _finish(self, state: str, err: BaseException | None = None):
        self._stop.set()
        dur = time.time() - self.t0
        failed_checks = [c for c in self.checks if not c["ok"]]

        def f(d):
            p = d["phases"][str(self.phase)]
            run = p["script_runs"].setdefault(self.script, {})
            run.update({"state": state, "end": now_iso(), "duration_s": round(dur, 1)})
            p["checks"] = [c for c in p["checks"] if c.get("script") != self.script] + self.checks
            p["outputs"] = sorted(set(p["outputs"]) | {str(o) for o in self.outputs})
            if state == COMPLETED and not failed_checks and self.incomplete_msg:
                run["state"] = "PARTIAL"
                p["status"], p["message"] = IN_PROGRESS, self.incomplete_msg
                d["last_success"] = {"t": now_iso(), "script": self.script, "msg": self.incomplete_msg}
                _append_event(d, f"{self.script} finished a partial run in {dur:.1f} s: {self.incomplete_msg}",
                              source=self.script)
            elif state == COMPLETED and not failed_checks:
                remaining = [s for s in p["scripts"] if p["script_runs"].get(s, {}).get("state") != COMPLETED]
                if remaining:
                    p["status"] = IN_PROGRESS
                    p["message"] = f"waiting for: {', '.join(remaining)}"
                else:
                    p["status"], p["end"] = COMPLETED, now_iso()
                    try:
                        p["duration_s"] = round(
                            (datetime.fromisoformat(p["end"]) - datetime.fromisoformat(p["start"])).total_seconds(), 1)
                    except Exception:
                        p["duration_s"] = round(dur, 1)
                d["last_success"] = {"t": now_iso(), "script": self.script, "msg": self.activity}
                for e in d["errors"]:  # earlier failures of this script are now resolved
                    if e.get("script") == self.script and not e.get("resolved"):
                        e["resolved"] = now_iso()
                _append_event(d, f"Completed {self.script} in {dur:.1f} s", source=self.script)
            else:
                p["status"], p["end"] = FAILED, now_iso()
                if err is not None:
                    msg = f"{type(err).__name__}: {err}"
                    sug = suggestion_for(err)
                else:
                    msg = "validation failed: " + "; ".join(c["name"] for c in failed_checks)
                    sug = "Review the failed validation checks and the script log before continuing."
                p["message"] = msg
                d["errors"].append({"t": now_iso(), "script": self.script, "phase": self.phase,
                                    "error": msg, "suggestion": sug,
                                    "traceback": "".join(traceback.format_exception(err))[-3000:] if err else None})
                d["errors"] = d["errors"][-100:]
                _append_event(d, f"FAILED {self.script}: {msg}", "error", self.script)
            d.setdefault("active", {}).pop(str(os.getpid()), None)
            if d.get("current") and d["current"].get("pid") == os.getpid():
                d["current"] = next(iter(d["active"].values()), None)
            recompute_overall(d)
        update(f)
        if state == COMPLETED and failed_checks:
            print(f"[status] {self.script}: validation failed -> phase marked FAILED", file=sys.stderr)


@contextlib.contextmanager
def task(script: str, phase: int, activity: str, inputs=None, outputs=None):
    t = Task(script, phase, activity, inputs, outputs).start()
    try:
        yield t
    except BaseException as e:
        t._finish(FAILED, e)
        raise
    else:
        t._finish(COMPLETED)


# ------------------------------------------------------------------ CLI
def _cli(argv):
    import argparse
    ap = argparse.ArgumentParser(description="Record status events from the shell / Claude session")
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("event")
    e.add_argument("msg")
    e.add_argument("--level", default="info", choices=["info", "warning", "error"])
    e.add_argument("--source", default="claude-session")
    b = sub.add_parser("block")
    b.add_argument("phase", type=int)
    b.add_argument("reason")
    sub.add_parser("show")
    a = ap.parse_args(argv)
    if a.cmd == "event":
        event(a.msg, a.level, a.source)
    elif a.cmd == "block":
        set_phase(a.phase, BLOCKED, a.reason)
    else:
        d = read()
        print(json.dumps({k: d[k] for k in ("overall_status", "current", "progress") if k in d}, indent=1))


if __name__ == "__main__":
    _cli(sys.argv[1:])
