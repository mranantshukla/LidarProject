# Agent briefing — LiDAR vehicle detection, tracking, counting & tailgating

Project root: `E:\BTPwork\lidar_tailgating` (Git-Bash path `/e/BTPwork/lidar_tailgating`). Windows 11,
Python 3.13 (`python`), numpy 2.2, pandas 2.2, open3d 0.20, scipy 1.15, scikit-learn 1.7, torch 2.13+cu126,
GPU GTX 1650 4 GB. Run scripts from the project root: `python scripts/NN_name.py`. The input pcap
`../e1r_20261013_173500.pcap` (1 GB) is READ-ONLY; you should not need it (frames are already decoded).

## Verified facts (do not re-derive)
* Sensor: RoboSense **E1R** solid-state flash LiDAR, static roadside mount. 10 Hz, 300 s, 3001 frames
  (2999 usable), 27,648 pixels/frame (grid 144 rows × 192 cols), ~23.5k valid points/frame,
  range 1–67 m, FOV ≈ ±70° az, ±44° el. Single return. Intensity 0–255 (median ~10).
* Sensor frame: x forward, y left, z up (metres). Sensor ≈ **2.66 m above ground, pitched ≈ 21° down**
  (RANSAC and DIFOP IMU agree). Ground is visible only to ~10–15 m in front.
* Per-point timestamps: a frame is read out over 95.7 ms in bands of 4 rows (header ts per 8 packets,
  +2.667 ms per band). Use `Frame.t` (per point) for object timing; a vehicle at 15 m/s moves ~1.4 m
  during one frame.
* The pixel directions are fixed (flash LiDAR) → each pixel's range over time is a natural
  background model (static scene, moving vehicles appear as range < background).
* Exploratory scene notes (verify, don't trust): in the sensor-frame BEV a tall linear structure
  (hedge/wall with trees) runs diagonally from about (y=−20, x=22) to (y=10, x=8); a temporal-change
  band (likely the road with passing traffic) runs between the sensor and that structure, roughly from
  (y≈5, x≈2) to (y≈−20, x≈15). Two near-field static objects ~3 m away cast occlusion shadows. A large
  vehicle-like object is visible in early frames. The road axis/directions are NOT known yet.

## Contracts
Read `docs/INTERFACES.md` (data contracts) and `lidartg/frames.py`, `lidartg/geometry.py`,
`lidartg/status.py`, `lidartg/agents.py`, `lidartg/viz.py`, `scripts/04_decode_packets.py` (style example).

## Rules (all agents)
1. **File ownership**: only create/edit the files listed as yours in your assignment. Do not edit
   `lidartg/{paths,common,pcap,rse1,frames,status,agents,geometry,viz}.py`, `monitor.py`, `dashboard/*`,
   other agents' files, or `project_status.json` directly. If you need a change in a shared module,
   write it in your own module or note it in your completion report.
2. Paths: always via `lidartg.paths` (`paths.out_path(rel)` creates dirs and refuses paths outside the
   project). Logging: `lidartg.common.setup_logging(<script>)` → `logs/<script>.log`. Configs: your own
   `configs/<name>.yaml` loaded with `lidartg.common.load_config`; every threshold configurable.
3. **Status instrumentation**: wrap each script's work in `with status.task(...) as t:` with the phase
   number from `lidartg/status.py:PHASES`; call `t.progress()` in long loops (auto-throttled), `t.event()`
   for milestones, `t.check()` for real validation checks (a failed check marks the phase FAILED — never
   add always-true checks, never weaken a check just to pass), `t.stat()` for dashboard numbers.
4. **Task queue**: `python -m lidartg.agents start <TASK> --agent <ID> --note "..."` when you begin;
   `python -m lidartg.agents note <ID> "..."` for progress; `done <TASK> --agent <ID> --outputs <paths...>`
   ONLY after the script has executed on the real data and its outputs exist (the CLI refuses otherwise);
   `block`/`fail` with `--error` and `--next` when stuck.
5. **Honesty**: never fabricate data, counts or metrics; label heuristic classifications as heuristic;
   report preliminary tailgating measurements as preliminary; never report accuracy without a valid
   ground-truth procedure. If something can't be done, say so and implement a documented fallback.
6. Resumability: long loops write batch outputs + a manifest and skip finished batches on re-run.
   Don't keep all frames in RAM; iterate frame-by-frame via `FrameStore`. Don't duplicate the frame
   store. GPU: only if clearly beneficial; never run more than one GPU job (coordinate via a note).
7. Tests: add `tests/test_<module>.py` for your core logic (synthetic data is fine); run
   `python -m pytest tests -q -p no:cacheprovider` before finishing.
8. Waiting for upstream outputs: build + unit-test your code against the contract first, then run
   `python scripts/wait_for.py <path> --timeout 5400` with the Bash tool in the background
   (run_in_background) and continue when notified. Don't busy-poll.
9. Finish with a completion report `agents/agent_reports/<ID>_completion.md` (what was implemented,
   executed, validated; numbers; limitations; next improvements) and register it with
   `python -m lidartg.agents report <ID> agents/agent_reports/<ID>_completion.md`.
   Your final message to the orchestrator: concise summary + key numbers + any blockers.
10. Look at your own visual outputs (Read the PNGs) and sanity-check them; do not declare success
    because files exist.

## SITE UPDATE (applies to all agents) — Gate No. 5, IIT Roorkee
Read `configs/site_gate5.yaml` (orchestrator-owned; read it via `lidartg.common.load_config("site_gate5")`).
* Mixed-traffic, gate-controlled, bidirectional road. Road users: cars, SUVs, motorcycles (Two-wheeler),
  bicycles, buses, trucks, pedestrians — detect/track whatever the data supports; small/slow objects must
  NOT be filtered out as noise just because they are not cars.
* Keep THREE groups separate everywhere (counts, analytics, reports): motor_vehicle, non_motorized
  (Bicycle, Pedestrian), unknown (Uncertain). Classification stays heuristic and is labelled as such.
* The user mentioned a site photograph; it is NOT available to us. Even when it appears, image
  coordinates are not LiDAR coordinates — all geometry comes from the point cloud.
* Do NOT invent lane boundaries, counting lines, gate location, sensor position or which direction is
  entry/exit. Derive from data where possible; otherwise read the manual parameter from the site config
  and, if it is null, label the result "unconfirmed" (e.g. "Direction A (entry/exit mapping unconfirmed)").
