# LiDAR Vehicle Detection, Tracking, Counting & Tailgating Analysis

Pipeline for a static roadside **RoboSense E1R** solid-state flash LiDAR capture
(`../e1r_20261013_173500.pcap`, 300 s, 10 Hz, 3001 frames). It decodes the raw packets, levels the
cloud to the road, detects and tracks vehicles in 3D, counts them by direction and size, and measures
headways and gaps between following vehicles, which is the basis for tailgating analysis.

The final results and limitations are in `outputs/reports/FINAL_REPORT.md`, generated from the
pipeline outputs.

## Install
```bash
cd lidar_tailgating
python -m pip install -r requirements.txt      # Python 3.13 tested (Windows 11)
python -m pytest tests -q -p no:cacheprovider  # unit tests
```

## Run
```bash
python run_pipeline.py --list        # stages and whether each is completed+validated
python run_pipeline.py               # run everything not yet completed (resumable)
python run_pipeline.py --from 09     # re-run from detection onwards
python run_pipeline.py --only 13 13b # run selected stages
python monitor.py                    # live tracker at http://127.0.0.1:8765 (localhost only)
```
Every script resolves paths from the project root, writes only inside it, logs to `logs/<script>.log`,
and reports start, progress, validation checks and completion to `project_status.json` through
`lidartg/status.py`. A phase is marked COMPLETED only if its script ran **and** all of its validation
checks passed. The original pcap is only ever read; its SHA-256 is recorded in
`outputs/reports/01_file_inspection.json`.

## Stages
| # | script | phase | what it does |
|---|---|---|---|
| 01 | `01_inspect_data.py` | 1 | streaming pcap scan: integrity (SHA-256), flows, packet/timestamp statistics |
| 02 | `02_decompress.py` | 1 | compression detection (the capture is plain pcap, so this is a verified no-op) |
| 03 | `03_identify_sensor.py` | 2 | signature-based sensor identification (E1R), pixel grid |
| 04 | `04_decode_packets.py` | 3 | Stage A sample validation, then Stage B full decode into a memory-mapped frame store |
| 04a | `04a_decoder_debug.py` | 3 | acquisition-time model over all frames; independent re-decode check |
| 08 | `08_ground_segmentation.py` | 7 | ground plane, level-frame calibration, ground/non-ground |
| 05–07 | `05_generate_frames.py`, `06_analyze_frames.py`, `07_preprocess.py` | 4–6 | exports (PCD/PLY/KITTI), representative frames, preprocessing |
| 09 | `09_detect_objects.py` | 8 | 3D detection (oriented boxes, heuristic classes) |
| 10 | `10_track_objects.py` | 9 | Kalman + Hungarian multi-object tracking |
| 11–13b | direction, size class, counting, analytics | 10–13 | road model, A/B directions, counts, traffic analytics |
| 14 | `14_tailgating_analysis.py` | 14 | gaps, headways, relative speed, potential tailgating events |
| 16, 15 | `16_validate.py`, `15_generate_report.py` | 15–16 | validation (incl. manual counts) and final report |

## Layout
```
lidartg/            library: pcap reader, E1R decoder (rse1), frame store, geometry, status/agents, modules per stage
scripts/            numbered pipeline scripts (+ wait_for.py, view_frames.py)
configs/            YAML configs; every threshold is configurable
data/extracted/     packet index, DIFOP/IMU, decoded frame store (frames/: range/intensity memmaps, pkt_ts, meta)
data/pointclouds/   PCD / PLY / KITTI-bin exports (selected frames and windows; --all for everything)
data/processed/     ground calibration, preprocessing statistics, manual validation counts
outputs/            detections/, tracking/, traffic_analytics/, tailgating_events/, visualizations/, reports/
agents/             agent registry, task queue, briefing, agent completion reports
checkpoints/        pipeline run records (resume)
dashboard/, monitor.py   live project tracker
docs/INTERFACES.md  data contracts between modules
```
Decoded frames are stored once, as per-pixel memmaps (≈250 MB), instead of 3000 separate point-cloud
files. Use `lidartg.frames.FrameStore` to read frame by frame, and `05_generate_frames.py` for file exports.

## Sensor facts established from the data
* RoboSense E1R. MSOP packets: UDP 6699, 1200 B (32 B header + 96 × 12 B blocks); DIFOP packets: UDP 7788, 256 B, 50 Hz, carrying IMU data.
* 27,648 pixels per frame (a 144 × 192 grid with fixed per-pixel direction vectors); point = Q15 direction × distance × 0.005 m.
* Header timestamp per group of 8 packets (+2.667 ms); a frame is read out over 95.7 ms within the 100 ms period,
  so per-point timestamps are kept (`docs/INTERFACES.md`). Sensor clock is not UTC-synced; wall time comes from the pcap.
* Mounted about 2.66 m above the ground, pitched about 21° down. The RANSAC ground plane and the IMU agree within 0.5°.

## Final results (full forced re-run, 2026-12-13 13:00–13:03 IST)

`python run_pipeline.py --force`: all 18 stages rc=0, all 16 phases COMPLETED with every validation check passing, 99/99 tests pass, input pcap SHA-256 unchanged. Re-run results are identical to the agents' runs.

| Item | Value |
|---|---|
| Frames | 3001 decoded, 2999 usable (70.5 M points, 300 s @ 10 Hz) |
| Detections | 8894 (classical background subtraction + clustering) |
| Tracks | 193 (180 confirmed) |
| Counted crossings (line s0 = −6.5 m) | 156: A 32 / B 124 |
| Motor vehicles / non-motorized / unknown | 115 / 17 / 24 |
| Tailgating (PRELIMINARY) | 14 sustained events (all Direction B), 2 candidates, 134 following pairs |
| Manual spot check (4 × 30 s windows) | 61 manual vs 51 auto, all 51 matched (83.6 % on those windows only) |

Caveats: there is no ground truth, so accuracy is not quantified beyond the manual windows. Classes are heuristic, from size and speed. Entry/exit and the gate zone are **unconfirmed**: set `gate_side` / `entry_direction` in `configs/site_gate5.yaml` to enable the Entry/Exit columns. Full report: `outputs/reports/FINAL_REPORT.md` / `.html`.
