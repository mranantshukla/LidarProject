"""Diagnose project activity; used by the orchestrator's periodic self-check.

Prints a verdict:
  COMPLETE        all 16 phases completed and validated
  RUNNING         a pipeline script is executing (live PID)
  AGENTS_WORKING  agents have IN_PROGRESS tasks and reported recently
  STALLED         agents have IN_PROGRESS tasks but no activity for > --stale-min minutes
  IDLE            nothing running, nothing in progress, project incomplete -> needs action
plus the reasons (failed phases, blocked tasks, next runnable stage). Read-only.
Exit code 0 for COMPLETE/RUNNING/AGENTS_WORKING, 3 for IDLE/STALLED.
"""
import _bootstrap  # noqa: F401
import argparse
import json
import sys
from datetime import datetime

import psutil

from lidartg import status


def age_min(iso):
    try:
        return (datetime.now().astimezone() - datetime.fromisoformat(iso)).total_seconds() / 60
    except Exception:  # noqa: BLE001
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stale-min", type=float, default=25)
    a = ap.parse_args()
    s = status.read()
    phases = s["phases"]
    done = [k for k, p in phases.items() if p["status"] == "COMPLETED"]
    failed = [(k, p["name"], p.get("message")) for k, p in phases.items() if p["status"] in ("FAILED", "BLOCKED")]
    active = []
    for e in (s.get("active") or {}).values():
        if psutil.pid_exists(e.get("pid", -1)):
            active.append(f"{e['script']} (pid {e['pid']}, heartbeat {age_min(e.get('heartbeat')):.1f} min ago)")
    tasks = (s.get("tasks") or {}).get("tasks") or {}
    agents = (s.get("agents") or {}).get("agents") or {}
    inprog = [t for t in tasks.values() if t["status"] == "IN_PROGRESS" and t["agent"] != "ORCH"]
    blocked = [t for t in tasks.values() if t["status"] in ("BLOCKED", "FAILED")]
    last_ev = s["events"][-1] if s.get("events") else None
    ev_age = age_min(last_ev["t"]) if last_ev else None
    agent_age = {a_: age_min(g.get("last_seen")) for a_, g in agents.items() if g.get("last_seen")}
    recent_agents = [t["agent"] for t in inprog if (agent_age.get(t["agent"]) or 1e9) < a.stale_min]

    if len(done) == len(phases):
        verdict = "COMPLETE"
    elif active:
        verdict = "RUNNING"
    elif inprog and (recent_agents or (ev_age is not None and ev_age < a.stale_min)):
        verdict = "AGENTS_WORKING"
    elif inprog:
        verdict = "STALLED"
    else:
        verdict = "IDLE"
    out = {
        "verdict": verdict, "phases_completed": f"{len(done)}/{len(phases)}",
        "running_scripts": active,
        "agents_in_progress": sorted({t["agent"] for t in inprog}),
        "agent_last_seen_min": {k: round(v, 1) for k, v in agent_age.items() if v is not None},
        "last_event": {"age_min": round(ev_age, 1) if ev_age is not None else None,
                       "msg": last_ev["msg"][:160] if last_ev else None},
        "failed_or_blocked_phases": failed,
        "blocked_or_failed_tasks": [(t["id"], t["agent"], t.get("error")) for t in blocked],
        "next_incomplete_phases": [f"{k}: {p['name']} ({p['status']})" for k, p in phases.items()
                                   if p["status"] != "COMPLETED"][:4],
    }
    print(json.dumps(out, indent=1))
    return 0 if verdict in ("COMPLETE", "RUNNING", "AGENTS_WORKING") else 3


if __name__ == "__main__":
    sys.exit(main())
