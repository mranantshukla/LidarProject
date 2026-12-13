"""Block until project files exist (for agents waiting on upstream outputs).

Run it with the Bash tool's run_in_background so you are notified when it exits:
    python scripts/wait_for.py outputs/detections/detections.csv --timeout 5400
    python scripts/wait_for.py --task T09 T10      # wait until these tasks are COMPLETED in the queue
Exit 0 when all paths exist and are unchanged for --settle seconds (and all --task tasks are
COMPLETED), 1 on timeout, 2 if a waited-for task is FAILED.
"""
import _bootstrap  # noqa: F401
import argparse
import sys
import time

from lidartg import paths


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--task", nargs="*", default=[])
    ap.add_argument("--timeout", type=float, default=3600)
    ap.add_argument("--settle", type=float, default=10)
    a = ap.parse_args()
    ps = [paths.resolve(p) for p in a.paths]
    t0 = time.time()
    last = None
    stable_since = None
    import json
    qf = paths.PROJECT_ROOT / "agents" / "task_queue.json"
    while time.time() - t0 < a.timeout:
        if a.task:
            try:
                q = json.loads(qf.read_text(encoding="utf-8"))["tasks"]
            except (OSError, ValueError, KeyError):
                time.sleep(5)
                continue
            st = {t: q.get(t, {}).get("status") for t in a.task}
            if any(v == "FAILED" for v in st.values()):
                print("task failed:", st)
                return 2
            if not all(v == "COMPLETED" for v in st.values()):
                time.sleep(5)
                continue
        if all(p.exists() for p in ps):
            sig = [(p.stat().st_size, p.stat().st_mtime) for p in ps]
            if sig == last:
                if time.time() - stable_since >= a.settle:
                    print("ready:", *a.paths)
                    return 0
            else:
                last, stable_since = sig, time.time()
        time.sleep(5)
    print("timeout waiting for:", [str(p) for p in ps if not p.exists()])
    return 1


if __name__ == "__main__":
    sys.exit(main())
