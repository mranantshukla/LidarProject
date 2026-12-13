"""End-to-end pipeline runner with checkpoint / resume.

    python run_pipeline.py                 # run every stage that is not yet completed+validated
    python run_pipeline.py --from 09       # (re)start from a stage, then continue
    python run_pipeline.py --only 13 13b   # run selected stages
    python run_pipeline.py --force         # re-run everything (outputs are regenerated)
    python run_pipeline.py --list          # show stages and their recorded state

A stage is skipped (resume) when its phase is COMPLETED in project_status.json
*and* all of its key outputs exist. Each stage runs as a subprocess so a crash
is isolated; the status system records the failure and the runner stops,
leaving every completed stage's outputs untouched. Checkpoint records are
written to checkpoints/pipeline_runs.jsonl.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from lidartg import paths, status  # noqa: E402

# (stage id, script, phase, key outputs proving completion, extra args)
STAGES = [
    ("01", "01_inspect_data.py", 1, ["outputs/reports/01_file_inspection.json", "data/extracted/packet_index.npz"], []),
    ("02", "02_decompress.py", 1, ["outputs/reports/02_decompress.json"], []),
    ("03", "03_identify_sensor.py", 2, ["outputs/reports/03_sensor_identification.json"], []),
    ("04", "04_decode_packets.py", 3, ["data/extracted/frames/range_u16.npy", "data/extracted/frames/frame_meta.csv"], []),
    ("04a", "04a_decoder_debug.py", 3, ["outputs/reports/03_timestamp_validation.json"], []),
    ("08", "08_ground_segmentation.py", 7, ["data/processed/ground_calibration.json"], []),
    ("05", "05_generate_frames.py", 4, [], []),
    ("06", "06_analyze_frames.py", 5, [], []),
    ("07", "07_preprocess.py", 6, [], []),
    ("09", "09_detect_objects.py", 8, ["outputs/detections/detections.csv"], []),
    ("10", "10_track_objects.py", 9, ["outputs/tracking/track_states.csv", "outputs/tracking/tracks_summary.csv"], []),
    ("11", "11_direction_classification.py", 10, ["outputs/traffic_analytics/road_model.json"], []),
    ("12", "12_vehicle_classification.py", 11, ["outputs/traffic_analytics/vehicle_classes.csv"], []),
    ("13", "13_vehicle_counting.py", 12, ["outputs/traffic_analytics/counts_direction_category.csv"], []),
    ("13b", "13b_traffic_analytics.py", 13, [], []),
    ("14", "14_tailgating_analysis.py", 14, ["outputs/tailgating_events/summary.json"], []),
    ("16", "16_validate.py", 15, [], []),
    ("15", "15_generate_report.py", 16, ["outputs/reports/FINAL_REPORT.md"], []),
]


def stage_done(st, s) -> bool:
    sid, script, phase, outs, _ = st
    p = s["phases"].get(str(phase), {})
    run = p.get("script_runs", {}).get(script, {})
    return run.get("state") == "COMPLETED" and p.get("status") == "COMPLETED" and all(
        paths.resolve(o).exists() for o in outs)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="start")
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--keep-going", action="store_true", help="continue with later stages after a failure")
    a = ap.parse_args()
    paths.announce()
    s = status.read()
    if a.list:
        for st in STAGES:
            exists = (ROOT / "scripts" / st[1]).exists()
            print(f"{st[0]:4s} {st[1]:34s} phase {st[2]:2d}  "
                  f"{'done' if stage_done(st, s) else 'todo':5s} {'' if exists else '(script missing)'}")
        return 0
    ids = [st[0] for st in STAGES]
    sel = STAGES
    if a.only:
        sel = [st for st in STAGES if st[0] in a.only]
    elif a.start:
        sel = STAGES[ids.index(a.start):]
    ck = paths.out_path("checkpoints/pipeline_runs.jsonl")
    failed = []
    for st in sel:
        sid, script, phase, outs, extra = st
        sp = ROOT / "scripts" / script
        if not sp.exists():
            print(f"[{sid}] {script}: script missing -> skipped")
            failed.append(sid)
            if not a.keep_going:
                break
            continue
        s = status.read()
        forced = a.force or (a.only and sid in a.only) or (a.start and ids.index(sid) == ids.index(a.start))
        if stage_done(st, s) and not forced:
            print(f"[{sid}] {script}: completed + validated -> resume skip")
            continue
        print(f"[{sid}] running {script} ...", flush=True)
        t0 = time.time()
        r = subprocess.run([sys.executable, str(sp), *extra], cwd=ROOT)
        rec = {"t": status.now_iso(), "stage": sid, "script": script, "rc": r.returncode,
               "duration_s": round(time.time() - t0, 1)}
        with open(ck, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
        s = status.read()
        ok = r.returncode == 0 and s["phases"][str(phase)]["script_runs"].get(script, {}).get("state") == "COMPLETED"
        print(f"[{sid}] rc={r.returncode} {'OK' if ok else 'FAILED'} ({rec['duration_s']} s)")
        if not ok:
            failed.append(sid)
            if not a.keep_going:
                print("stopping (use --keep-going to continue with independent stages)")
                break
    print("failed stages:", failed or "none")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
