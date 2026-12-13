"""Live project tracker: local Flask server + background monitor.

    python monitor.py            # http://127.0.0.1:8765
    python monitor.py --port 9000

Reads project_status.json (written by the pipeline scripts through
lidartg/status.py), and adds live information it collects itself:
running pipeline processes (psutil), GPU (nvidia-smi), the project file tree
(metadata only via os.scandir - file contents are never read, the 1 GB pcap
is only stat()-ed), and detection of crashed runs (dead PID / stale heartbeat).

It never starts, stops or restarts pipeline jobs and never edits results.
Binds to localhost only.
"""
from __future__ import annotations

import argparse
import logging
import os
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import psutil  # noqa: E402
from flask import Flask, jsonify, send_from_directory  # noqa: E402

from lidartg import paths, status  # noqa: E402

DASH = ROOT / "dashboard"
SCAN_INTERVAL_S = 30
STALE_HEARTBEAT_S = 180
SKIP_DIRS = {"__pycache__", ".git", ".pytest_cache", "node_modules", ".ipynb_checkpoints"}

log = logging.getLogger("monitor")


def setup_logging():
    paths.LOGS.mkdir(parents=True, exist_ok=True)
    h = RotatingFileHandler(paths.LOGS / "monitor.log", maxBytes=2_000_000, backupCount=2, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.setLevel(logging.INFO)
    log.addHandler(h)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    log.addHandler(sh)


# ------------------------------------------------------------ file monitor
def categorize(rel: str) -> str:
    r = rel.replace("\\", "/")
    ext = os.path.splitext(r)[1].lower()
    if r.startswith("logs/"):
        return "Logs"
    if r.startswith("configs/") or ext in (".yaml", ".yml", ".toml", ".ini"):
        return "Configuration"
    if ext == ".py":
        return "Python scripts"
    if r.startswith("outputs/visualizations/") or ext in (".png", ".jpg", ".gif", ".mp4", ".html") and r.startswith("outputs/"):
        return "Visualizations"
    if r.startswith("outputs/detections/"):
        return "Detection outputs"
    if r.startswith("outputs/tracking/"):
        return "Tracking outputs"
    if r.startswith("outputs/traffic_analytics/"):
        return "Traffic analytics"
    if r.startswith("outputs/reports/"):
        return "Reports"
    if r.startswith("data/"):
        return "Point clouds & data"
    if r.startswith("dashboard/"):
        return "Dashboard"
    return "Other"


class FileMonitor:
    def __init__(self):
        self.prev: dict[str, tuple[int, float]] = {}
        self.first_seen: dict[str, float] = {}
        self.snapshot: dict = {"files": [], "scanned": None, "counts": {}}
        self.started = time.time()

    def scan(self):
        cur: dict[str, tuple[int, float]] = {}
        stack = [ROOT]
        while stack:
            d = stack.pop()
            try:
                with os.scandir(d) as it:
                    for e in it:
                        if e.name in SKIP_DIRS or e.name.startswith(".status_") or e.name.endswith(".lock"):
                            continue
                        if e.is_dir(follow_symlinks=False):
                            stack.append(e.path)
                        elif e.is_file(follow_symlinks=False):
                            st = e.stat()
                            cur[os.path.relpath(e.path, ROOT).replace("\\", "/")] = (st.st_size, st.st_mtime)
            except OSError:
                continue
        now = time.time()
        files = []
        for rel, (size, mt) in cur.items():
            if rel not in self.first_seen:
                self.first_seen[rel] = now if self.prev else mt
            p = self.prev.get(rel)
            changing = (p is not None and p != (size, mt)) or (now - mt < 10)
            files.append({"path": rel, "name": os.path.basename(rel), "dir": os.path.dirname(rel) or ".",
                          "category": categorize(rel), "size": size,
                          "mtime": datetime.fromtimestamp(mt).astimezone().isoformat(timespec="seconds"),
                          "mtime_epoch": mt,
                          "state": "being written" if changing else "complete",
                          "new_since_monitor_start": self.first_seen[rel] >= self.started})
        files.sort(key=lambda f: -f["mtime_epoch"])
        counts: dict[str, dict] = {}
        for f in files:
            c = counts.setdefault(f["category"], {"files": 0, "bytes": 0})
            c["files"] += 1
            c["bytes"] += f["size"]
        self.prev = cur
        self.snapshot = {"files": files, "scanned": status.now_iso(), "counts": counts, "total_files": len(files)}


# --------------------------------------------------------- process monitor
class ProcMonitor:
    def __init__(self):
        self.cache: dict[int, psutil.Process] = {}
        self.gpu = {"available": None, "checked": 0}

    def processes(self):
        out = []
        me = os.getpid()
        alive = set()
        for p in psutil.process_iter(["pid", "name", "cmdline", "create_time"]):
            try:
                name = (p.info["name"] or "").lower()
                if "python" not in name:
                    continue
                cmd = " ".join(p.info["cmdline"] or [])
                c = cmd.replace("\\", "/")
                is_pipeline = "lidar_tailgating" in c or "scripts/" in c or "lidartg" in c
                if p.pid == me:
                    role = "monitor (this dashboard server)"
                elif is_pipeline and "monitor.py" not in cmd:
                    role = "pipeline"
                else:
                    continue
                proc = self.cache.get(p.pid)
                if proc is None:
                    proc = p
                    proc.cpu_percent(None)  # prime
                    self.cache[p.pid] = proc
                alive.add(p.pid)
                with proc.oneshot():
                    script = next((os.path.basename(a) for a in (p.info["cmdline"] or []) if a.endswith(".py")), cmd[:80])
                    out.append({
                        "pid": p.pid, "role": role, "script": script, "cmdline": cmd[-200:],
                        "status": proc.status(),
                        "running_s": round(time.time() - p.info["create_time"], 1),
                        "cpu_percent": round(proc.cpu_percent(None), 1),
                        "rss_mb": round(proc.memory_info().rss / 2**20, 1),
                        "threads": proc.num_threads(),
                    })
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
        for pid in list(self.cache):
            if pid not in alive:
                del self.cache[pid]
        return out

    def gpus(self):
        if time.time() - self.gpu["checked"] < 25:
            return self.gpu
        self.gpu["checked"] = time.time()
        try:
            r = subprocess.run(["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
                                "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5)
            if r.returncode != 0:
                raise RuntimeError(r.stderr.strip())
            g = []
            for line in r.stdout.strip().splitlines():
                n, u, mu, mt, tc = [x.strip() for x in line.split(",")]
                g.append({"name": n, "util_percent": float(u), "mem_used_mb": float(mu),
                          "mem_total_mb": float(mt), "temp_c": float(tc)})
            self.gpu = {"available": True, "gpus": g, "checked": self.gpu["checked"], "source": "nvidia-smi"}
        except Exception as e:  # noqa: BLE001
            self.gpu = {"available": False, "reason": f"GPU monitoring unavailable: {e}", "checked": self.gpu["checked"]}
        return self.gpu


# --------------------------------------------------- crash / stale detection
def check_liveness(s: dict) -> list[dict]:
    notes = []
    entries = list((s.get("active") or {}).values())
    cur = s.get("current")
    if cur and cur.get("pid") not in [e.get("pid") for e in entries]:
        entries.append(cur)
    for e in entries:
        notes += _check_one(e)
    return notes


def _check_one(cur: dict) -> list[dict]:
    notes = []
    if not cur or cur.get("state") != "RUNNING":
        return notes
    pid = cur.get("pid")
    if cur.get("host") not in (None, socket.gethostname()):
        return notes
    alive = False
    try:
        alive = psutil.pid_exists(pid) and "python" in psutil.Process(pid).name().lower()
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        alive = psutil.pid_exists(pid)
    if not alive:
        script, phase = cur.get("script"), cur.get("phase")
        log.warning("process %s (%s) is gone but status says RUNNING -> marking FAILED", pid, script)

        def f(d):
            act = d.setdefault("active", {})
            c = act.get(str(pid)) or d.get("current")
            if not c or c.get("pid") != pid:
                return
            act.pop(str(pid), None)
            p = d["phases"][str(phase)]
            p["status"], p["end"] = status.FAILED, status.now_iso()
            p["message"] = "process terminated unexpectedly (no completion recorded)"
            p["script_runs"].setdefault(script, {}).update({"state": status.FAILED, "end": status.now_iso()})
            d["errors"].append({"t": status.now_iso(), "script": script, "phase": phase,
                                "error": f"Process {pid} terminated unexpectedly while running {script}",
                                "suggestion": "Check logs/<script>.log for the last messages, then re-run the script "
                                              "(it was not restarted automatically).",
                                "traceback": None})
            status._append_event(d, f"Detected unexpected termination of {script} (pid {pid})", "error", "monitor")
            if d.get("current") and d["current"].get("pid") == pid:
                d["current"] = next(iter(act.values()), None)
            status.recompute_overall(d)
        status.update(f)
        notes.append({"level": "error", "msg": f"{script} (pid {pid}) terminated unexpectedly"})
    else:
        try:
            hb = datetime.fromisoformat(cur.get("heartbeat"))
            age = (datetime.now().astimezone() - hb).total_seconds()
            if age > STALE_HEARTBEAT_S:
                notes.append({"level": "warning",
                              "msg": f"{cur.get('script')} heartbeat is {age:.0f} s old (process alive; may be stuck)"})
        except Exception:  # noqa: BLE001
            pass
    return notes


# ---------------------------------------------------------------- app
def create_app():
    app = Flask(__name__, static_folder=None)
    fm, pm = FileMonitor(), ProcMonitor()
    state = {"live_notes": [], "monitor_start": status.now_iso()}
    lock = threading.Lock()

    def loop():
        while True:
            try:
                with lock:
                    fm.scan()
                    state["live_notes"] = check_liveness(status.read())
            except Exception as e:  # noqa: BLE001
                log.exception("monitor loop error: %s", e)
            time.sleep(SCAN_INTERVAL_S)

    threading.Thread(target=loop, daemon=True).start()

    @app.route("/")
    def index():
        return send_from_directory(DASH, "index.html")

    @app.route("/<path:fn>")
    def static_files(fn):
        if fn not in ("style.css", "app.js"):
            return ("not found", 404)
        return send_from_directory(DASH, fn)

    @app.route("/api/status")
    def api_status():
        s = status.read()
        status.recompute_overall(s)
        with lock:
            notes = list(state["live_notes"]) + check_liveness(s)
            files = fm.snapshot
        procs = pm.processes()
        cfg_input = None
        try:
            import yaml
            cfgp = yaml.safe_load(open(paths.CONFIGS / "sensor_config.yaml", encoding="utf-8"))
            ip = paths.resolve(cfgp["input_pcap"])
            st = ip.stat()  # metadata only; never read
            cfg_input = {"path": str(ip), "size": st.st_size,
                         "mtime": datetime.fromtimestamp(st.st_mtime).astimezone().isoformat(timespec="seconds")}
        except Exception:  # noqa: BLE001
            pass
        pipeline_running = [p for p in procs if p["role"] == "pipeline"]
        st_overall = s.get("overall_status")
        if st_overall == "RUNNING" and not pipeline_running and not s.get("current"):
            st_overall = "IDLE"
        return jsonify({
            "status": s, "overall_status": st_overall,
            "live": {"notes": notes, "processes": procs, "gpu": pm.gpus(), "files": files,
                     "input_pcap": cfg_input, "server_time": status.now_iso(),
                     "monitor_start": state["monitor_start"], "refresh_interval_s": 60},
        })

    @app.route("/api/health")
    def health():
        return jsonify({"ok": True, "time": status.now_iso()})

    return app


def port_in_use(port):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    setup_logging()
    print(f"[monitor] project root: {ROOT}")
    url = f"http://127.0.0.1:{a.port}/"
    if port_in_use(a.port):
        print(f"[monitor] a server is already listening on {url} - not starting a duplicate.")
        return
    if not status.STATUS_FILE.exists():
        status.update(lambda d: status.recompute_overall(d))
        log.info("initialised %s", status.STATUS_FILE)
    log.info("dashboard: %s (localhost only; Ctrl+C to stop)", url)
    create_app().run(host="127.0.0.1", port=a.port, debug=False, use_reloader=False, threaded=True)


if __name__ == "__main__":
    main()
