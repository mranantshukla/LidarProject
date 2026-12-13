"""Shared agent registry + task queue (agents/agent_registry.json, agents/task_queue.json).

Every agent updates its tasks through this module (CLI below). State is also
mirrored into project_status.json (keys "agents" and "tasks") so the live
dashboard shows it. A task can only be marked COMPLETED when every output path
it lists exists on disk (code written is not enough).

CLI (run from the project root):
  python -m lidartg.agents start  T09 --agent A3 --note "running detector on all frames"
  python -m lidartg.agents done   T09 --agent A3 --outputs outputs/detections/detections.csv --note "..."
  python -m lidartg.agents fail   T09 --agent A3 --error "..." --next "..."
  python -m lidartg.agents block  T10 --agent A4 --error "waiting for detections.csv" --next "..."
  python -m lidartg.agents note   A3 "short progress message"
  python -m lidartg.agents report A3 path/to/report.md     (copies into agents/agent_reports/)
  python -m lidartg.agents show
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

from . import paths, status

AGENTS_DIR = paths.PROJECT_ROOT / "agents"
REGISTRY = AGENTS_DIR / "agent_registry.json"
QUEUE = AGENTS_DIR / "task_queue.json"
REPORTS = AGENTS_DIR / "agent_reports"
STATES = ("NOT_STARTED", "ASSIGNED", "IN_PROGRESS", "COMPLETED", "BLOCKED", "FAILED")


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _save(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=1), encoding="utf-8")
    for _ in range(50):
        try:
            os.replace(tmp, p)
            return
        except PermissionError:
            import time
            time.sleep(0.05)


def _mirror(reg, q) -> None:
    def f(d):
        d["agents"] = reg
        d["tasks"] = q
    status.update(f)


def transact(fn):
    """Apply fn(registry, queue) under the status lock, save both, mirror to status."""
    with status._locked():
        reg = _load(REGISTRY, {"agents": {}})
        q = _load(QUEUE, {"tasks": {}})
        out = fn(reg, q)
        _save(REGISTRY, reg)
        _save(QUEUE, q)
        d = status.read()
        d["agents"], d["tasks"] = reg, q
        status._write(d)
    return out


def _agent_state(reg, q, aid):
    ts = [t for t in q["tasks"].values() if t.get("agent") == aid]
    a = reg["agents"].setdefault(aid, {"id": aid})
    if any(t["status"] == "IN_PROGRESS" for t in ts):
        a["state"] = "WORKING"
    elif any(t["status"] in ("BLOCKED", "FAILED") for t in ts):
        a["state"] = "BLOCKED"
    elif ts and all(t["status"] == "COMPLETED" for t in ts):
        a["state"] = "DONE"
    else:
        a["state"] = "IDLE"
    a["tasks_total"] = len(ts)
    a["tasks_completed"] = sum(t["status"] == "COMPLETED" for t in ts)
    a["last_seen"] = status.now_iso()


def set_task(tid, state, agent=None, note=None, outputs=None, error=None, next_action=None):
    if state not in STATES:
        raise ValueError(state)

    def f(reg, q):
        t = q["tasks"].get(tid)
        if t is None:
            raise KeyError(f"unknown task {tid}")
        if state == "COMPLETED":
            outs = list(outputs or t.get("outputs") or [])
            missing = [o for o in outs if not paths.resolve(o).exists()]
            if not outs:
                raise ValueError("COMPLETED requires at least one existing output path (--outputs)")
            if missing:
                raise FileNotFoundError(f"cannot complete {tid}: outputs missing: {missing}")
            t["outputs"] = outs
        elif outputs:
            t["outputs"] = list(outputs)
        now = status.now_iso()
        if state == "IN_PROGRESS" and not t.get("start"):
            t["start"] = now
        if state in ("COMPLETED", "FAILED"):
            t["end"] = now
        t["status"] = state
        if agent:
            t["agent"] = agent
        if note:
            t["note"] = note
        if error is not None:
            t["error"] = error
        if next_action is not None:
            t["next_action"] = next_action
        t["updated"] = now
        _agent_state(reg, q, t["agent"])
        reg["agents"][t["agent"]]["current"] = t["title"] if state == "IN_PROGRESS" else reg["agents"][t["agent"]].get("current")
        if note:
            reg["agents"][t["agent"]]["last_note"] = note
        return t
    t = transact(f)
    lvl = {"FAILED": "error", "BLOCKED": "warning"}.get(state, "info")
    status.event(f"[{t['agent']}] task {tid} -> {state}: {t['title']}" + (f" ({note or error})" if (note or error) else ""),
                 lvl, source=f"agent {t['agent']}")
    return t


def note(aid, msg):
    def f(reg, q):
        reg["agents"].setdefault(aid, {"id": aid})["last_note"] = msg
        reg["agents"][aid]["last_seen"] = status.now_iso()
    transact(f)
    status.event(f"[{aid}] {msg}", source=f"agent {aid}")


def add_report(aid, src):
    REPORTS.mkdir(parents=True, exist_ok=True)
    dst = REPORTS / f"{aid}_{status.now_iso()[:19].replace(':', '')}_{Path(src).name}"
    shutil.copyfile(paths.resolve(src), dst)

    def f(reg, q):
        reg["agents"].setdefault(aid, {"id": aid}).setdefault("reports", []).append(str(dst.relative_to(paths.PROJECT_ROOT)))
    transact(f)
    return dst


def _cli(argv):
    import argparse
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("start", "done", "fail", "block", "assign"):
        s = sub.add_parser(name)
        s.add_argument("task")
        s.add_argument("--agent")
        s.add_argument("--note")
        s.add_argument("--outputs", nargs="*")
        s.add_argument("--error")
        s.add_argument("--next", dest="next_action")
    n = sub.add_parser("note")
    n.add_argument("agent")
    n.add_argument("msg")
    r = sub.add_parser("report")
    r.add_argument("agent")
    r.add_argument("path")
    sub.add_parser("show")
    a = ap.parse_args(argv)
    m = {"start": "IN_PROGRESS", "done": "COMPLETED", "fail": "FAILED", "block": "BLOCKED", "assign": "ASSIGNED"}
    try:
        if a.cmd in m:
            t = set_task(a.task, m[a.cmd], a.agent, a.note, a.outputs, a.error, a.next_action)
            print(f"{a.task}: {t['status']}")
        elif a.cmd == "note":
            note(a.agent, a.msg)
        elif a.cmd == "report":
            print(add_report(a.agent, a.path))
        else:
            q = _load(QUEUE, {"tasks": {}})
            for tid, t in q["tasks"].items():
                print(f"{tid:5s} {t['agent']:4s} {t['status']:12s} {t['title']}")
    except (KeyError, ValueError, FileNotFoundError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    _cli(sys.argv[1:])
