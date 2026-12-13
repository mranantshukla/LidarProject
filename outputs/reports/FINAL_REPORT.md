# LiDAR Vehicle Detection, Tracking, Counting and Tailgating Analysis — Final Technical Report

_Site: Gate No. 5, IIT Roorkee. Generated automatically by `scripts/15_generate_report.py` on 2026-12-13T13:02:55+05:30 from the pipeline outputs. Every number below is read from an output file (cited); items whose inputs are missing are marked **not available** with the reason._

[TOC]

## 1. Executive summary

* Capture: 3,001 frames (2,999 usable) over 300.0 s, start 2026-10-13 17:34:59.907119 IST (`frame_meta.csv` wall_time, pcap clock in IST = UTC+5:30).
* Sensor: RoboSense E1R solid-state flash LiDAR (E1 family; rs_driver decoder 'RSE1') (confidence high).
* Mount (from data): height 2.63 m, pitch 20.62°, roll 1.04° (`ground_calibration.json`).
* Detections: 8,894.
* Tracks: 193 total, 180 confirmed (`tracks_summary.csv`).
* Counting-line crossings (all road users): Direction A (entry/exit mapping unconfirmed): 32, Direction B (entry/exit mapping unconfirmed): 124; total 156 (`crossing_events.csv`; per road-user group in section 6.0).
* Tailgating (PRELIMINARY, motor vehicles only): 14 events among 134 leader–follower pairs (`summary.json`).
* Manual verification (4 intervals only): manual 61 vs automatic 51 crossings, 51 matched; count accuracy 83.6 % on those intervals.

### Pipeline phase status (project_status.json)

| phase | name | status | scripts | message |
|---|---|---|---|---|
| 1 | Data discovery and inspection | COMPLETED | 01_inspect_data.py, 02_decompress.py |  |
| 2 | Sensor identification | COMPLETED | 03_identify_sensor.py |  |
| 3 | PCAP packet decoding | COMPLETED | 04_decode_packets.py, 04a_decoder_debug.py |  |
| 4 | Point-cloud generation | COMPLETED | 05_generate_frames.py |  |
| 5 | Representative frame analysis | COMPLETED | 06_analyze_frames.py |  |
| 6 | Point-cloud preprocessing | COMPLETED | 07_preprocess.py |  |
| 7 | Ground segmentation | COMPLETED | 08_ground_segmentation.py |  |
| 8 | 3D object detection | COMPLETED | 09_detect_objects.py |  |
| 9 | Multi-object tracking | COMPLETED | 10_track_objects.py |  |
| 10 | Direction classification | COMPLETED | 11_direction_classification.py |  |
| 11 | Vehicle size classification | COMPLETED | 12_vehicle_classification.py |  |
| 12 | Direction-wise vehicle counting | COMPLETED | 13_vehicle_counting.py |  |
| 13 | Traffic analytics | COMPLETED | 13b_traffic_analytics.py |  |
| 14 | Tailgating analysis | COMPLETED | 14_tailgating_analysis.py |  |
| 15 | Validation and performance evaluation | COMPLETED | 16_validate.py |  |
| 16 | Final report generation | IN_PROGRESS | 15_generate_report.py |  |

## 2. Site: Gate No. 5, IIT Roorkee

| item | value |
|---|---|
| environment | mixed_traffic_gate_controlled |
| traffic | bidirectional |
| capture | e1r_20261013_173500.pcap |
| sensor mounting | from data: height 2.63 m, pitch 20.6°; surveyed position: not surveyed |
| road-user groups | motor_vehicle: Two-wheeler, Car, SUV/MUV, LCV, Bus, Truck, Other-motor; non_motorized: Bicycle, Pedestrian; unknown: Uncertain |
| direction rule (user-confirmed) | moving toward the gate = exit; User: sensor is mounted near the circled lamp post left of the road on the campus side of Gate 5 (exact position not surveyed); toward gate = exit. |


Entry/exit mapping (`road_model.json` → `entry_exit`): status **unconfirmed**; entry direction None, exit direction None, gate side None (source: unavailable).

Evidence:

* static structure spanning >= 60% of the carriageway width: none (max span 21% at s = 11.5)
* 1 of 165 directional tracks stop (windowed speed < 0.5 m/s) at s = [-1.2]
* traversal speed A along s: [-12,-9]=5.8, [-9,-6]=6.5, [-6,-3]=6.6, [-3,0]=6.8, [0,3]=6.9, [3,6]=6.9, [6,9]=7.2, [9,12]=7.3 m/s
* traversal speed B along s: [-12,-9]=6.3, [-9,-6]=6.0, [-6,-3]=5.9, [-3,0]=6.1, [0,3]=6.3, [3,6]=6.6, [6,9]=7.3, [9,12]=7.7 m/s
* no gate evidence: no static structure across the road and no consistent stopping location
* sensor projects to s = -7.1 m, d = -4.4 m (beside the B lane); the user note 'sensor on the campus side of the gate' does not by itself fix whether the gate is at the +s or -s end, so it is not used as evidence


Gate zone (road coordinates): {'s_min': None, 's_max': None, 'd_min': None, 'd_max': None, 'source': 'unavailable'}.


> The site photograph is **context only** (user-annotated). Image coordinates are not LiDAR coordinates; no geometry, lane, line or direction in this report was taken from it.


![Gate No. 5 site photograph (context only; user annotations)](../../data/raw/site_photo_gate5.png)

*Gate No. 5 site photograph (context only; user annotations)* (`data/raw/site_photo_gate5.png`)

![Moving-point occupancy over 300 s with the data-derived road model (level frame)](../../outputs/visualizations/views/00_occupancy_heatmap.png)

*Moving-point occupancy over 300 s with the data-derived road model (level frame)* (`outputs/visualizations/views/00_occupancy_heatmap.png`)

## 3. Dataset characteristics

| item | value |
|---|---|
| file.path | E:\BTPwork\e1r_20261013_173500.pcap |
| file.size_bytes | 1,091,572,962 |
| file.sha256 | 1f150300573b70159b8b8da6096bad4dd5fc5e6539a755fd0ddbc2178a8e5880 |
| file.container | pcap |
| file.compression | none (classic libpcap; magic d4c3b2a1) |
| file.pcap_version | 2, 4 |
| file.linktype | 1 |
| file.snaplen | 65,535 |
| file.timestamp_resolution_s | 1e-06 |
| file.truncated_records | 0 |
| capture.records | 878,961 |
| capture.start_epoch | 1,791,893,100.00 |
| capture.end_epoch | 1,791,893,400.00 |
| capture.duration_s | 300.00 |
| capture.non_udp_records | 0 |
| capture.mean_record_rate_hz | 2,929.90 |
| flows | {'src': '192.168.1.200', 'dst': '192.168.1.102', 'sport': 6699, 'dport': 6699, 'payload_len': 1200, 'payload_magic': '55aa5aa5', 'packets': 863961, 'rate_hz': 2879.8946885808355}, {'src': '192.168.1.200', 'dst': '192.168.1.102', 'sport': 7788, 'dport': 7788, 'payload_len': 256, 'payload_magic': 'a5ff005a', 'packets': 15000, 'rate_hz': 50.00042864054342} |
| payload_lengths.1200 | 863,961 |
| payload_lengths.256 | 15,000 |
| msop.packets | 863,961 |
| msop.header_variants(proto,return_mode,time_mode,lidar_type).(0, 4, 0, 98) | 863,961 |
| msop.seq_min | 0 |
| msop.seq_max | 287 |
| msop.seq_wraps(frames) | 3,000 |
| msop.lost_packets_from_seq_gaps | 23 |
| msop.pcap_interarrival_median_s | 0.00 |
| msop.pcap_interarrival_p99_s | 0.00267 |
| msop.note_pcap_ts | pcap timestamps are batched (many packets share a timestamp) -> sensor clock used for intra-frame timing |
| msop.sensor_clock_start_s | 946,424.09 |
| msop.sensor_clock_end_s | 946,724.09 |
| msop.sensor_clock_span_s | 299.99 |
| msop.sensor_pkt_interval_median_us | 0.00 |
| msop.frame_period_median_s | 0.10 |
| msop.frame_period_min_max_s | 0.10, 0.10 |
| msop.temperature_c_range | 53, 54 |
| difop.packets | 15,000 |
| difop.rate_hz | 50.00 |
| difop.time_mode_values | 0.00 |
| difop.time_sync_status_values | 0.00 |
| difop.accel_mean_mps2 | -0.27, 9.25, 3.46 |
| difop.accel_norm | 9.88 |
| difop.accel_std | 0.00903, 0.00853, 0.00946 |
| difop.gyro_mean | -0.02, -0.00647, -0.00338 |
| difop.gyro_std | 0.000592, 0.00064, 0.000447 |

| quantity | value |
|---|---|
| frames (total / usable) | 3001 / 2999 |
| frame rate (median dt) | 0.1000 s |
| valid points / usable frame (median, min, max) | 23528, 22994, 23700 |
| wall-clock start / end (IST, pcap clock) | 2026-10-13 17:34:59.907119 / 2026-10-13 17:39:59.912534 |
| sensor temperature (°C) | 53–54 |

| item | value |
|---|---|
| frames | 3,001 |
| complete_frames | 2,977 |
| usable_frames | 2,999 |
| packets_missing | 327 |
| duplicates | 0 |
| direction_mismatch_packets | 0 |
| toff_mismatch_packets | 0 |
| valid_points_per_frame.min | 22,994 |
| valid_points_per_frame.mean | 23,511.69 |
| valid_points_per_frame.max | 23,700 |
| total_valid_points | 70,534,063 |
| frame_rate_hz | 10.00 |
| storage.frame_meta.csv | 316,943 |
| storage.intensity_u8.npy | 82,971,776 |
| storage.pixel_dirs_raw.npy | 166,016 |
| storage.pixel_toff_us.npy | 55,424 |
| storage.pkt_mask.npy | 864,416 |
| storage.pkt_ts.npy | 6,914,432 |
| storage.range_u16.npy | 165,943,424 |

![Decoded frame diagnostics (range/intensity image, BEV, side view)](../../outputs/visualizations/04_validation_frame_diagnostics.png)

*Decoded frame diagnostics (range/intensity image, BEV, side view)* (`outputs/visualizations/04_validation_frame_diagnostics.png`)

## 4. Sensor identification

**RoboSense E1R solid-state flash LiDAR (E1 family; rs_driver decoder 'RSE1')** — confidence high.

* MSOP: 1200-byte UDP payload, port 6699, magic 55 AA 5A A5 = RoboSense MSOP id used by rs_driver RSE1 decoder
* Packet arithmetic matches RSE1 layout exactly: 32 B header + 96 x 12 B blocks + 16 B reserved = 1200 B
* DIFOP: 256 bytes on port 7788 with 8-byte id A5 FF 00 5A 11 11 55 55 (RSE1 DIFOP id) at 50 Hz with IMU accel/gyro
* Decoded direction vectors are unit-norm (median 0.999988, 0.1-99.9 pct 0.99996-1.00003) -> Q15 vector interpretation is correct
* Per-pixel directions are fixed across frames (99.9 pct deviation 0.0000 deg): flash/solid-state, not spinning
* pkt_seq 0..287 per frame at 10 Hz -> 27,648 points/frame, consistent with RS-E1 spec (~120 x 90 deg FOV)
* Capture filename prefix 'e1r' agrees with the packet-level identification
* Mechanical RoboSense (1248 B), Velodyne (1206 B / FFEE), Hesai (EEFF), Ouster (7502), Livox (56000+) signatures absent


Decoder: own NumPy implementation of RSE1 MSOP (lidartg/rse1.py), verified against rs_driver struct layout


Coordinate convention: x: forward (optical axis direction projected; all points have x>0); y: lateral (left positive; azimuth = atan2(y,x) spans -70..+71 deg); z: up in sensor frame; sensor is pitched down so the ground rises with x in sensor coordinates; units: metres (distance LSB 0.005 m; direction vectors Q15)

## 5. Data quality

| item | value |
|---|---|
| range_percentiles_m.p1 | 3.05 |
| range_percentiles_m.p50 | 7.32 |
| range_percentiles_m.p95 | 23.43 |
| range_percentiles_m.p99 | 39.81 |
| range_percentiles_m.max | 67.15 |
| intensity_percentiles.p1 | 2.00 |
| intensity_percentiles.p50 | 10.00 |
| intensity_percentiles.p99 | 84.00 |
| xyz_ranges_m.x | 1.65, 57.96 |
| xyz_ranges_m.y | -45.03, 36.23 |
| xyz_ranges_m.z | -2.30, 25.14 |

| item | value |
|---|---|
| status | ok |
| frames | 3,001 |
| usable_frames | 2,999 |
| valid_points_per_frame.median | 23,528.00 |
| valid_points_per_frame.p1 | 23,248.88 |
| valid_points_per_frame.min | 22,994 |
| valid_points_per_frame.max | 23,700 |
| frame_interval_s.median | 0.10 |
| frame_interval_s.min | 0.10 |
| frame_interval_s.max | 0.10 |
| temperature_c | 53, 54 |
| duration_s | 300.00 |
| packets_missing | 327 |
| direction_mismatch_packets | 0 |
| range_percentiles_m.p1 | 3.05 |
| range_percentiles_m.p50 | 7.32 |
| range_percentiles_m.p95 | 23.43 |
| range_percentiles_m.p99 | 39.81 |
| range_percentiles_m.max | 67.15 |

Decoder / timestamp record: ### Phase 3 — Decoder debug report

#### Symptom
`RuntimeError: Stage A validation failed: per-point times non-decreasing in pixel order; frame span < 100 ms`
(observed span 95.73 ms). Earlier attempts also failed with `IndexError` (0 complete frames).

#### Root causes (in order found)
1. **Frame assembly keyed on header timestamp (IndexError, 0 complete frames).** The first decoder split
   frames whenever the MSOP header timestamp changed, assuming one timestamp per frame. Measurement:
   the header timestamp is constant only within **groups of 8 packets** and advances by
   2667.4 µs per group (36 groups per 288-packet frame). The script 01 report line
   "header timestamp is per-frame" was wrong for the same reason (7 of every 8 inter-packet
   Δts are 0 → median 0); it is corrected below.
   **Fix:** frames are split on `pkt_seq` rewind (`seq < prev_seq − 10`), the same rule as rs_driver's
   `SplitStrategyBySeq`; every packet's header timestamp is stored (`pkt_ts.npy`, shape F×288).
2. **Wrong validation assumption (the reported failure).** The validator assumed acquisition time is
   non-decreasing in pixel storage order. On the E1R, `time_offset` runs 0→2376 µs in 12 steps of 216 µs
   inside *each* packet and restarts in the next packet (identical 96-entry pattern in all 288 packets),
   so time is not monotonic in storage order: in 0 of 2977 frames is it monotonic.
   The 95.73 ms span part of the check **passed**; it is exactly the model value
   35 × 2667.4 µs + 2376 µs = 95.73 ms, followed by
   ≈4.27 ms idle before the next frame (period 100.000 ms).
   A 95.73 ms span is therefore a **complete** frame, not a truncated one.
   **Fix:** `rse1.validate_readout()` checks the measured acquisition model (constant ts within 8-packet
   groups, uniform group step, offsets non-decreasing within each packet, identical pattern in every

_(excerpt; full text in `outputs/reports/03_decoder_debug_report.md`)_

## 6. Processing methodology

### 6.1 Coordinate frames and ground calibration

Sensor frame: x forward, y left, z up. Level frame: `p_level = R·p_sensor + t` (origin on the ground below the sensor, z = height above the fitted ground plane), see `docs/INTERFACES.md`.

| item | value |
|---|---|
| method | per-pixel temporal median range over every 10-th usable frame (300 frames) -> static background cloud; IMU-gated RANSAC plane; area-balanced refinement (RANSAC+LSQ plane on 1.0 m cell median heights, 3 iterations). inlier_rmse_m = RMSE of background ground-band points with /residual/ < 0.1 m. |
| height_m | 2.633 |
| pitch_deg | 20.616 |
| roll_deg | 1.036 |
| inlier_rmse_m | 0.035 |
| IMU pitch difference (deg) | 0.126 |
| segmentation params.base | 0.120 |
| segmentation params.slope | 0.005 |
| segmentation params.max_thr | 0.350 |
| segmentation params.below | -0.500 |
| background ground recall | 0.998 |
| median ground fraction / frame | 0.643 |

![Ground / non-ground split of a busy frame (level frame)](../../outputs/visualizations/views/03_ground_removed_bev.png)

*Ground / non-ground split of a busy frame (level frame)* (`outputs/visualizations/views/03_ground_removed_bev.png`)

### 6.2 Preprocessing and frame analysis

From `outputs/reports/06_representative_frames.md`:

### Phase 5 - Data quality and representative frames (06_analyze_frames.py)

#### Data quality (all usable frames)

| metric | mean | p5 | median | p95 | min | max |
|---|---|---|---|---|---|---|
| points_per_frame | 23511.691 | 23354.900 | 23528.000 | 23612.000 | 22994.000 | 23700.000 |
| valid_frac | 0.850 | 0.845 | 0.851 | 0.854 | 0.832 | 0.857 |
| range_median | 7.407 | 7.079 | 7.485 | 7.605 | 4.025 | 7.730 |
| range_p95 | 23.253 | 23.160 | 23.256 | 23.381 | 21.454 | 23.672 |
| range_max | 67.103 | 67.010 | 67.120 | 67.255 | 50.005 | 67.455 |
| intensity_mean | 16.689 | 16.220 | 16.574 | 17.320 | 15.308 | 25.409 |
| intensity_median | 10.118 | 10.000 | 10.000 | 11.000 | 10.000 | 13.000 |

* frames analysed: 2999
* per-pixel no-return rate: mean 0.150; 2982 pixels never return, 4670 always return, 4028 return in < 50 % of frames
* no-return rate by row band (row 0 = lowest elevation): rows_0_23: 0.15, rows_24_47: 0.02, rows_48_71: 0.01, rows_72_95: 0.08, rows_96_119: 0.28, rows_120_143: 0.35
* temporal consistency: consecutive-frame median |delta range| median 0.5 cm; pixel validity flips between consecutive frames: median 1.83 % of pixels
* static-scene range noise (robust sigma per static pixel over 300 frames): median 0.7 cm, p90 4.4 cm; by range: m: 0.7 cm, 10_20m: 1.5 cm, 20_40m: 4.1 cm, 40_80m: 5.9 cm
* objects (heuristic): 296 frames empty (no cluster >= 30 pts and <= 150 scattered object points), 1973 with >= 1 vehicle-like cluster, 887 with >= 2, 45 with a large (>= 6 m long or p95 height >= 2.4 m, >= 150 pts) cluster

#### Representative frames (selected from evidence)

Categories from per-frame foreground clusters (background subtraction + height above ground + BEV connected components; heuristic, not ground truth). 4 frames per category, spread over the capture (time quartiles), >= 3 s apart.

| frame | category | t (s) | points | object pts | vehicle-like | large | edge | max L (m) | max H95 (m) | nearest (m) |
|---|---|---|---|---|---|---|---|---|---|---|
| 315 | empty | 31.5 | 23538 | 62 | 0 | 0 | 0 | 0.0 | 0.0 | - |
| 905 | empty | 90.5 | 23585 | 59 | 0 | 0 | 0 | 0.0 | 0.0 | - |
| 2033 | empty | 203.3 | 23563 | 75 | 0 | 0 | 0 | 0.0 | 0.0 | - |
| 2261 | empty | 226.1 | 23583 | 82 | 0 | 0 | 0 | 0.0 | 0.0 | - |
| 688 | single_vehicle | 68.8 | 23602 | 452 | 1 | 0 | 0 | 3.0 | 1.4 | 6.4 |
| 1066 | single_vehicle | 106.6 | 23550 | 357 | 1 | 0 | 0 | 1.9 | 1.3 | 6.2 |
| 2165 | single_vehicle | 216.5 | 23545 | 472 | 1 | 0 | 0 | 3.3 | 1.4 | 6.5 |
| 2938 | single_vehicle | 293.8 | 23499 | 1101 | 1 | 0 | 0 | 3.6 | 1.6 | 6.5 |

_(excerpt; full text in `outputs/reports/06_representative_frames.md`)_

From `outputs/reports/07_preprocessing.md`:

### Phase 6 - Point-cloud preprocessing (07_preprocess.py)

Pipeline (`lidartg.preprocess.preprocess_frame`, config `configs/preprocessing.yaml: preprocess`):

1. **invalid removal**: no-return pixels, non-finite, range outside [0.3, 200.0] m
2. **ROI (level frame)**: x [-3.0, 32.0], y [-50.0, 20.0], height above local ground [-0.5, 4.5] m - covers both lanes to ~45 m along the preliminary road axis (06 report) and removes the tree canopy (> 4.5 m) and below-ground returns
3. **statistical outlier removal**: k=8, std_ratio=3.0, range-adaptive (k-NN distance divided by range, because the E1R's angular spacing grows linearly with range)
4. **radius outlier removal**: >= 2 neighbours within 0.25 + 0.02 x range m
5. **voxel downsampling**: 0.08 m centroid voxels (intensity and height averaged)

Why these values: the static-scene range noise is ~1 cm (<= 6 cm beyond 20 m) and the decoded data has virtually no isolated spikes, so the outlier filters are deliberately mild; they mainly remove isolated vegetation/edge returns. The voxel (8 cm) is well below the vehicle-dimension tolerance and mainly thins the very dense near field (1-2 cm spacing at < 3 m). Detection can also run on the un-downsampled output (`voxel_m: 0`).

#### Per-stage point counts (all usable frames)

| stage | mean | median | min | max |
|---|---|---|---|---|
| raw | 23512 | 23528 | 22994 | 23700 |
| valid | 23512 | 23528 | 22994 | 23700 |
| roi | 19224 | 19242 | 18707 | 19405 |
| sor | 19098 | 19120 | 18499 | 19284 |
| ror | 19075 | 19096 | 18467 | 19277 |
| voxel | 13824 | 13880 | 9489 | 14101 |

* frames: 2999; per-frame counts: `data/processed/preprocess_counts.csv`
* foreground object points (vehicles etc.) retained by the outlier filters: **98.35 %**; static ROI points retained: 99.26 %
* timing: filters 49 ms/frame, voxel 15 ms/frame (median)

#### Vehicle dimensions before/after (representative frames)

* length: median change -0.2 cm, p90 |change| 11.9 cm
* width: median change -0.2 cm, p90 |change| 9.3 cm
* h95: median change -0.3 cm, p90 |change| 4.5 cm
* clusters compared: 39

#### Saved processed clouds (representative frames only)

_(excerpt; full text in `outputs/reports/07_preprocessing.md`)_

### 6.3 Detection

From `outputs/reports/09_detection_report.md`:

### Phase 8 — 3D object detection report

Detector: classical static-sensor pipeline (per-pixel background range model → foreground → level frame via A2's ground calibration → pixel-grid + XY connected components → min-area oriented boxes → heuristic size classes). Why not a pretrained network: see `09_detector_survey.md`.

**All classes are heuristic** (`cls_source=heuristic_size`) and computed from the *visible* extent of each object; dimensions are lower bounds. No ground truth exists, so no accuracy is claimed.

#### Numbers

* frames processed: 2999 (all usable frames)
* detections: 8894; frames with ≥1 detection: 2842 (94.8%)
* detections/frame: mean 2.97, median 3, max 9
* truncated fraction: 33.6%
* frames with ≥100 foreground points: 2488, of which 100.0% have a detection
* static-hotspot fraction (detections in 1 m cells occupied in >20 % of frames): 0.00%
* runtime: 8 s

#### By heuristic class (visible dimensions, p10 / p50 / p90)

| class | n | truncated | l [m] | w [m] | h [m] | points | min range [m] |
|---|---|---|---|---|---|---|---|
| two_wheeler | 4239 | 20% | 1.28 / 1.61 / 1.85 | 0.38 / 0.54 / 0.64 | 1.35 / 1.49 / 1.59 | 40 / 170 / 539 | 3.40 / 6.54 / 13.71 |
| pedestrian | 4022 | 44% | 0.46 / 0.79 / 1.12 | 0.20 / 0.41 / 0.63 | 1.24 / 1.43 / 1.64 | 13 / 39 / 242 | 3.73 / 11.11 / 22.60 |
| unknown | 383 | 62% | 0.30 / 1.15 / 3.02 | 0.11 / 0.36 / 1.56 | 0.65 / 0.88 / 1.56 | 13 / 54 / 805 | 3.39 / 5.83 / 14.30 |
| car | 194 | 35% | 2.37 / 3.34 / 3.93 | 1.27 / 1.57 / 1.84 | 1.45 / 1.56 / 1.66 | 91 / 592 / 2185 | 3.38 / 6.25 / 12.29 |
| large_vehicle | 56 | 100% | 2.19 / 5.41 / 6.77 | 0.99 / 2.23 / 2.43 | 2.55 / 2.66 / 2.69 | 42 / 1622 / 6786 | 2.92 / 4.30 / 14.89 |

#### Visualisations

* `outputs/visualizations/09_bev_representative.png` — 6 representative frames (BEV, labels)
* `outputs/visualizations/09_frame_<frame>_o3d.png` — Open3D renders with 3D boxes (blue = foreground points; red car, orange large vehicle, cyan two-wheeler, green pedestrian, grey unknown)
* `outputs/visualizations/09_bev_montage.png` — 16 frames spread over the 300 s
* `outputs/visualizations/09_detection_sanity.png` — detections/frame, positions, dims

#### Known failure modes


_(excerpt; full text in `outputs/reports/09_detection_report.md`)_

From `outputs/reports/09_detector_survey.md`:

### T08a — Detector survey: pretrained deep 3D detectors vs. a classical static-sensor pipeline

Author: A3 (3D Object Detection Engineer). Time-boxed (~20 min) evidence-based check. **No deep model was
run, so no model results are reported.**

#### 1. Can OpenPCDet / PointPillars / SECOND / CenterPoint run here?

Environment: Windows 11, Python 3.13.1 (MSC v.1942), torch 2.13.0+cu126 (`torch.cuda.is_available()` =
True), GTX 1650 4 GB.

| Component | Evidence (commands run on 2026-12-13) | Status |
|---|---|---|
| `spconv` (sparse conv, needed by SECOND / CenterPoint / PV-RCNN; not by PointPillars) | `pip index versions spconv-cu126` → 2.3.8, 2.3.7; `pip download spconv-cu126==2.3.8 cumm-cu126 --only-binary=:all:` saved `spconv_cu126-2.3.8-cp313-cp313-win_amd64.whl` and `cumm_cu126-0.8.2-cp313-cp313-win_amd64.whl` (downloaded to a scratch folder only; **not installed**) | prebuilt wheel exists |
| OpenPCDet (`pcdet`) | not on PyPI (`pip index versions pcdet` → no distribution). Must be cloned from GitHub and built with `python setup.py develop`, which compiles its own CUDA ops (`iou3d_nms`, `roiaware_pool3d`, `roipoint_pool3d`, `pointnet2_stack/batch`). | needs a source build |
| CUDA toolkit for building ops | `nvcc` on PATH = CUDA **11.6**; installed toolkits v11.6, v12.1, v12.2. torch is built for **12.6**. torch's cpp_extension tolerates a minor mismatch (12.2 vs 12.6) with a warning, but 11.6 on PATH would fail (major-version mismatch) | possible with env changes |
| MSVC | `vswhere` → VS Build Tools 2019 and 2026 present (`cl` not on PATH; needs a vcvars shell) | present |
| `torch-scatter` (used by some OpenPCDet models / mmdet3d) | `pip download torch-scatter==2.1.2 --only-binary=:all:` → no matching wheel for cp313/torch 2.13 | would need a source build |
| mmdet3d alternative | `mmcv` 2.x: no cp313 Windows binary wheel (`pip download mmcv==2.1.0 --only-binary` → none) | needs a source build |
| Pretrained checkpoints | OpenPCDet's model-zoo checkpoints are linked from its README for manual download (not checked online here) | not fetched |

Conclusion on runnability: a pretrained OpenPCDet model is **probably buildable with effort** (clone,
switch PATH to CUDA 12.2 + vcvars, patch known Windows build issues in OpenPCDet's `setup.py`/ops,
install spconv-cu126 into the shared environment, fetch checkpoints manually). That is hours of
fragile work and would modify the shared Python environment that other agents use concurrently, for
a model that (Section 2) is not expected to transfer to this sensor. I did not attempt the build.

#### 2. Domain fit (the decisive argument)

| Aspect | KITTI / nuScenes training data | This capture (RoboSense E1R) |
|---|---|---|
| Sensor type | spinning mechanical LiDAR, 360° (nuScenes) / front 90° crop (KITTI) | solid-state **flash** LiDAR, fixed 144 × 192 pixel grid, ±70° az × ±44° el |
| Mount | on a car roof, ~1.73 m (KITTI) / ~1.84 m (nuScenes), horizontal | **static roadside pole, 2.63 m, pitched 20.6° down** (A2 calibration) |
| Angular resolution | HDL-64: ~0.08° az × 0.4° el; 32-beam nuScenes: ~0.33° × 1.33° | ~0.73° az × 0.61° el (≈1.3 cm/m) → at 20 m one pixel ≈ 0.25 m |
| Points per object | dense near the car; hundreds of points on a car at 20 m (HDL-64) | measured here (untruncated detections, median): car ~470 pts at 5–10 m, ~96 at 10–15 m, ~41 at 15–20 m; two-wheeler ~59 at 10–15 m, ~18 at 20–30 m. Ground visible only to ~15 m, so almost all detections are within 20 m |
| Intensity | KITTI reflectance 0–1, calibrated per beam | 0–255, median ~10 (different scale/statistics) |

_(excerpt; full text in `outputs/reports/09_detector_survey.md`)_

### 6.4 Tracking

From `outputs/reports/10_tracking_report.md`:

### Phase 9 — Multi-object tracking report (A4)

#### Method
* Constant-velocity Kalman filter in the **level frame** on a reference point (x, y, vx, vy);
  z smoothed by EMA; per-track size samples kept (median & p90 reported — detector dims are lower bounds).
* dt from the **per-detection acquisition time `t`** (sensor clock), not a fixed 0.1 s; coasting
  predictions use frame `sensor_ts` + 0.048 s (mid-readout).
* Reference point: **size_compensated** — the observed box centre is shifted away from the
  sensor along the box long/short axes by half of (track p90 size − observed size), clipped to
  2.5 m, after 3 size samples.
  This anchors the estimate on the visible near faces and removes most of the visible-side bias (unit test:
  car centre RMS error reduced by > 40 % on synthetic data; long vehicles improve less until their full
  length has been seen).
* Association: Hungarian (scipy `linear_sum_assignment`), cost = Mahalanobis² (S = HPHᵀ+R) +
  0.5 × size dissimilarity (height, width). Gates: Mahalanobis² ≤
  13.8 and displacement ≤ 1.5 m +
  40.0 m/s × dt.
* Management: tentative at birth → confirmed after 3 hits within
  5 frames; confirmed tracks coast ≤ 12
  frames; tentative tracks die after 1 misses; trailing coasted rows
  trimmed at termination. Row `state` is the online state (first hits of a later-confirmed track are
  `tentative`) — **select tracks with `tracks_summary.confirmed`**.
* Output x, y = filtered (size-compensated) centre; l, w, h in `track_states.csv` = track running p90
  of observed sizes up to that frame; `tracks_summary` has median & p90 over the whole track.

#### Results
| quantity | value |
|---|---|
| detections (kept / raw) | 8894 / 8894 |
| frames processed | 2999 |
| tracks total (incl. tentative) | 193 |
| confirmed tracks | 180 (moving, disp > 5 m: 168; stationary: 12) |
| detections in confirmed tracks | 99.8 % |
| coasted state rows | 311 of 9205 |
| median speed of moving tracks (median / p10 / p90 / max) | 6.0 / 2.8 / 8.1 / 10.8 m/s |

_(excerpt; full text in `outputs/reports/10_tracking_report.md`)_

### 6.5 Road model and direction classification

From `outputs/reports/11_road_model.md`:

### Road model and direction classification (Phase 10, heuristic, data-derived)

* Axis (level frame): u = (0.352, -0.936), heading -69.4 deg; axial concentration R = 0.993 from 160 moving confirmed tracks (net displacement >= 8.0 m).
* Origin (centroid of moving-track positions): (6.58, -5.11).
* A: left -> right as seen from the sensor (toward -y), while moving away from the sensor; heading -69 deg in level XY
* B: right -> left as seen from the sensor (toward +y), while approaching the sensor; heading +111 deg in level XY
* Counting line s0 = -6.50 m; observation zone s in [-12.0, 12.0], d in [-4.1, 5.2] m.

#### Lanes (GMM with BIC on per-track median lateral offset)

| lane | direction | d_min | d_max | centre | sd | n tracks |
|---|---|---|---|---|---|---|
| B1 | B | -4.13 | 0.70 | -1.19 | 0.88 | 124 |
| A1 | A | 1.35 | 5.18 | 3.18 | 0.78 | 36 |

#### Zones (road coordinates)

| zone | values | source |
|---|---|---|
| observation | {'s_min': -12.0, 's_max': 12.0, 'd_min': -4.13, 'd_max': 5.18} | data |
| counting_line_s | {'s': -6.5} | data |
| approach_A | {'s_min': -12.0, 's_max': -6.5, 'd_min': 1.35, 'd_max': 5.18} | data |
| approach_B | {'s_min': -6.5, 's_max': 12.0, 'd_min': -4.13, 'd_max': 0.7} | data |
| gate | {'s_min': None, 's_max': None, 'd_min': None, 'd_max': None} | unavailable |

#### Entry / exit mapping: **unconfirmed**

Rule (user-confirmed): toward the gate = EXIT, away from the gate = ENTRY. gate_side = None, entry direction = None.

Evidence examined:

* static structure spanning >= 60% of the carriageway width: none (max span 21% at s = 11.5)
* 1 of 165 directional tracks stop (windowed speed < 0.5 m/s) at s = [-1.2]
* traversal speed A along s: [-12,-9]=5.8, [-9,-6]=6.5, [-6,-3]=6.6, [-3,0]=6.8, [0,3]=6.9, [3,6]=6.9, [6,9]=7.2, [9,12]=7.3 m/s
* traversal speed B along s: [-12,-9]=6.3, [-9,-6]=6.0, [-6,-3]=5.9, [-3,0]=6.1, [0,3]=6.3, [3,6]=6.6, [6,9]=7.3, [9,12]=7.7 m/s

_(excerpt; full text in `outputs/reports/11_road_model.md`)_

### 6.6 Road-user classification

From `outputs/reports/12_classification_rules.md`:

### Vehicle size classification rules (Phase 11) — HEURISTIC

Classes are assigned from box dimensions only (no appearance model, no ground truth). LiDAR boxes
cover only the faces visible to the sensor, so per-frame l/w/h are lower bounds; each track uses
the p90 of l, w, h over 'good' frames (detection not truncated, >= 30 points, min range <= 45.0 m). With < 3 good frames all observed frames are used (confidence low); with < 3 observed frames the track is Uncertain.

#### Rules (ordered; first match wins)

1. `Bus: l>=8.5 & w>=1.8 & 2.7<=h<=3.9`
2. `Truck: l>=6.0 & h>=2.4 — may include partially-seen buses (length is a lower bound)`
3. `LCV: 4.0<=l<=7.0 & w>=1.3 & 1.95<=h<=3.2`
4. `SUV/MUV: 3.4<=l<=5.6 & w>=1.3 & 1.68<=h<=2.1`
5. `Car: 2.8<=l<=5.2 & w>=1.2 & 1.0<=h<=1.75`
6. `Car: 1.4<=l<=2.8 & 1.4<=w<=2.1 & 1.2<=h<=1.75 (confidence <= low) — car width/height but short visible length (front/rear face only)`
7. `Two-wheeler: 1.0<=l<=2.8 & w<=1.3 & 0.9<=h<=2.1 & v>=7.0`
8. `Two-wheeler: 1.0<=l<=2.8 & w<=1.3 & 0.9<=h<=2.1 & v>=5.0 (confidence <= medium) — 18-25 km/h: typical scooter/motorcycle speed at the gate; a fast bicycle is possible`
9. `Uncertain: 1.0<=l<=2.8 & w<=1.3 & 0.9<=h<=2.1 & v>=3.0 — 11-18 km/h: bicycle and motorised two-wheeler both plausible`
10. `Bicycle: 1.0<=l<=2.8 & w<=1.3 & 0.9<=h<=2.1 & v>=0.0 (confidence <= low) — two-wheeler size below 11 km/h (could also be a slow / pushed motorcycle)`
11. `Pedestrian: l<=1.2 & w<=1.0 & 1.0<=h<=2.1 & v<=2.5 (confidence <= medium)`
12. `Uncertain: l<=1.2 & w<=1.0 & 0.9<=h<=2.1 — small but fast: partially seen two-wheeler?`
13. `Other-motor: l>=0.5`

Speed (`v`, median tracker speed, m/s) is used only for two-wheeler- and pedestrian-sized objects, as soft evidence to keep non-motorised road users (Bicycle, Pedestrian) separate (configs/site_gate5.yaml).

Anything not matching (e.g. smaller than a two-wheeler) → Uncertain. 'Other' collects vehicle-
sized objects outside all ranges (e.g. 3-wheeler autos, tractors, oddly-truncated boxes).

#### Observed distributions (moving confirmed tracks, aggregated dims in m)

| quantile | l | w | h | good frames | median speed m/s |
|---|---|---|---|---|---|
| 0.05 | 0.72 | 0.42 | 1.44 | 3 | 1.31 |
| 0.10 | 1.54 | 0.50 | 1.45 | 13 | 2.62 |
| 0.25 | 1.63 | 0.57 | 1.49 | 20 | 4.64 |
| 0.50 | 1.77 | 0.63 | 1.53 | 25 | 6.06 |

_(excerpt; full text in `outputs/reports/12_classification_rules.md`)_

### 6.7 Counting and traffic analytics

From `outputs/reports/13_counts.md`:

### Direction-wise vehicle counts (Phase 12)

Counting line s0 = -6.5 m along the data-derived road axis (see 11_road_model.md). Observation period: 2026-10-13 17:35:00.007112 – 2026-10-13 17:39:59.812526 IST (frame_meta wall clock).

* Direction A (entry/exit mapping unconfirmed) — left -> right as seen from the sensor (toward -y), while moving away from the sensor; heading -69 deg in level XY
* Direction B (entry/exit mapping unconfirmed) — right -> left as seen from the sensor (toward +y), while approaching the sensor; heading +111 deg in level XY

#### Category x direction (groups in separate blocks; HEURISTIC classes)

| Group | Vehicle Category | Direction A | Direction B | Total |
|---|---|---|---|---|
| Motor vehicles | Two-wheeler | 24 | 80 | 104 |
| Motor vehicles | Car | 1 | 7 | 8 |
| Motor vehicles | SUV/MUV | 0 | 0 | 0 |
| Motor vehicles | LCV | 0 | 0 | 0 |
| Motor vehicles | Bus | 0 | 0 | 0 |
| Motor vehicles | Truck | 0 | 0 | 0 |
| Motor vehicles | Other-motor | 0 | 3 | 3 |
| Motor vehicles | Subtotal motor vehicles | 25 | 90 | 115 |
| Non-motorized | Bicycle | 1 | 6 | 7 |
| Non-motorized | Pedestrian | 3 | 7 | 10 |
| Non-motorized | Subtotal non-motorized | 4 | 13 | 17 |
| Unknown | Uncertain | 3 | 21 | 24 |
| All | Total | 32 | 124 | 156 |

#### By road-user group

| group | Direction A | Direction B | Total |
|---|---|---|---|
| motor_vehicle | 25 | 90 | 115 |
| non_motorized | 4 | 13 | 17 |
| unknown | 3 | 21 | 24 |
| all | 32 | 124 | 156 |

#### Entry / exit (mapping status: **unconfirmed**)

_(excerpt; full text in `outputs/reports/13_counts.md`)_

From `outputs/reports/13_traffic_analytics.md`:

### Traffic analytics (Phase 13) — Gate 5, IIT Roorkee

Observation period 300 s. Direction A (entry/exit mapping unconfirmed): left -> right as seen from the sensor (toward -y), while moving away from the sensor; heading -69 deg in level XY. Direction B (entry/exit mapping unconfirmed): right -> left as seen from the sensor (toward +y), while approaching the sensor; heading +111 deg in level XY.
Entry/exit mapping: **unconfirmed**.

#### Flow (veh/h) by group

* A: Motor vehicles 300, Non-motorized 48, Unknown (Uncertain) 36
* B: Motor vehicles 1081, Non-motorized 156, Unknown (Uncertain) 252

#### Zone speeds (m/s, reliable tracks)

* A / Motor vehicles: n=27, mean=6.94, median=6.88, std=1.45, p10=4.99, p90=8.57, min=4.00, max=10.64
* A / Non-motorized: n=4, mean=1.47, median=1.19, std=0.70, p10=1.06, p90=2.12, min=1.02, max=2.51
* A / Unknown (Uncertain): n=3, mean=3.73, median=3.67, std=0.36, p10=3.46, p90=4.03, min=3.41, max=4.12
* B / Motor vehicles: n=94, mean=6.59, median=6.52, std=1.33, p10=5.18, p90=8.38, min=2.50, max=9.21
* B / Non-motorized: n=13, mean=1.39, median=1.30, std=0.69, p10=0.94, p90=2.20, min=0.06, max=2.95
* B / Unknown (Uncertain): n=22, mean=4.12, median=4.37, std=0.65, p10=3.13, p90=4.81, min=3.01, max=4.86

Speed reliability: {'n_tracks_ok': 163, 'n_tracks_low': 0, 'rule': 'ok if >=3 obs and >=0.5 s in zone and filter speed agrees with displacement/time within max(1.5 m/s, 20%)'}

#### Headways at the line (motor vehicles)

* A: n=24, mean=11.78, median=10.31, std=9.36, p10=1.61, p90=27.12, min=0.30, max=32.21
* B: n=89, mean=3.30, median=2.40, std=2.73, p10=0.65, p90=7.14, min=0.07, max=11.37

#### Density (road users in zone per frame)

* motor_vehicle: A n=2999, mean=0.30, median=0.00, std=0.55, p10=0.00, p90=1.00, min=0.00, max=3.00; B n=2999, mean=1.03, median=1.00, std=0.94, p10=0.00, p90=2.00, min=0.00, max=5.00
* non_motorized: A n=2999, mean=0.20, median=0.00, std=0.47, p10=0.00, p90=1.00, min=0.00, max=2.00; B n=2999, mean=0.51, median=0.00, std=0.73, p10=0.00, p90=2.00, min=0.00, max=3.00
* unknown: A n=2999, mean=0.06, median=0.00, std=0.24, p10=0.00, p90=0.00, min=0.00, max=1.00; B n=2999, mean=0.31, median=0.00, std=0.58, p10=0.00, p90=1.00, min=0.00, max=3.00
* all: A n=2999, mean=0.56, median=0.00, std=0.76, p10=0.00, p90=2.00, min=0.00, max=3.00; B n=2999, mean=1.86, median=2.00, std=1.25, p10=0.00, p90=4.00, min=0.00, max=6.00

#### Spacing (approx. bumper gap, motor-motor same lane, m)


_(excerpt; full text in `outputs/reports/13_traffic_analytics.md`)_

### 6.8 Headway / tailgating

From `outputs/reports/14_tailgating_report.md`:

### Phase 14 — Headway & tailgating analysis (PRELIMINARY)

> PRELIMINARY, motor vehicles only (pedestrians/bicycles excluded; queued and gate-zone pairs measured but never flagged; entry/exit unconfirmed/unconfirmed): no ground truth; ground visible only to ~10-15 m, observation zone ~24 m along the road -> vehicles are visible ~3.6 s and pairs are rarely seen together (39 pairs simultaneously tracked >= 1.0 s). Lengths are LiDAR lower bounds (gaps = upper bounds). Crossing-only low time gaps are candidates, not verified events.

#### Method

* **Road coordinates**: `s = (p - origin)·axis`, `d = (p - origin)·lateral` from `road_model.json`; direction-signed progress `p = σ s`, `v = σ v_s` (σ = +1 for A, −1 for B) so that *ahead* = larger `p`.
* **Vehicle length**: p80 of the along-road box extent `l|cosΔψ| + w|sinΔψ|` over detected, non-truncated states, then clamped to class bounds from `configs/tailgating.yaml` (heuristic classes from A5). The LiDAR only sees the sensor-facing sides, so measured lengths are **lower bounds**; raising a length to the class minimum is recorded as `raised_to_class_min`.
* **Front reference point**: `observed_edge` — box centre + half the observed along-road extent in the direction of travel. Front-to-front distance `f2f = front_lead − front_follow` (= space headway).
* **Bumper gap** = `f2f − L_lead` (orientation correction: extent projected on the road axis; the leader's rear bumper lies `L_lead` behind its front). Because `L_lead` is a lower bound, the gap is an **upper bound** (errors make following look safer, not worse). Alternatives (observed rear edge, centre-based) are in the sensitivity section.
* **Timing**: each track state carries its own acquisition time (frame readout 95.7 ms). All tracks are interpolated (no extrapolation, gaps ≤ 0.35 s) onto a common 0.1 s grid before pairing.
* **Pairing**: at every grid time, the nearest vehicle ahead in the same direction and lane (lanes from lateral offset, flickers < 0.5 s suppressed, lane changes reported).
* **Time headway**: difference of the crossing times of the counting line `s0` by the FRONT point of both vehicles (consecutive crossings in the same direction & lane). This does not require the vehicles to be visible simultaneously. Inferred gap / time gap at the line assume constant speed.
* **Time gap** = bumper gap / follower speed; **TTC** = gap / closing speed only when closing speed > 0.5 m/s and both states detected & non-truncated.
* **Events** (thresholds separate from measurements): time gap < 1.0 s sustained ≥ 1.0 s (≥ 8 grid samples), follower ≥ 3.0 m/s, both tracks confirmed, ≥ 60% of samples with both vehicles detected. Severity by median time gap: {'critical': 0.5, 'high': 0.7, 'moderate': 1.0}. Confidence = observed fraction × (1−½·occluded fraction) × (1−½·truncated fraction) × continuity × length quality. Pairs never tracked together long enough but with a low crossing-inferred time gap are listed only as **candidates** (confidence capped at 0.4).

#### Site scope (Gate No. 5, IIT Roorkee)

* **Motor vehicles only** (`group == motor_vehicle` in A5's vehicle_classes.csv; heuristic classes). Directional confirmed tracks by group: {'motor_vehicle': 122, 'unknown': 26, 'non_motorized': 17}. Pedestrians, bicycles and Uncertain tracks are excluded from pairs, headway and tailgating statistics. A motor vehicle close behind a bicycle is listed separately as context only (1 pairs, `context_motor_behind_bicycle.csv`). Note: a bicycle/pedestrian between two motor vehicles is ignored when pairing, so the 'leader' is the nearest MOTOR vehicle ahead.
* **Traffic state per sample**: `gate_zone` if either vehicle is in the gate zone (unavailable (no gate zone in road_model or site config) -> gate-zone exclusion inactive); `queued` if either vehicle is slower than 2.0 m/s (site `queue.slow_speed_mps`) or inside an A5 queue interval (0 tracks); else `moving`. Headway and bumper distance are reported for ALL motor-vehicle pairs with this tag; states ['queued', 'gate_zone'] are never flagged. Follower must be ≥ 3.0 m/s to be flagged.
* **Same lane / staggered two-wheelers**: A5 provides one wide lane per direction, so a vehicle ahead is the leader only if it is in the same lane AND within ±0.8 m laterally; vehicles further to the side are skipped (parallel riding) and the follower pairs with the nearest vehicle ahead within tolerance. Pairs with lateral offset > 0.5 m are tagged `staggered`; longitudinally overlapping pairs (gap < 0) are `side_by_side` (offset) or `overlap` (in line, i.e. measurement error) and are never flagged. Staggered policy: `tag` (flagged but tagged, confidence ×0.7). The same lateral rule is used for consecutive counting-line crossings.
* **Entry/exit**: user rule *toward gate = EXIT*; mapping from road_model.json `entry_exit`: A: Direction A (entry/exit mapping unconfirmed); B: Direction B (entry/exit mapping unconfirmed). Data-derived direction descriptions: A: A: left -> right as seen from the sensor (toward -y), while moving away from the sensor; heading -69 deg in level XY; B: B: right -> left as seen from the sensor (toward +y), while approaching the sensor; heading +111 deg in level XY

* **Excluded (not following, reported separately)**: 101 ahead/behind combinations — following only if leader ahead, bumper gap > 0 and lateral offset <= 0.8 m; others listed in excluded_side_by_side.csv. Counts by source × direction: {'A': {'crossing_lateral_offset': 10, 'crossing_negative_gap': 0, 'simultaneous_lateral_offset': 9, 'simultaneous_negative_gap_overlap': 0, 'simultaneous_negative_gap_side_by_side': 0}, 'B': {'crossing_lateral_offset': 32, 'crossing_negative_gap': 1, 'simultaneous_lateral_offset': 43, 'simultaneous_negative_gap_overlap': 3, 'simultaneous_negative_gap_side_by_side': 3}}. A5's per-lane headways include such side-by-side pairs (min 0.07 s, negative gaps); the headways here do not.

##### Per direction

| direction | vehicles | sim. pairs | seq. pairs (moving / queued+gate) | median headway s | median gap m | events | candidates |
|---|---|---|---|---|---|---|---|
| Direction A (entry/exit mapping unconfirmed) | 28 | 10 | 23 (23 / 0) | 12.05 | 9.03 | 0 | 0 |
| Direction B (entry/exit mapping unconfirmed) | 94 | 64 | 89 (89 / 0) | 3.26 | 8.07 | 14 | 2 |

#### Results

* Vehicles analysed: **122** (Direction B (entry/exit mapping unconfirmed): 94, Direction A (entry/exit mapping unconfirmed): 28); lane changes detected: 0; length sources: {'measured': 113, 'raised_to_class_min': 9}

_(excerpt; full text in `outputs/reports/14_tailgating_report.md`)_

### 6.9 Configuration files (all thresholds)

* `configs/classification.yaml`
* `configs/counting.yaml`
* `configs/detection.yaml`
* `configs/preprocessing.yaml`
* `configs/report_viz.yaml`
* `configs/sensor_config.yaml`
* `configs/site_gate5.yaml`
* `configs/tailgating.yaml`
* `configs/tracking.yaml`

## 7. Counts

Counting line at s = -6.50 m along the data-derived road axis [0.3519183475857769, -0.9360307028257654] (origin [6.584472551361682, -5.1099465480171995]). Direction A = +axis. Direction A (entry/exit mapping unconfirmed) = A: left -> right as seen from the sensor (toward -y), while moving away from the sensor; heading -69 deg in level XY; Direction B (entry/exit mapping unconfirmed) = B: right -> left as seen from the sensor (toward +y), while approaching the sensor; heading +111 deg in level XY. Observation zone: {'s_min': -12.0, 's_max': 12.0, 'd_min': -4.132590557043546, 'd_max': 5.1791932859790615}.

### 7.1 Counts by road-user group and direction (entry/exit status from road_model.json)

| group | Direction A (entry/exit mapping unconfirmed) | Direction B (entry/exit mapping unconfirmed) | total |
|---|---|---|---|
| motor_vehicle | 25 | 90 | 115 |
| non_motorized | 4 | 13 | 17 |
| unknown | 3 | 21 | 24 |
| all groups | 32 | 124 | 156 |


Groups are kept separate: motor_vehicle (Two-wheeler, Car, SUV/MUV, LCV, Bus, Truck, Other-motor), non_motorized (Bicycle, Pedestrian), unknown (Uncertain). Classification is **heuristic** (size + speed).


Entry/exit table as written by the counting step (`counts_entry_exit.csv`; empty Entry/Exit columns = mapping not confirmed):

| group | Entry | Exit | Direction A (mapping unconfirmed) | Direction B (mapping unconfirmed) | Total | entry_direction | status |
|---|---|---|---|---|---|---|---|
| motor_vehicle | not available | not available | 25 | 90 | 115 | not available | unconfirmed |
| non_motorized | not available | not available | 4 | 13 | 17 | not available | unconfirmed |
| unknown | not available | not available | 3 | 21 | 24 | not available | unconfirmed |
| all | not available | not available | 32 | 124 | 156 | not available | unconfirmed |

### 7.2 Summary table (direction × category)

| Group | Vehicle Category | Direction A | Direction B | Total |
|---|---|---|---|---|
| Motor vehicles | Two-wheeler | 24 | 80 | 104 |
| Motor vehicles | Car | 1 | 7 | 8 |
| Motor vehicles | SUV/MUV | 0 | 0 | 0 |
| Motor vehicles | LCV | 0 | 0 | 0 |
| Motor vehicles | Bus | 0 | 0 | 0 |
| Motor vehicles | Truck | 0 | 0 | 0 |
| Motor vehicles | Other-motor | 0 | 3 | 3 |
| Motor vehicles | Subtotal motor vehicles | 25 | 90 | 115 |
| Non-motorized | Bicycle | 1 | 6 | 7 |
| Non-motorized | Pedestrian | 3 | 7 | 10 |
| Non-motorized | Subtotal non-motorized | 4 | 13 | 17 |
| Unknown | Uncertain | 3 | 21 | 24 |
| All | Total | 32 | 124 | 156 |

### 7.3 Direction-wise

| direction | crossings | median speed (km/h) | p85 speed (km/h) |
|---|---|---|---|
| Direction A (entry/exit mapping unconfirmed) | 32 | 22.2 | 26.6 |
| Direction B (entry/exit mapping unconfirmed) | 124 | 21.1 | 26.6 |

Tracks by direction class (`track_direction.csv`, includes non-crossing tracks): B: 129, A: 36, uncertain: 26, stationary: 2

![Confirmed trajectories coloured by direction](../../outputs/visualizations/views/08_direction.png)

*Confirmed trajectories coloured by direction* (`outputs/visualizations/views/08_direction.png`)

![Cumulative crossings and category × direction](../../outputs/visualizations/views/06_counting.png)

*Cumulative crossings and category × direction* (`outputs/visualizations/views/06_counting.png`)

### 7.4 Category-wise (size + speed, heuristic)

Track categories (`vehicle_classes.csv`; heuristic):


| category | tracks |
|---|---|
| Two-wheeler | 112 |
| Uncertain | 32 |
| Pedestrian | 12 |
| Car | 9 |
| Bicycle | 9 |
| Other-motor | 5 |
| Truck | 1 |

| item | value |
|---|---|
| categories_moving_tracks.Two-wheeler | 108 |
| categories_moving_tracks.Car | 8 |
| categories_moving_tracks.SUV/MUV | 0 |
| categories_moving_tracks.LCV | 0 |
| categories_moving_tracks.Bus | 0 |
| categories_moving_tracks.Truck | 1 |
| categories_moving_tracks.Other-motor | 5 |
| categories_moving_tracks.Bicycle | 7 |
| categories_moving_tracks.Pedestrian | 10 |
| categories_moving_tracks.Uncertain | 26 |
| groups_moving_tracks.motor_vehicle | 122 |
| groups_moving_tracks.non_motorized | 17 |
| groups_moving_tracks.unknown | 26 |
| categories_all_confirmed.Two-wheeler | 112 |
| categories_all_confirmed.Uncertain | 32 |
| categories_all_confirmed.Pedestrian | 12 |
| categories_all_confirmed.Car | 9 |
| categories_all_confirmed.Bicycle | 9 |
| categories_all_confirmed.Other-motor | 5 |
| categories_all_confirmed.Truck | 1 |
| n_tracks | 180 |
| heuristic | yes |

![Classification: length vs height per track](../../outputs/visualizations/views/07_size_scatter.png)

*Classification: length vs height per track* (`outputs/visualizations/views/07_size_scatter.png`)

## 8. Traffic analytics

#### `outputs/traffic_analytics/traffic_analytics_summary.json`

| item | value |
|---|---|
| observation_s | 299.80 |
| direction_labels.A | A: left -> right as seen from the sensor (toward -y), while moving away from the sensor; heading -69 deg in level XY |
| direction_labels.B | B: right -> left as seen from the sensor (toward +y), while approaching the sensor; heading +111 deg in level XY |
| direction_display.A | Direction A (entry/exit mapping unconfirmed) |
| direction_display.B | Direction B (entry/exit mapping unconfirmed) |
| entry_exit.status | unconfirmed |
| entry_exit.entry_direction | not available |
| entry_exit.gate_side | not available |
| entry_exit.rule | toward the gate = EXIT, away from the gate = ENTRY |
| counts.A.motor_vehicle | 25 |
| counts.A.non_motorized | 4 |
| counts.A.unknown | 3 |
| counts.B.motor_vehicle | 90 |
| counts.B.non_motorized | 13 |
| counts.B.unknown | 21 |
| flow_veh_per_h.A.motor_vehicle | 300.20 |
| flow_veh_per_h.A.non_motorized | 48.03 |
| flow_veh_per_h.A.unknown | 36.02 |
| flow_veh_per_h.B.motor_vehicle | 1,080.72 |
| flow_veh_per_h.B.non_motorized | 156.10 |
| flow_veh_per_h.B.unknown | 252.17 |
| speed_mps_zone_reliable.A.motor_vehicle.n | 27 |
| speed_mps_zone_reliable.A.motor_vehicle.mean | 6.94 |
| speed_mps_zone_reliable.A.motor_vehicle.median | 6.88 |
| speed_mps_zone_reliable.A.motor_vehicle.std | 1.45 |
| speed_mps_zone_reliable.A.motor_vehicle.p10 | 4.99 |
| speed_mps_zone_reliable.A.motor_vehicle.p90 | 8.57 |
| speed_mps_zone_reliable.A.motor_vehicle.min | 4.00 |
| speed_mps_zone_reliable.A.motor_vehicle.max | 10.64 |
| speed_mps_zone_reliable.A.non_motorized.n | 4 |
| speed_mps_zone_reliable.A.non_motorized.mean | 1.47 |
| speed_mps_zone_reliable.A.non_motorized.median | 1.19 |
| speed_mps_zone_reliable.A.non_motorized.std | 0.70 |
| speed_mps_zone_reliable.A.non_motorized.p10 | 1.06 |
| speed_mps_zone_reliable.A.non_motorized.p90 | 2.12 |
| speed_mps_zone_reliable.A.non_motorized.min | 1.02 |
| speed_mps_zone_reliable.A.non_motorized.max | 2.51 |
| speed_mps_zone_reliable.A.unknown.n | 3 |
| speed_mps_zone_reliable.A.unknown.mean | 3.73 |
| speed_mps_zone_reliable.A.unknown.median | 3.67 |
| speed_mps_zone_reliable.A.unknown.std | 0.36 |
| speed_mps_zone_reliable.A.unknown.p10 | 3.46 |
| speed_mps_zone_reliable.A.unknown.p90 | 4.03 |
| speed_mps_zone_reliable.A.unknown.min | 3.41 |
| speed_mps_zone_reliable.A.unknown.max | 4.12 |
| speed_mps_zone_reliable.B.motor_vehicle.n | 94 |
| speed_mps_zone_reliable.B.motor_vehicle.mean | 6.59 |
| speed_mps_zone_reliable.B.motor_vehicle.median | 6.52 |
| speed_mps_zone_reliable.B.motor_vehicle.std | 1.33 |
| speed_mps_zone_reliable.B.motor_vehicle.p10 | 5.18 |
| speed_mps_zone_reliable.B.motor_vehicle.p90 | 8.38 |
| speed_mps_zone_reliable.B.motor_vehicle.min | 2.50 |
| speed_mps_zone_reliable.B.motor_vehicle.max | 9.21 |
| speed_mps_zone_reliable.B.non_motorized.n | 13 |
| speed_mps_zone_reliable.B.non_motorized.mean | 1.39 |
| speed_mps_zone_reliable.B.non_motorized.median | 1.30 |
| speed_mps_zone_reliable.B.non_motorized.std | 0.69 |
| speed_mps_zone_reliable.B.non_motorized.p10 | 0.94 |
| speed_mps_zone_reliable.B.non_motorized.p90 | 2.20 |
| speed_mps_zone_reliable.B.non_motorized.min | 0.06 |
| speed_mps_zone_reliable.B.non_motorized.max | 2.95 |
| speed_mps_zone_reliable.B.unknown.n | 22 |
| speed_mps_zone_reliable.B.unknown.mean | 4.12 |
| speed_mps_zone_reliable.B.unknown.median | 4.37 |
| speed_mps_zone_reliable.B.unknown.std | 0.65 |
| speed_mps_zone_reliable.B.unknown.p10 | 3.13 |
| speed_mps_zone_reliable.B.unknown.p90 | 4.81 |
| speed_mps_zone_reliable.B.unknown.min | 3.01 |
| speed_mps_zone_reliable.B.unknown.max | 4.86 |
| speed_mps_at_line.A.motor_vehicle.n | 25 |
| speed_mps_at_line.A.motor_vehicle.mean | 6.54 |
| speed_mps_at_line.A.motor_vehicle.median | 6.51 |
| speed_mps_at_line.A.motor_vehicle.std | 1.25 |
| speed_mps_at_line.A.motor_vehicle.p10 | 4.95 |
| speed_mps_at_line.A.motor_vehicle.p90 | 7.98 |
| speed_mps_at_line.A.motor_vehicle.min | 4.30 |
| speed_mps_at_line.A.motor_vehicle.max | 9.66 |
| speed_mps_at_line.A.non_motorized.n | 4 |
| speed_mps_at_line.A.non_motorized.mean | 1.50 |
| speed_mps_at_line.A.non_motorized.median | 1.17 |
| speed_mps_at_line.A.non_motorized.std | 0.76 |
| speed_mps_at_line.A.non_motorized.p10 | 1.07 |
| speed_mps_at_line.A.non_motorized.p90 | 2.21 |
| speed_mps_at_line.A.non_motorized.min | 1.04 |
| speed_mps_at_line.A.non_motorized.max | 2.64 |
| speed_mps_at_line.A.unknown.n | 3 |
| speed_mps_at_line.A.unknown.mean | 3.74 |
| speed_mps_at_line.A.unknown.median | 3.66 |
| speed_mps_at_line.A.unknown.std | 0.34 |
| speed_mps_at_line.A.unknown.p10 | 3.49 |
| speed_mps_at_line.A.unknown.p90 | 4.02 |
| speed_mps_at_line.A.unknown.min | 3.44 |
| speed_mps_at_line.A.unknown.max | 4.11 |
| speed_mps_at_line.B.motor_vehicle.n | 90 |
| speed_mps_at_line.B.motor_vehicle.mean | 6.52 |
| speed_mps_at_line.B.motor_vehicle.median | 6.58 |
| speed_mps_at_line.B.motor_vehicle.std | 1.29 |
| speed_mps_at_line.B.motor_vehicle.p10 | 5.28 |
| speed_mps_at_line.B.motor_vehicle.p90 | 8.20 |
| speed_mps_at_line.B.motor_vehicle.min | 0.82 |
| speed_mps_at_line.B.motor_vehicle.max | 8.97 |
| speed_mps_at_line.B.non_motorized.n | 13 |
| speed_mps_at_line.B.non_motorized.mean | 1.49 |
| speed_mps_at_line.B.non_motorized.median | 1.29 |
| speed_mps_at_line.B.non_motorized.std | 0.60 |
| speed_mps_at_line.B.non_motorized.p10 | 1.02 |
| speed_mps_at_line.B.non_motorized.p90 | 2.32 |
| speed_mps_at_line.B.non_motorized.min | 0.92 |
| speed_mps_at_line.B.non_motorized.max | 3.00 |
| speed_mps_at_line.B.unknown.n | 21 |
| speed_mps_at_line.B.unknown.mean | 4.06 |
| speed_mps_at_line.B.unknown.median | 4.29 |
| speed_mps_at_line.B.unknown.std | 0.77 |
| speed_mps_at_line.B.unknown.p10 | 3.08 |
| speed_mps_at_line.B.unknown.p90 | 4.78 |
| speed_mps_at_line.B.unknown.min | 2.27 |
| speed_mps_at_line.B.unknown.max | 5.28 |
| speed_reliability.n_tracks_ok | 163 |
| speed_reliability.n_tracks_low | 0 |
| speed_reliability.rule | ok if >=3 obs and >=0.5 s in zone and filter speed agrees with displacement/time within max(1.5 m/s, 20%) |
| vehicles_in_zone_per_frame.motor_vehicle.A.n | 2,999 |
| vehicles_in_zone_per_frame.motor_vehicle.A.mean | 0.30 |
| vehicles_in_zone_per_frame.motor_vehicle.A.median | 0.00 |
| vehicles_in_zone_per_frame.motor_vehicle.A.std | 0.55 |
| vehicles_in_zone_per_frame.motor_vehicle.A.p10 | 0.00 |
| vehicles_in_zone_per_frame.motor_vehicle.A.p90 | 1.00 |
| vehicles_in_zone_per_frame.motor_vehicle.A.min | 0.00 |
| vehicles_in_zone_per_frame.motor_vehicle.A.max | 3.00 |
| vehicles_in_zone_per_frame.motor_vehicle.B.n | 2,999 |
| vehicles_in_zone_per_frame.motor_vehicle.B.mean | 1.03 |
| vehicles_in_zone_per_frame.motor_vehicle.B.median | 1.00 |
| vehicles_in_zone_per_frame.motor_vehicle.B.std | 0.94 |
| vehicles_in_zone_per_frame.motor_vehicle.B.p10 | 0.00 |
| vehicles_in_zone_per_frame.motor_vehicle.B.p90 | 2.00 |
| vehicles_in_zone_per_frame.motor_vehicle.B.min | 0.00 |
| vehicles_in_zone_per_frame.motor_vehicle.B.max | 5.00 |
| vehicles_in_zone_per_frame.non_motorized.A.n | 2,999 |
| vehicles_in_zone_per_frame.non_motorized.A.mean | 0.20 |
| vehicles_in_zone_per_frame.non_motorized.A.median | 0.00 |
| vehicles_in_zone_per_frame.non_motorized.A.std | 0.47 |
| vehicles_in_zone_per_frame.non_motorized.A.p10 | 0.00 |
| vehicles_in_zone_per_frame.non_motorized.A.p90 | 1.00 |
| vehicles_in_zone_per_frame.non_motorized.A.min | 0.00 |
| vehicles_in_zone_per_frame.non_motorized.A.max | 2.00 |
| vehicles_in_zone_per_frame.non_motorized.B.n | 2,999 |
| vehicles_in_zone_per_frame.non_motorized.B.mean | 0.51 |
| vehicles_in_zone_per_frame.non_motorized.B.median | 0.00 |
| vehicles_in_zone_per_frame.non_motorized.B.std | 0.73 |
| vehicles_in_zone_per_frame.non_motorized.B.p10 | 0.00 |
| vehicles_in_zone_per_frame.non_motorized.B.p90 | 2.00 |
| vehicles_in_zone_per_frame.non_motorized.B.min | 0.00 |
| vehicles_in_zone_per_frame.non_motorized.B.max | 3.00 |
| vehicles_in_zone_per_frame.unknown.A.n | 2,999 |
| vehicles_in_zone_per_frame.unknown.A.mean | 0.06 |
| vehicles_in_zone_per_frame.unknown.A.median | 0.00 |
| vehicles_in_zone_per_frame.unknown.A.std | 0.24 |
| vehicles_in_zone_per_frame.unknown.A.p10 | 0.00 |
| vehicles_in_zone_per_frame.unknown.A.p90 | 0.00 |
| vehicles_in_zone_per_frame.unknown.A.min | 0.00 |
| vehicles_in_zone_per_frame.unknown.A.max | 1.00 |
| vehicles_in_zone_per_frame.unknown.B.n | 2,999 |
| vehicles_in_zone_per_frame.unknown.B.mean | 0.31 |
| vehicles_in_zone_per_frame.unknown.B.median | 0.00 |
| vehicles_in_zone_per_frame.unknown.B.std | 0.58 |
| vehicles_in_zone_per_frame.unknown.B.p10 | 0.00 |
| vehicles_in_zone_per_frame.unknown.B.p90 | 1.00 |
| vehicles_in_zone_per_frame.unknown.B.min | 0.00 |
| vehicles_in_zone_per_frame.unknown.B.max | 3.00 |
| vehicles_in_zone_per_frame.all.A.n | 2,999 |
| vehicles_in_zone_per_frame.all.A.mean | 0.56 |
| vehicles_in_zone_per_frame.all.A.median | 0.00 |
| vehicles_in_zone_per_frame.all.A.std | 0.76 |
| vehicles_in_zone_per_frame.all.A.p10 | 0.00 |
| vehicles_in_zone_per_frame.all.A.p90 | 2.00 |
| vehicles_in_zone_per_frame.all.A.min | 0.00 |
| vehicles_in_zone_per_frame.all.A.max | 3.00 |
| vehicles_in_zone_per_frame.all.B.n | 2,999 |
| vehicles_in_zone_per_frame.all.B.mean | 1.86 |
| vehicles_in_zone_per_frame.all.B.median | 2.00 |
| vehicles_in_zone_per_frame.all.B.std | 1.25 |
| vehicles_in_zone_per_frame.all.B.p10 | 0.00 |
| vehicles_in_zone_per_frame.all.B.p90 | 4.00 |
| vehicles_in_zone_per_frame.all.B.min | 0.00 |
| vehicles_in_zone_per_frame.all.B.max | 6.00 |
| zone_length_m | 24.00 |
| headway_s_motor_vehicles.A.n | 24 |
| headway_s_motor_vehicles.A.mean | 11.78 |
| headway_s_motor_vehicles.A.median | 10.31 |
| headway_s_motor_vehicles.A.std | 9.36 |
| headway_s_motor_vehicles.A.p10 | 1.61 |
| headway_s_motor_vehicles.A.p90 | 27.12 |
| headway_s_motor_vehicles.A.min | 0.30 |
| headway_s_motor_vehicles.A.max | 32.21 |
| headway_s_motor_vehicles.B.n | 89 |
| headway_s_motor_vehicles.B.mean | 3.30 |
| headway_s_motor_vehicles.B.median | 2.40 |
| headway_s_motor_vehicles.B.std | 2.73 |
| headway_s_motor_vehicles.B.p10 | 0.65 |
| headway_s_motor_vehicles.B.p90 | 7.14 |
| headway_s_motor_vehicles.B.min | 0.07 |
| headway_s_motor_vehicles.B.max | 11.37 |
| headway_s_all_road_users.A.n | 31 |
| headway_s_all_road_users.A.mean | 9.25 |
| headway_s_all_road_users.A.median | 6.94 |
| headway_s_all_road_users.A.std | 8.24 |
| headway_s_all_road_users.A.p10 | 0.94 |
| headway_s_all_road_users.A.p90 | 23.50 |
| headway_s_all_road_users.A.min | 0.30 |
| headway_s_all_road_users.A.max | 29.63 |
| headway_s_all_road_users.B.n | 123 |
| headway_s_all_road_users.B.mean | 2.39 |
| headway_s_all_road_users.B.median | 1.88 |
| headway_s_all_road_users.B.std | 2.10 |
| headway_s_all_road_users.B.p10 | 0.40 |
| headway_s_all_road_users.B.p90 | 4.85 |
| headway_s_all_road_users.B.min | 0.03 |
| headway_s_all_road_users.B.max | 10.99 |
| gap_m_approx_motor_pairs.A.n | 86 |
| gap_m_approx_motor_pairs.A.mean | 5.21 |
| gap_m_approx_motor_pairs.A.median | 4.43 |
| gap_m_approx_motor_pairs.A.std | 4.33 |
| gap_m_approx_motor_pairs.A.p10 | -0.60 |
| gap_m_approx_motor_pairs.A.p90 | 10.95 |
| gap_m_approx_motor_pairs.A.min | -1.76 |
| gap_m_approx_motor_pairs.A.max | 12.57 |
| gap_m_approx_motor_pairs.B.n | 727 |
| gap_m_approx_motor_pairs.B.mean | 5.07 |
| gap_m_approx_motor_pairs.B.median | 4.11 |
| gap_m_approx_motor_pairs.B.std | 4.96 |
| gap_m_approx_motor_pairs.B.p10 | -0.82 |
| gap_m_approx_motor_pairs.B.p90 | 13.15 |
| gap_m_approx_motor_pairs.B.min | -4.33 |
| gap_m_approx_motor_pairs.B.max | 17.84 |
| queues.scope | motor vehicles in each direction's approach zone (gate zone unavailable) |
| queues.params.stopped_speed_mps | 0.50 |
| queues.params.slow_speed_mps | 2.00 |
| queues.params.max_gap_m | 8.00 |
| queues.params.min_stopped_s | 2.00 |
| queues.n_events | 0 |
| queues.max_queue_length_m.A | 0.00 |
| queues.max_queue_length_m.B | 0.00 |
| queues.frac_time_with_queue.A | 0.00 |
| queues.frac_time_with_queue.B | 0.00 |
| dimensions_by_category | {'group': 'motor_vehicle', 'category': 'Car', 'l_used_count': 8, 'l_used_median': 2.8005450000000005, 'l_used_min': 1.7758, 'l_used_max': 4.08835, 'w_used_count': 8, 'w_used_median': 1.72597, 'w_used_min': 1.4548, 'w_used_max': 1.8758, 'h_used_count': 8, 'h_used_median': 1.55883, 'h_used_min': 1.45668, 'h_used_max': 1.65358}, {'group': 'motor_vehicle', 'category': 'Other-motor', 'l_used_count': 3, 'l_used_median': 3.1016, 'l_used_min': 2.15792, 'l_used_max': 3.43265, 'w_used_count': 3, 'w_used_median': 0.9512, 'w_used_min': 0.9128, 'w_used_max': 1.1632600000000002, 'h_used_count': 3, 'h_used_median': 1.64005, 'h_used_min': 1.54925, 'h_used_max': 2.58534}, {'group': 'motor_vehicle', 'category': 'Two-wheeler', 'l_used_count': 104, 'l_used_median': 1.8000850000000002, 'l_used_min': 1.52706, 'l_used_max': 2.16912, 'w_used_count': 104, 'w_used_median': 0.62813, 'w_used_min': 0.47664, 'w_used_max': 0.7412, 'h_used_count': 104, 'h_used_median': 1.5229249999999999, 'h_used_min': 1.36202, 'h_used_max': 1.70172}, {'group': 'non_motorized', 'category': 'Bicycle', 'l_used_count': 7, 'l_used_median': 1.64006, 'l_used_min': 1.3366, 'l_used_max': 1.85781, 'w_used_count': 7, 'w_used_median': 0.63506, 'w_used_min': 0.49302, 'w_used_max': 0.98161, 'h_used_count': 7, 'h_used_median': 1.64294, 'h_used_min': 1.55984, 'h_used_max': 1.692}, {'group': 'non_motorized', 'category': 'Pedestrian', 'l_used_count': 10, 'l_used_median': 0.667855, 'l_used_min': 0.5815400000000001, 'l_used_max': 0.72577, 'w_used_count': 10, 'w_used_median': 0.40781999999999996, 'w_used_min': 0.30374, 'w_used_max': 0.4962, 'h_used_count': 10, 'h_used_median': 1.6359650000000001, 'h_used_min': 1.40389, 'h_used_max': 1.79301}, {'group': 'unknown', 'category': 'Uncertain', 'l_used_count': 24, 'l_used_median': 1.7012749999999999, 'l_used_min': 1.56114, 'l_used_max': 1.84827, 'w_used_count': 24, 'w_used_median': 0.59109, 'w_used_min': 0.41202, 'w_used_max': 0.66558, 'h_used_count': 24, 'h_used_median': 1.60202, 'h_used_min': 1.43904, 'h_used_max': 1.7026} |
| notes | categories and groups are HEURISTIC (size + speed), speeds: tracker velocity projected on the road axis; queue speeds: +-1 s displacement, gap_m_approx uses LiDAR box lengths (lower bounds) -> gaps are upper bounds, entry/exit mapping unconfirmed: results are per data direction A/B |

CSV outputs: `counting_diagnostics.csv`, `counts_by_group.csv`, `counts_direction_category.csv`, `counts_entry_exit.csv`, `crossing_events.csv`, `density_per_frame.csv`, `dimension_summary.csv`, `headways_by_direction.csv`, `headways_by_lane.csv`, `spacing_per_frame.csv`, `track_direction.csv`, `vehicle_classes.csv`, `volume_over_time.csv`, `volume_per_minute.csv`, `zone_speeds.csv`

## 9. Queue analysis (gate approach)

Queue summary (`traffic_analytics_summary.json` → `queues`):

| item | value |
|---|---|
| scope | motor vehicles in each direction's approach zone (gate zone unavailable) |
| params.stopped_speed_mps | 0.500 |
| params.slow_speed_mps | 2.000 |
| params.max_gap_m | 8.000 |
| params.min_stopped_s | 2.000 |
| n_events | 0 |
| max_queue_length_m.A | 0.000 |
| max_queue_length_m.B | 0.000 |
| frac_time_with_queue.A | 0.000 |
| frac_time_with_queue.B | 0.000 |


**No queue was detected** in the 300 s capture with these parameters (no motor vehicle stopped or crawled in a platoon within an approach zone). The gate zone itself is not identified in the data, so queueing at the barrier outside the observed road section cannot be assessed.

#### `outputs/traffic_analytics/queue_events.csv`: 0 rows (no queue events)

#### `outputs/traffic_analytics/queue_timeseries.csv` (summary over 5998 rows)

| direction | frames | frames_with_slow | frames_with_stopped | max_slow | max_stopped | max_queue_length_m |
|---|---|---|---|---|---|---|
| Direction A (entry/exit mapping unconfirmed) | 2,999 | 0 | 0 | 0 | 0 | 0.00 |
| Direction B (entry/exit mapping unconfirmed) | 2,999 | 0 | 0 | 0 | 0 | 0.00 |


Queue parameters (`configs/site_gate5.yaml`): {'stopped_speed_mps': 0.5, 'slow_speed_mps': 2.0, 'max_gap_m': 8.0, 'min_stopped_s': 2.0}. Gate zone: {'s_min': None, 's_max': None, 'd_min': None, 'd_max': None, 'source': 'unavailable'}.

## 10. Tailgating analysis (PRELIMINARY)

> All headway / tailgating figures are **preliminary**: they rest on LiDAR-derived box extents and tracked positions of a single roadside flash LiDAR (occlusion, truncated boxes, ~1.4 m intra-frame motion at 15 m/s), and thresholds that are configuration choices (`configs/tailgating.yaml`), not legal definitions. Scope per site config: {'road_user_group': 'motor_vehicle', 'exclude_in_gate_zone': True, 'exclude_when_queued': True, 'min_follower_speed_mps': 3.0}.

| item | value |
|---|---|
| preliminary | yes |
| note | PRELIMINARY, motor vehicles only (pedestrians/bicycles excluded; queued and gate-zone pairs measured but never flagged; entry/exit unconfirmed/unconfirmed): no ground truth; ground visible only to ~10-15 m, observation zone ~24 m along the road -> vehicles are visible ~3.6 s and pairs are rarely seen together (39 pairs simultaneously tracked >= 1.0 s). Lengths are LiDAR lower bounds (gaps = upper bounds). Crossing-only low time gaps are candidates, not verified events. |
| thresholds.time_gap_threshold_s | 1.00 |
| thresholds.min_duration_s | 1.00 |
| thresholds.min_samples | 8 |
| thresholds.min_observed_frac | 0.60 |
| thresholds.min_follower_speed_mps | 3.00 |
| thresholds.require_both_confirmed | yes |
| thresholds.severity.critical | 0.50 |
| thresholds.severity.high | 0.70 |
| thresholds.severity.moderate | 1.00 |
| method.coordinates | road (s,d); direction-signed progress p = sigma*s |
| method.front_reference | observed_edge |
| method.gap | front-to-front - leader robust length |
| method.time_headway | difference of FRONT-point crossing times of the counting line s0 |
| method.timing | per-object timestamps interpolated to a common 0.1 s grid |
| method.length | p80 of along-road box extent (non-truncated, detected), clamped to classification-aware bounds (lower-bound bias) |
| scope.road_user_group | motor_vehicle |
| scope.tracks_by_group_directional.motor_vehicle | 122 |
| scope.tracks_by_group_directional.unknown | 26 |
| scope.tracks_by_group_directional.non_motorized | 17 |
| scope.excluded_from_flags | queued, gate_zone |
| scope.slow_speed_mps | 2.00 |
| scope.min_follower_speed_mps | 3.00 |
| scope.gate_zone | not available |
| scope.gate_zone_source | unavailable (no gate zone in road_model or site config) -> gate-zone exclusion inactive |
| scope.queue_intervals_tracks | 0 |
| scope.same_lane_lateral_tol_m | 0.80 |
| scope.stagger_lateral_min_m | 0.50 |
| scope.staggered_policy | tag |
| entry_exit.labels.A.role | not available |
| entry_exit.labels.A.status | unconfirmed |
| entry_exit.labels.A.label | Direction A (entry/exit mapping unconfirmed) |
| entry_exit.labels.B.role | not available |
| entry_exit.labels.B.status | unconfirmed |
| entry_exit.labels.B.label | Direction B (entry/exit mapping unconfirmed) |
| entry_exit.source_entry_exit.entry_direction | not available |
| entry_exit.source_entry_exit.exit_direction | not available |
| entry_exit.source_entry_exit.gate_side | not available |
| entry_exit.source_entry_exit.status | unconfirmed |
| entry_exit.source_entry_exit.source | unavailable |
| entry_exit.source_entry_exit.evidence | static structure spanning >= 60% of the carriageway width: none (max span 21% at s = 11.5), 1 of 165 directional tracks stop (windowed speed < 0.5 m/s) at s = [-1.2], traversal speed A along s: [-12,-9]=5.8, [-9,-6]=6.5, [-6,-3]=6.6, [-3,0]=6.8, [0,3]=6.9, [3,6]=6.9, [6,9]=7.2, [9,12]=7.3 m/s, traversal speed B along s: [-12,-9]=6.3, [-9,-6]=6.0, [-6,-3]=5.9, [-3,0]=6.1, [0,3]=6.3, [3,6]=6.6, [6,9]=7.3, [9,12]=7.7 m/s, no gate evidence: no static structure across the road and no consistent stopping location, sensor projects to s = -7.1 m, d = -4.4 m (beside the B lane); the user note 'sensor on the campus side of the gate' does not by itself fix whether the gate is at the +s or -s end, so it is not used as evidence |
| entry_exit.source_entry_exit.rule | toward the gate = EXIT, away from the gate = ENTRY |
| entry_exit.rule | toward gate = EXIT (user) |
| direction_descriptions.A | A: left -> right as seen from the sensor (toward -y), while moving away from the sensor; heading -69 deg in level XY |
| direction_descriptions.B | B: right -> left as seen from the sensor (toward +y), while approaching the sensor; heading +111 deg in level XY |
| per_direction.A.label | Direction A (entry/exit mapping unconfirmed) |
| per_direction.A.vehicles | 28 |
| per_direction.A.n_pairs_simultaneous | 10 |
| per_direction.A.n_pairs_sequential | 23 |
| per_direction.A.n_sequential_moving | 23 |
| per_direction.A.n_sequential_queued_or_gate | 0 |
| per_direction.A.frac_samples_moving | 0.98 |
| per_direction.A.n_events | 0 |
| per_direction.A.n_candidates | 0 |
| per_direction.A.spacing_stats.gap_m.n | 131 |
| per_direction.A.spacing_stats.gap_m.p10 | 5.26 |
| per_direction.A.spacing_stats.gap_m.median | 9.03 |
| per_direction.A.spacing_stats.gap_m.p90 | 14.62 |
| per_direction.A.spacing_stats.gap_m.min | 3.77 |
| per_direction.A.spacing_stats.f2f_m.n | 131 |
| per_direction.A.spacing_stats.f2f_m.p10 | 7.19 |
| per_direction.A.spacing_stats.f2f_m.median | 11.61 |
| per_direction.A.spacing_stats.f2f_m.p90 | 16.37 |
| per_direction.A.spacing_stats.f2f_m.min | 5.70 |
| per_direction.A.spacing_stats.time_gap_s.n | 131 |
| per_direction.A.spacing_stats.time_gap_s.p10 | 1.03 |
| per_direction.A.spacing_stats.time_gap_s.median | 1.40 |
| per_direction.A.spacing_stats.time_gap_s.p90 | 2.77 |
| per_direction.A.spacing_stats.time_gap_s.min | 0.90 |
| per_direction.A.spacing_stats.rel_speed_mps.n | 131 |
| per_direction.A.spacing_stats.rel_speed_mps.p10 | -4.19 |
| per_direction.A.spacing_stats.rel_speed_mps.median | -0.54 |
| per_direction.A.spacing_stats.rel_speed_mps.p90 | 1.05 |
| per_direction.A.spacing_stats.rel_speed_mps.min | -5.16 |
| per_direction.A.spacing_stats.samples_basis | simultaneous pair samples (0.1 s grid), moving, in_line or staggered (side-by-side/overlap excluded), follower speed >= min_follower_speed |
| per_direction.A.spacing_stats.time_headway_s.n | 23 |
| per_direction.A.spacing_stats.time_headway_s.p10 | 4.03 |
| per_direction.A.spacing_stats.time_headway_s.median | 12.05 |
| per_direction.A.spacing_stats.time_headway_s.p90 | 34.15 |
| per_direction.A.spacing_stats.time_headway_s.min | 1.12 |
| per_direction.A.spacing_stats.time_headway_s.frac_below_1s | 0.00 |
| per_direction.A.spacing_stats.time_headway_s.frac_below_2s | 0.04 |
| per_direction.A.spacing_stats.time_gap_inferred_s.n | 23 |
| per_direction.A.spacing_stats.time_gap_inferred_s.median | 11.74 |
| per_direction.A.spacing_stats.time_gap_inferred_s.min | 0.76 |
| per_direction.A.spacing_stats.time_gap_inferred_s.frac_below_threshold | 0.04 |
| per_direction.B.label | Direction B (entry/exit mapping unconfirmed) |
| per_direction.B.vehicles | 94 |
| per_direction.B.n_pairs_simultaneous | 64 |
| per_direction.B.n_pairs_sequential | 89 |
| per_direction.B.n_sequential_moving | 89 |
| per_direction.B.n_sequential_queued_or_gate | 0 |
| per_direction.B.frac_samples_moving | 0.96 |
| per_direction.B.n_events | 14 |
| per_direction.B.n_candidates | 2 |
| per_direction.B.spacing_stats.gap_m.n | 713 |
| per_direction.B.spacing_stats.gap_m.p10 | 3.31 |
| per_direction.B.spacing_stats.gap_m.median | 8.07 |
| per_direction.B.spacing_stats.gap_m.p90 | 15.34 |
| per_direction.B.spacing_stats.gap_m.min | 1.33 |
| per_direction.B.spacing_stats.f2f_m.n | 713 |
| per_direction.B.spacing_stats.f2f_m.p10 | 4.95 |
| per_direction.B.spacing_stats.f2f_m.median | 10.12 |
| per_direction.B.spacing_stats.f2f_m.p90 | 17.50 |
| per_direction.B.spacing_stats.f2f_m.min | 3.24 |
| per_direction.B.spacing_stats.time_gap_s.n | 713 |
| per_direction.B.spacing_stats.time_gap_s.p10 | 0.53 |
| per_direction.B.spacing_stats.time_gap_s.median | 1.19 |
| per_direction.B.spacing_stats.time_gap_s.p90 | 2.36 |
| per_direction.B.spacing_stats.time_gap_s.min | 0.23 |
| per_direction.B.spacing_stats.rel_speed_mps.n | 713 |
| per_direction.B.spacing_stats.rel_speed_mps.p10 | -1.38 |
| per_direction.B.spacing_stats.rel_speed_mps.median | 0.46 |
| per_direction.B.spacing_stats.rel_speed_mps.p90 | 2.00 |
| per_direction.B.spacing_stats.rel_speed_mps.min | -3.93 |
| per_direction.B.spacing_stats.samples_basis | simultaneous pair samples (0.1 s grid), moving, in_line or staggered (side-by-side/overlap excluded), follower speed >= min_follower_speed |
| per_direction.B.spacing_stats.time_headway_s.n | 89 |
| per_direction.B.spacing_stats.time_headway_s.p10 | 1.08 |
| per_direction.B.spacing_stats.time_headway_s.median | 3.26 |
| per_direction.B.spacing_stats.time_headway_s.p90 | 9.39 |
| per_direction.B.spacing_stats.time_headway_s.min | 0.59 |
| per_direction.B.spacing_stats.time_headway_s.frac_below_1s | 0.09 |
| per_direction.B.spacing_stats.time_headway_s.frac_below_2s | 0.28 |
| per_direction.B.spacing_stats.time_gap_inferred_s.n | 89 |
| per_direction.B.spacing_stats.time_gap_inferred_s.median | 2.98 |
| per_direction.B.spacing_stats.time_gap_inferred_s.min | 0.37 |
| per_direction.B.spacing_stats.time_gap_inferred_s.frac_below_threshold | 0.15 |
| context_motor_behind_bicycle.n_pairs | 1 |
| context_motor_behind_bicycle.note | context only, not in statistics |
| tracked_vehicles | 122 |
| vehicles_per_direction.Direction B (entry/exit mapping unconfirmed) | 94 |
| vehicles_per_direction.Direction A (entry/exit mapping unconfirmed) | 28 |
| direction_labels.A | Direction A (entry/exit mapping unconfirmed) |
| direction_labels.B | Direction B (entry/exit mapping unconfirmed) |
| n_pairs | 134 |
| n_pairs_simultaneous | 70 |
| n_pairs_sequential | 112 |
| n_crossings | 118 |
| excluded_not_following.n_pairs | 101 |
| excluded_not_following.by_direction_and_source.A.crossing_lateral_offset | 10 |
| excluded_not_following.by_direction_and_source.A.crossing_negative_gap | 0 |
| excluded_not_following.by_direction_and_source.A.simultaneous_lateral_offset | 9 |
| excluded_not_following.by_direction_and_source.A.simultaneous_negative_gap_overlap | 0 |
| excluded_not_following.by_direction_and_source.A.simultaneous_negative_gap_side_by_side | 0 |
| excluded_not_following.by_direction_and_source.B.crossing_lateral_offset | 32 |
| excluded_not_following.by_direction_and_source.B.crossing_negative_gap | 1 |
| excluded_not_following.by_direction_and_source.B.simultaneous_lateral_offset | 43 |
| excluded_not_following.by_direction_and_source.B.simultaneous_negative_gap_overlap | 3 |
| excluded_not_following.by_direction_and_source.B.simultaneous_negative_gap_side_by_side | 3 |
| excluded_not_following.rule | following only if leader ahead, bumper gap > 0 and lateral offset <= 0.8 m; others listed in excluded_side_by_side.csv |
| n_events | 14 |
| n_candidates | 2 |
| n_lane_changes | 0 |
| length_sources.measured | 113 |
| length_sources.raised_to_class_min | 9 |
| spacing_stats.gap_m.n | 844 |
| spacing_stats.gap_m.p10 | 3.51 |
| spacing_stats.gap_m.median | 8.29 |
| spacing_stats.gap_m.p90 | 15.26 |
| spacing_stats.gap_m.min | 1.33 |
| spacing_stats.f2f_m.n | 844 |
| spacing_stats.f2f_m.p10 | 5.29 |
| spacing_stats.f2f_m.median | 10.29 |
| spacing_stats.f2f_m.p90 | 17.38 |
| spacing_stats.f2f_m.min | 3.24 |
| spacing_stats.time_gap_s.n | 844 |
| spacing_stats.time_gap_s.p10 | 0.55 |
| spacing_stats.time_gap_s.median | 1.28 |
| spacing_stats.time_gap_s.p90 | 2.65 |
| spacing_stats.time_gap_s.min | 0.23 |
| spacing_stats.rel_speed_mps.n | 844 |
| spacing_stats.rel_speed_mps.p10 | -1.51 |
| spacing_stats.rel_speed_mps.median | 0.42 |
| spacing_stats.rel_speed_mps.p90 | 1.93 |
| spacing_stats.rel_speed_mps.min | -5.16 |
| spacing_stats.samples_basis | simultaneous pair samples (0.1 s grid), moving, in_line or staggered (side-by-side/overlap excluded), follower speed >= min_follower_speed |
| spacing_stats.time_headway_s.n | 112 |
| spacing_stats.time_headway_s.p10 | 1.14 |
| spacing_stats.time_headway_s.median | 3.82 |
| spacing_stats.time_headway_s.p90 | 14.55 |
| spacing_stats.time_headway_s.min | 0.59 |
| spacing_stats.time_headway_s.frac_below_1s | 0.07 |
| spacing_stats.time_headway_s.frac_below_2s | 0.23 |
| spacing_stats.time_gap_inferred_s.n | 112 |
| spacing_stats.time_gap_inferred_s.median | 3.52 |
| spacing_stats.time_gap_inferred_s.min | 0.37 |
| spacing_stats.time_gap_inferred_s.frac_below_threshold | 0.12 |
| observation_zone.zone_length_m | 24.00 |
| observation_zone.zone_basis | road_model.observation_zone |
| observation_zone.median_track_span_m | 24.09 |
| observation_zone.median_visible_s | 3.57 |
| observation_zone.median_speed_mps | 6.53 |
| observation_zone.zone_needed_for_one_event_m | 22.06 |
| observation_zone.n_pairs_simultaneous | 70 |
| observation_zone.n_pairs_sim_ge_min | 39 |
| observation_zone.max_sim_duration_s | 4.80 |
| observation_zone.too_short | no |
| observation_zone.reason | median track span 24.1 m vs ~22 m needed to see a follower at a 1.0 s time gap for 1.0 s at the median speed 6.5 m/s; 39 pairs simultaneously tracked >= 1.0 s |
| sensitivity.leader_length | {'length_delta_m': 0.0, 'n_events': 14, 'median_time_gap_shift_s': 0.0}, {'length_delta_m': -0.5, 'n_events': 13, 'median_time_gap_shift_s': 0.07697148438054202}, {'length_delta_m': 0.5, 'n_events': 16, 'median_time_gap_shift_s': -0.07697148438054202}, {'length_delta_m': 1.0, 'n_events': 18, 'median_time_gap_shift_s': -0.15394296876108404}, {'length_delta_m': 1.5, 'n_events': 19, 'median_time_gap_shift_s': -0.23091445314162606} |
| sensitivity.leader_length_note | LiDAR lengths are lower bounds: true gap <= reported gap; +1 m of leader length reduces the time gap by ~0.15 s at the median follower speed |
| sensitivity.reference_point.median_abs_gap_vs_observed_rear_edge_m | 0.03 |
| sensitivity.reference_point.median_abs_gap_vs_centre_based_m | 0.22 |
| sensitivity.reference_point.n_events_observed_rear_edge | 14 |
| sensitivity.reference_point.n_events_centre_based | 15 |
| sensitivity.occlusion.frac_samples_occluded | 0.05 |
| sensitivity.occlusion.median_abs_gap_diff_occluded_m | 0.80 |
| sensitivity.occlusion.median_abs_gap_diff_clear_m | 0.03 |
| sensitivity.occlusion.median_follower_ext_occluded_m | not available |
| sensitivity.tracking.gap_jitter_std_m | 0.05 |
| sensitivity.tracking.frac_samples_with_coasting | 0.06 |
| sensitivity.timestamps.basis | per-object t vs frame mid-readout time |
| sensitivity.timestamps.n_matched | 925 |
| sensitivity.timestamps.median_abs_gap_diff_m | 0.07 |
| sensitivity.timestamps.p95_abs_gap_diff_m | 0.16 |
| sensitivity.timestamps.n_events_frame_time | 14 |
| sensitivity.variable_speed.n_pairs_compared | 11 |
| sensitivity.variable_speed.median_abs_inferred_vs_direct_gap_m | 0.20 |
| sensitivity.variable_speed.follower_speed_cv_median | 0.19 |
| sensitivity.thresholds | [20 items] |

Thresholds (`configs/tailgating.yaml`):

```yaml
# Phase 14 — headway & tailgating analysis (agent A6).
# MEASUREMENT parameters (how gaps/headways are computed) are kept separate from the
# EVENT thresholds (what is flagged). Changing `events:` never changes measurements.

inputs:
  track_states: outputs/tracking/track_states.csv
  tracks_summary: outputs/tracking/tracks_summary.csv
  road_model: outputs/traffic_analytics/road_model.json
  track_direction: outputs/traffic_analytics/track_direction.csv
  vehicle_classes: outputs/traffic_analytics/vehicle_classes.csv
  crossing_events: outputs/traffic_analytics/crossing_events.csv
  queue_timeseries: outputs/traffic_analytics/queue_timeseries.csv   # optional (A5)
  queue_events: outputs/traffic_analytics/queue_events.csv           # optional (A5)
  detections: outputs/detections/detections.csv        # optional (truncated flag per det_id)
  frame_meta: data/extracted/frames/frame_meta.csv     # sensor clock -> wall clock

# Site scope (Gate 5, IIT Roorkee). Values in configs/site_gate5.yaml (`tailgating_scope`, `queue`,
# `zones.gate`, `road_user_groups`) take precedence; these are fallbacks only.
scope:
  site_config: site_gate5
  road_user_group: motor_vehicle         # pairs/headway/tailgating: motor vehicles only
  context_leader_categories: [Bicycle]   # reported separately as context ("motor vehicle close behind a bicycle")
  exclude_in_gate_zone: true
  exclude_when_queued: true
  slow_speed_mps: 2.0                    # queued/crawling below this (leader or follower)
  min_follower_speed_mps: 3.0

measurement:
  require_confirmed: true          # only tracks with tracks_summary.confirmed
  directions: [A, B]               # stationary/uncertain tracks are ignored
  min_track_observations: 5        # detected (non-coasting) states needed per track
  grid_dt_s: 0.1                   # common time grid for pairing (per-object timestamps are interpolated onto it)
  max_interp_gap_s: 0.35           # never interpolate across larger gaps between a track's states
  include_coasted: true            # coasted states are used for interpolation but lower confidence
  # front reference point (along travel direction):
  #   observed_edge : box centre + sigma * (along-road box extent of that frame)/2  (default)
  #   centre_plus_length : box centre + sigma * L_robust/2
  front_reference: observed_edge
  # robust per-track length = this percentile of the along-road box extent over
  # non-truncated detected states (LiDAR sees only the near side -> extents are lower bounds)
  length_percentile: 80
  length_min_obs: 3
  # classification-aware sanity bounds [min, max] m on the length used for gaps.
  # Category names from vehicle_classes.csv are matched case-insensitively by keyword.
  length_bounds:
    two_wheeler: [1.5, 2.5]
    bicycle: [1.4, 2.0]
    pedestrian: [0.3, 1.0]
    suv_muv: [4.0, 5.5]
    suv: [4.0, 5.5]
    other_motor: [1.5, 18.0]
    motorcycle: [1.5, 2.5]
    bike: [1.5, 2.5]
    auto: [2.5, 3.5]
    three_wheeler: [2.5, 3.5]
    car: [3.4, 5.5]
    small: [1.5, 5.0]
    medium: [4.0, 8.0]
    van: [4.0, 7.0]
    lcv: [4.0, 8.0]
    truck: [6.0, 18.0]
    bus: [8.0, 15.0]
    heavy: [6.0, 18.0]
    large: [6.0, 18.0]
    default: [2.0, 18.0]
  # SAME-LANE RULE (two-wheelers ride side by side / staggered inside one wide lane):
  # a vehicle ahead is a leader only if it is in the same lane id AND its lateral offset differs
  # by at most same_lane_lateral_tol_m. Followers skip vehicles ahead that are laterally further away
  # (they ride in a parallel "sub-lane") and pair with the nearest vehicle ahead within tolerance.
  same_lane_lateral_tol_m: 0.8
  # within tolerance but laterally offset more than this -> configuration "staggered"
  stagger_lateral_min_m: 0.5
  lane_margin_m: 1.0               # a state outside every lane but within this margin goes to the nearest lane of its direction
  lane_change_min_s: 0.5           # new lane must persist this long to count as a lane change
  ttc_min_closing_mps: 0.5         # TTC only when closing speed exceeds this ...
  ttc_max_s: 30.0                  # ... and is reported only below this
  min_speed_for_timegap_mps: 1.0   # time gap undefined below this follower speed
  occlusion_overlap_frac: 0.3      # follower considered (partially) occluded by the leader above this angular overlap
  sequential_max_headway_s: 60.0   # consecutive crossings further apart are not a pair
  headway_hist_edges: [0, 0.5, 1.0, 1.5, 2.0, 3.0, 4.0, 6.0, 8.0, 10.0, 15.0, 20.0, 30.0, 60.0]

events:
  time_gap_threshold_s: 1.0        # flag when bumper-to-bumper time gap below this ...
  min_duration_s: 1.0              # ... sustained this long (never a single frame)
  min_samples: 8                   # grid samples inside the run (grid_dt 0.1 s)
  min_observed_frac: 0.6           # fraction of run samples where BOTH vehicles were actually detected (not coasting)
  merge_gap_s: 0.3                 # runs separated by at most this are merged
  min_follower_speed_mps: 3.0      # overridden by site tailgating_scope.min_follower_speed_mps
  exclude_traffic_states: [queued, gate_zone]   # never flagged (still measured & reported)
  # staggered (laterally offset within tolerance) pairs: "tag" = flag but mark + confidence x0.7;
  # "exclude" = never flag. Side-by-side (longitudinal overlap, gap < 0) is never flagged.
  staggered_policy: tag
  require_both_confirmed: true
  severity:                        # time-gap upper bounds (s), checked in order
    critical: 0.5
    high: 0.7
    moderate: 1.0
  # crossing-only (vehicles never simultaneously visible): time gap at the reference line
  # is a single inferred value (constant-speed assumption) -> reported only as CANDIDATES,
  # never counted as verified events.
  crossing_candidates: true
  crossing_candidate_max_confidence: 0.4
  min_confidence: 0.0

sensitivity:
  length_deltas_m: [-0.5, 0.5, 1.0, 1.5]
  thresholds_s: [0.5, 0.75, 1.0, 1.5, 2.0]
  min_durations_s: [0.5, 1.0, 1.5, 2.0]

plots:
  top_pairs: 6
```

Events (`events.csv`, first 25 of 16):

| pair_id | lead_id | follow_id | direction | lane | t_start | t_end | duration_s | n_samples | min_gap_m | mean_gap_m | min_time_gap_s | median_time_gap_s | mean_inst_headway_s | mean_rel_speed_mps | mean_follow_speed_mps | min_ttc_s | observed_frac | occlusion_frac | continuity | lead_length_source | confidence | severity | evidence | configuration | mean_lateral_offset_m | reason | headway_s | headway_source | start_time_ist | direction_label | time_gap_inferred_s | gap_inferred_m | lead_v_cross | follow_v_cross |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2-4#1 | 2 | 4 | B | B1 | 946,424.30 | 946,426.00 | 1.80 | 18.00 | 2.70 | 2.89 | 0.44 | 0.53 | 0.83 | -0.19 | 5.59 | 5.20 | 1.00 | 0.00 | 1.00 | measured | 0.64 | high | sustained_tracking | staggered | 0.69 | bumper time gap 0.53 s (min 0.44) < 1.00 s sustained 1.8 s at 20 km/h, moving (not queued/gate), both tracks confirmed, STAGGERED (lateral offset within lane tolerance) | 0.81 | counting_line_crossings | 2026-10-13T17:35:00.207+05:30 | Direction B (entry/exit mapping unconfirmed) | not available | not available | not available | not available |
| 21-22#1 | 21 | 22 | B | B1 | 946,462.90 | 946,464.00 | 1.20 | 12.00 | 3.71 | 4.65 | 0.52 | 0.62 | 0.86 | 1.87 | 7.29 | 2.13 | 1.00 | 0.00 | 1.00 | measured | 0.64 | high | sustained_tracking | staggered | 0.58 | bumper time gap 0.62 s (min 0.52) < 1.00 s sustained 1.2 s at 26 km/h, moving (not queued/gate), both tracks confirmed, STAGGERED (lateral offset within lane tolerance) | 0.86 | mean_f2f_over_follower_speed | 2026-10-13T17:35:38.807+05:30 | Direction B (entry/exit mapping unconfirmed) | not available | not available | not available | not available |
| 46-47#1 | 46 | 47 | B | B1 | 946,497.30 | 946,498.70 | 1.50 | 15.00 | 2.56 | 3.20 | 0.40 | 0.47 | 0.81 | 0.68 | 6.31 | 2.66 | 1.00 | 0.47 | 1.00 | measured | 0.36 | critical | sustained_tracking | staggered | 0.69 | bumper time gap 0.47 s (min 0.40) < 1.00 s sustained 1.5 s at 23 km/h, moving (not queued/gate), both tracks confirmed, STAGGERED (lateral offset within lane tolerance) | 0.81 | mean_f2f_over_follower_speed | 2026-10-13T17:36:13.208+05:30 | Direction B (entry/exit mapping unconfirmed) | not available | not available | not available | not available |
| 71-72#1 | 71 | 72 | B | B1 | 946,551.30 | 946,553.00 | 1.80 | 18.00 | 5.48 | 6.28 | 0.78 | 0.87 | 1.12 | 0.56 | 7.20 | 10.56 | 1.00 | 0.00 | 1.00 | measured | 0.75 | moderate | sustained_tracking | in_line | 0.41 | bumper time gap 0.87 s (min 0.78) < 1.00 s sustained 1.8 s at 26 km/h, moving (not queued/gate), both tracks confirmed | 1.14 | counting_line_crossings | 2026-10-13T17:37:07.209+05:30 | Direction B (entry/exit mapping unconfirmed) | not available | not available | not available | not available |
| 75-76#1 | 75 | 76 | B | B1 | 946,562.10 | 946,563.90 | 1.90 | 19.00 | 3.90 | 6.21 | 0.51 | 0.73 | 0.91 | 2.61 | 8.43 | 1.82 | 1.00 | 0.00 | 1.00 | measured | 0.92 | moderate | sustained_tracking | in_line | 0.40 | bumper time gap 0.73 s (min 0.51) < 1.00 s sustained 1.9 s at 30 km/h, moving (not queued/gate), both tracks confirmed | 1.01 | counting_line_crossings | 2026-10-13T17:37:18.009+05:30 | Direction B (entry/exit mapping unconfirmed) | not available | not available | not available | not available |
| 89-91#1 | 89 | 91 | B | B1 | 946,573.20 | 946,574.20 | 1.10 | 11.00 | 2.77 | 3.15 | 0.47 | 0.55 | 0.86 | 0.29 | 5.52 | not available | 1.00 | 1.00 | 1.00 | measured | 0.17 | high | sustained_tracking | staggered | 0.72 | bumper time gap 0.55 s (min 0.47) < 1.00 s sustained 1.1 s at 20 km/h, moving (not queued/gate), both tracks confirmed, STAGGERED (lateral offset within lane tolerance) | 0.86 | mean_f2f_over_follower_speed | 2026-10-13T17:37:29.109+05:30 | Direction B (entry/exit mapping unconfirmed) | not available | not available | not available | not available |
| 89-92#1 | 89 | 92 | B | B1 | 946,574.10 | 946,576.70 | 2.70 | 27.00 | 2.80 | 4.04 | 0.52 | 0.63 | 0.95 | 0.87 | 5.88 | 3.23 | 1.00 | 0.00 | 1.00 | measured | 0.94 | high | sustained_tracking | in_line | 0.16 | bumper time gap 0.63 s (min 0.52) < 1.00 s sustained 2.7 s at 21 km/h, moving (not queued/gate), both tracks confirmed | 0.95 | counting_line_crossings | 2026-10-13T17:37:30.009+05:30 | Direction B (entry/exit mapping unconfirmed) | not available | not available | not available | not available |
| 129-130#1 | 129 | 130 | B | B1 | 946,618.60 | 946,620.40 | 1.90 | 19.00 | 2.78 | 3.29 | 0.35 | 0.40 | 0.64 | 0.71 | 8.14 | 2.93 | 1.00 | 0.00 | 1.00 | measured | 0.95 | critical | sustained_tracking | in_line | 0.35 | bumper time gap 0.40 s (min 0.35) < 1.00 s sustained 1.9 s at 29 km/h, moving (not queued/gate), both tracks confirmed | 0.64 | mean_f2f_over_follower_speed | 2026-10-13T17:38:14.510+05:30 | Direction B (entry/exit mapping unconfirmed) | not available | not available | not available | not available |
| 134-135#1 | 134 | 135 | B | B1 | 946,629.40 | 946,631.20 | 1.90 | 16.00 | 6.69 | 7.04 | 0.92 | 0.96 | 1.18 | 0.12 | 7.34 | not available | 1.00 | 0.00 | 0.84 | measured | 0.76 | moderate | sustained_tracking | in_line | 0.41 | bumper time gap 0.96 s (min 0.92) < 1.00 s sustained 1.9 s at 26 km/h, moving (not queued/gate), both tracks confirmed | 1.19 | counting_line_crossings | 2026-10-13T17:38:25.310+05:30 | Direction B (entry/exit mapping unconfirmed) | not available | not available | not available | not available |
| 135-136#1 | 135 | 136 | B | B1 | 946,631.10 | 946,632.30 | 1.30 | 13.00 | 4.38 | 5.85 | 0.48 | 0.71 | 0.88 | 1.35 | 8.45 | 2.36 | 1.00 | 0.00 | 1.00 | raised_to_class_min | 0.43 | moderate | sustained_tracking | in_line | 0.39 | bumper time gap 0.71 s (min 0.48) < 1.00 s sustained 1.3 s at 30 km/h, moving (not queued/gate), both tracks confirmed | 0.84 | counting_line_crossings | 2026-10-13T17:38:27.010+05:30 | Direction B (entry/exit mapping unconfirmed) | not available | not available | not available | not available |
| 136-138#1 | 136 | 138 | B | B1 | 946,631.90 | 946,633.10 | 1.30 | 13.00 | 1.33 | 2.24 | 0.23 | 0.33 | 0.66 | -2.60 | 6.29 | not available | 1.00 | 0.23 | 1.00 | measured | 0.68 | critical | sustained_tracking | in_line | 0.40 | bumper time gap 0.33 s (min 0.23) < 1.00 s sustained 1.3 s at 23 km/h, moving (not queued/gate), both tracks confirmed | 0.59 | counting_line_crossings | 2026-10-13T17:38:27.810+05:30 | Direction B (entry/exit mapping unconfirmed) | not available | not available | not available | not available |
| 184-186#1 | 184 | 186 | B | B1 | 946,711.10 | 946,713.30 | 2.30 | 23.00 | 4.27 | 5.45 | 0.62 | 0.68 | 0.93 | 0.92 | 7.59 | 4.91 | 1.00 | 0.00 | 1.00 | measured | 0.91 | high | sustained_tracking | in_line | 0.21 | bumper time gap 0.68 s (min 0.62) < 1.00 s sustained 2.3 s at 27 km/h, moving (not queued/gate), both tracks confirmed | 0.96 | counting_line_crossings | 2026-10-13T17:39:47.011+05:30 | Direction B (entry/exit mapping unconfirmed) | not available | not available | not available | not available |
| 186-188#1 | 186 | 188 | B | B1 | 946,712.60 | 946,714.20 | 1.70 | 17.00 | 5.22 | 5.39 | 0.78 | 0.83 | 1.12 | -0.49 | 6.40 | not available | 1.00 | 0.00 | 1.00 | measured | 0.85 | moderate | sustained_tracking | in_line | 0.51 | bumper time gap 0.83 s (min 0.78) < 1.00 s sustained 1.7 s at 23 km/h, moving (not queued/gate), both tracks confirmed | 1.17 | counting_line_crossings | 2026-10-13T17:39:48.511+05:30 | Direction B (entry/exit mapping unconfirmed) | not available | not available | not available | not available |
| 188-189#1 | 188 | 189 | B | B1 | 946,713.30 | 946,715.80 | 2.60 | 25.00 | 3.56 | 4.96 | 0.55 | 0.65 | 0.94 | 1.13 | 7.06 | 3.86 | 0.84 | 0.00 | 0.96 | measured | 0.56 | high | sustained_tracking | in_line | 0.38 | bumper time gap 0.65 s (min 0.55) < 1.00 s sustained 2.6 s at 25 km/h, moving (not queued/gate), both tracks confirmed | 0.98 | counting_line_crossings | 2026-10-13T17:39:49.211+05:30 | Direction B (entry/exit mapping unconfirmed) | not available | not available | not available | not available |
| not available | 22 | 23 | B | B1 | 946,465.41 | not available | not available | not available | not available | not available | not available | not available | not available | not available | not available | not available | not available | not available | not available | measured | 0.39 | high | crossing_only_candidate | not available | not available | CANDIDATE: inferred time gap 0.67 s < 1.00 s at the reference line (headway 0.93 s; constant-speed assumption; vehicles not simultaneously tracked long enough to verify a sustained gap) | 0.93 | not available | 2026-10-13T17:35:41.316+05:30 | Direction B (entry/exit mapping unconfirmed) | 0.67 | 4.23 | 6.32 | 6.10 |
| not available | 43 | 45 | B | B1 | 946,497.42 | not available | not available | not available | not available | not available | not available | not available | not available | not available | not available | not available | not available | not available | not available | raised_to_class_min | 0.27 | high | crossing_only_candidate | not available | not available | CANDIDATE: inferred time gap 0.60 s < 1.00 s at the reference line (headway 1.10 s; constant-speed assumption; vehicles not simultaneously tracked long enough to verify a sustained gap) | 1.10 | not available | 2026-10-13T17:36:13.326+05:30 | Direction B (entry/exit mapping unconfirmed) | 0.60 | 4.02 | 6.74 | 7.11 |

![Frame with leader–follower gaps](../../outputs/visualizations/views/09_tailgating_bev.png)

*Frame with leader–follower gaps* (`outputs/visualizations/views/09_tailgating_bev.png`)

![Headway and spacing distributions (preliminary)](../../outputs/visualizations/views/09_tailgating_hist.png)

*Headway and spacing distributions (preliminary)* (`outputs/visualizations/views/09_tailgating_hist.png`)

From `outputs/reports/14_tailgating_report.md`:


* Zone length ≈ 24.0 m (road_model.observation_zone); median track span 24.1 m, median visible time 3.6 s, median speed 6.5 m/s.
* To observe one follower at the 1.0 s threshold for 1.0 s needs ≈ 22 m of continuous tracking; simultaneously tracked pairs: 70 (≥ 1.0 s: 39, longest 4.8 s).
* **Verdict**: all measurements are preliminary; the crossing-based headway distribution is the most robust output.


## 11. Validation

14/14 automated checks passed (`outputs/reports/16_validation_report.md`).


| check | result | detail |
|---|---|---|
| decoded: >= 99% of frames usable | PASS | 2999/3001 |
| decoded: sensor timestamps strictly increasing at ~10 Hz | PASS | median dt 0.1000 s, min 0.1000 |
| decoded: usable frames have >= 15k valid points (p1) | PASS | p1 = 23249 |
| ground removal keeps vehicle points: <= 10% of moving points inside detection boxes labelled ground | PASS | 0.4% |
| boxes enclose their points: median fraction of footprint non-ground points inside the box >= 0.8 | PASS | 1.00 |
| detections consistent with tracks: median det-to-filtered residual <= 1.5 m | PASS | 0.09 m |
| road axis agrees with trajectories: median angle <= 12.0 deg | PASS | 1.5 deg over 165 tracks |
| direction labels agree with displacement along the axis (>= 0.95) | PASS | 1.000 of 165 |
| no track counted more than once at the counting line | PASS | 0 tracks with >1 crossing |
| crossing speeds plausible (< 45.0 m/s for >= 99%) | PASS | p95 8.5 m/s |
| size plausibility: <= 5% implausible boxes | PASS | 0.0% |
| headway: in-line pairs never overlap (gap < -0.5 m for <= 1% of in-line samples) | PASS | 0.00% of 603 in-line samples |
| headway reference points: gap = front-to-front distance - leader length (rear of leader to front of follower) within 5 cm for 99% of samples | PASS | p99 /diff/ 0.000 m |
| headway reference points: time gap = gap / follower speed (median relative diff <= 5%) | PASS | median rel diff -0.000, p90 /rel/ 0.000 |

#### Ground removal vs vehicle points

| item | value |
|---|---|
| frame_label | level frame (ground_calibration.json) |
| n_detections_sampled | 248 |
| n_frames_sampled | 80 |
| moving_points_in_boxes_labelled_ground.median | 0.000 |
| moving_points_in_boxes_labelled_ground.p90 | 0.088 |
| moving_points_in_boxes_labelled_ground.mean_weighted | 0.004 |
| footprint_points_near_ground_frac.median | 0.356 |
| footprint_points_near_ground_frac.p90 | 0.625 |
| detections_mostly_ground_frac | 0.190 |
| note | A2 ground segmentation (lidartg.ground.segment_ground with 08 params) applied to sampled frames; moving points = background-subtracted pixels (range < median background - drop) |

#### Box fit residuals

| item | value |
|---|---|
| n | 248 |
| length_residual_m.median | 0.101 |
| length_residual_m.p10 | 0.005 |
| length_residual_m.p90 | 0.280 |
| width_residual_m.median | 0.027 |
| width_residual_m.p10 | -0.035 |
| width_residual_m.p90 | 0.120 |
| height_residual_m.median | 0.003 |
| height_residual_m.p10 | -9.89e-07 |
| height_residual_m.p90 | 0.013 |
| non_ground_points_inside_box_frac.median | 1.000 |
| non_ground_points_inside_box_frac.p10 | 0.979 |
| definition | residual = box extent - (p98 - p2) extent of non-ground points in the box footprint (+0.3 m margin) along the box axes; positive = box larger than points |

#### Detection consistency

| item | value |
|---|---|
| detections_total | 8,894 |
| frames_with_detections | 2,842 |
| per_frame.mean | 2.966 |
| per_frame.median | 3.000 |
| per_frame.max | 9 |
| frame_to_frame_abs_change.median | 0.000 |
| frame_to_frame_abs_change.p95 | 1.000 |
| class_counts.two_wheeler | 4,239 |
| class_counts.pedestrian | 4,022 |
| class_counts.unknown | 383 |
| class_counts.car | 194 |
| class_counts.large_vehicle | 56 |
| truncated_frac | 0.336 |
| detection_vs_track_filtered_residual_m.median | 0.085 |
| detection_vs_track_filtered_residual_m.p90 | 0.408 |
| detection_vs_track_filtered_residual_m.n | 8,894 |
| per_track_length_cv.median | 0.265 |
| per_track_length_cv.p90 | 0.396 |
| per_track_length_cv.tracks | 181 |

#### ID stability

| item | value |
|---|---|
| tracks_total | 193 |
| tracks_confirmed | 180 |
| confirmed_duration_s.median | 3.783 |
| confirmed_duration_s.p10 | 2.474 |
| confirmed_duration_s.p90 | 8.721 |
| confirmed_shorter_than_1s_frac | 0.022 |
| confirmed_disp_m.median | 22.802 |
| confirmed_disp_m.p90 | 33.124 |
| fragmentation_candidates | 33 |
| fragmentation_candidate_rate | 0.183 |
| definition | candidate = confirmed track ending and another confirmed track starting within 1.5 s and within 4.0 m + speed*gap of its last position (possible ID switch/fragmentation; A5's linking step may merge these before counting) |
| linking_columns_in_track_direction |  |

#### Road axis vs trajectories

| item | value |
|---|---|
| axis | 0.352, -0.936 |
| axis_angle_deg_level_xy | -69.395 |
| n_tracks_disp_gt_8m | 165 |
| track_vs_axis_angle_deg.median | 1.458 |
| track_vs_axis_angle_deg.p90 | 4.303 |
| track_vs_axis_angle_deg.within_20deg_frac | 0.982 |
| counting_line_s | -6.500 |
| direction_labels.A | A: left -> right as seen from the sensor (toward -y), while moving away from the sensor; heading -69 deg in level XY |
| direction_labels.B | B: right -> left as seen from the sensor (toward +y), while approaching the sensor; heading +111 deg in level XY |
| entry_exit_status | unconfirmed |

#### Direction sanity

| item | value |
|---|---|
| direction_counts_tracks.B | 129 |
| direction_counts_tracks.A | 36 |
| direction_counts_tracks.uncertain | 26 |
| direction_counts_tracks.stationary | 2 |
| displacement_sign_consistency | 1.000 |
| n_moving_classified | 165 |
| lane_side_consistency | 1.000 |
| lane_side_note | fraction of A/B tracks whose mid-trajectory lateral offset lies in a lane of the same direction |

#### Duplicate counting

| item | value |
|---|---|
| crossings_total | 156 |
| by_direction.B | 124 |
| by_direction.A | 32 |
| by_direction_group.A.motor_vehicle | 25 |
| by_direction_group.A.non_motorized | 4 |
| by_direction_group.A.unknown | 3 |
| by_direction_group.B.motor_vehicle | 90 |
| by_direction_group.B.non_motorized | 13 |
| by_direction_group.B.unknown | 21 |
| by_direction_category.A.Bicycle | 1 |
| by_direction_category.A.Car | 1 |
| by_direction_category.A.Other-motor | 0 |
| by_direction_category.A.Pedestrian | 3 |
| by_direction_category.A.Two-wheeler | 24 |
| by_direction_category.A.Uncertain | 3 |
| by_direction_category.B.Bicycle | 6 |
| by_direction_category.B.Car | 7 |
| by_direction_category.B.Other-motor | 3 |
| by_direction_category.B.Pedestrian | 7 |
| by_direction_category.B.Two-wheeler | 80 |
| by_direction_category.B.Uncertain | 21 |
| tracks_counted_more_than_once | 0 |
| near_simultaneous_same_lane_pairs_lt_0_5s | 18 |
| near_simultaneous_note | pairs of crossings in the same direction+lane < 0.5 s apart: physically implausible for distinct vehicles -> likely duplicates (reported, not removed) |
| crossing_speed_mps.median | 6.020 |
| crossing_speed_mps.p5 | 1.187 |
| crossing_speed_mps.p95 | 8.536 |
| crossing_speed_mps.over_limit_frac | 0.000 |

#### Size plausibility

| item | value |
|---|---|
| category_counts_tracks.Two-wheeler | 112 |
| category_counts_tracks.Uncertain | 32 |
| category_counts_tracks.Pedestrian | 12 |
| category_counts_tracks.Car | 9 |
| category_counts_tracks.Bicycle | 9 |
| category_counts_tracks.Other-motor | 5 |
| category_counts_tracks.Truck | 1 |
| per_category.Bicycle.l_median | 1.640 |
| per_category.Bicycle.w_median | 0.574 |
| per_category.Bicycle.h_median | 1.627 |
| per_category.Bicycle.l_p10_p90 | 1.278, 2.036 |
| per_category.Bicycle.h_p10_p90 | 1.464, 1.679 |
| per_category.Car.l_median | 3.391 |
| per_category.Car.w_median | 1.745 |
| per_category.Car.h_median | 1.574 |
| per_category.Car.l_p10_p90 | 1.916, 3.930 |
| per_category.Car.h_p10_p90 | 1.475, 1.655 |
| per_category.Other-motor.l_median | 2.820 |
| per_category.Other-motor.w_median | 0.951 |
| per_category.Other-motor.h_median | 1.640 |
| per_category.Other-motor.l_p10_p90 | 2.290, 3.300 |
| per_category.Other-motor.h_p10_p90 | 1.571, 2.580 |
| per_category.Pedestrian.l_median | 0.668 |
| per_category.Pedestrian.w_median | 0.402 |
| per_category.Pedestrian.h_median | 1.636 |
| per_category.Pedestrian.l_p10_p90 | 0.583, 0.715 |
| per_category.Pedestrian.h_p10_p90 | 1.418, 1.726 |
| per_category.Truck.l_median | 6.771 |
| per_category.Truck.w_median | 2.414 |
| per_category.Truck.h_median | 2.685 |
| per_category.Truck.l_p10_p90 | 6.771, 6.771 |
| per_category.Truck.h_p10_p90 | 2.685, 2.685 |
| per_category.Two-wheeler.l_median | 1.801 |
| per_category.Two-wheeler.w_median | 0.627 |
| per_category.Two-wheeler.h_median | 1.521 |
| per_category.Two-wheeler.l_p10_p90 | 1.593, 1.913 |
| per_category.Two-wheeler.h_p10_p90 | 1.450, 1.574 |
| per_category.Uncertain.l_median | 1.670 |
| per_category.Uncertain.w_median | 0.591 |
| per_category.Uncertain.h_median | 1.592 |
| per_category.Uncertain.l_p10_p90 | 1.436, 1.840 |
| per_category.Uncertain.h_p10_p90 | 1.439, 1.651 |
| implausible_size_frac | 0.000 |
| implausible_definition | l > 22.0 m or w > 3.5 m or h > 4.8 m or l/h < 0.3 m |
| confidence_levels.medium | 76 |
| confidence_levels.high | 49 |
| confidence_levels.none | 32 |
| confidence_levels.low | 23 |

#### Headway reference points

| item | value |
|---|---|
| preliminary | yes |
| n_rows | 928 |
| negative_gap_frac_all | 0.033 |
| configuration_counts.in_line | 603 |
| configuration_counts.staggered | 294 |
| configuration_counts.overlap | 17 |
| configuration_counts.side_by_side | 14 |
| negative_gap_frac_in_line | 0.000 |
| negative_gap_note | negative gaps are physically possible for staggered / side-by-side pairs (mixed traffic, two-wheelers) but not for in-line pairs |
| gap_minus_(front_to_front_minus_lead_length)_m.median | 0.000 |
| gap_minus_(front_to_front_minus_lead_length)_m.p99_abs | 0.0001 |
| headway_vs_gap_over_follower_speed.median_rel_diff | -1.52e-06 |
| headway_vs_gap_over_follower_speed.p90_abs_rel_diff | 5.31e-05 |
| headway_vs_gap_over_follower_speed.n | 924 |
| reference_point_note | headway compared with gap / follower speed at the same sample: agreement means gap and headway use the same reference points (rear of lead / front of follower) |

### 11.1 Manual verification of counts

Method: For 4 fixed 30-s intervals (chosen in configs/report_viz.yaml before any automated counts existed) I rendered time-space diagrams (time vs position s along the data-derived road axis) of MOVING points only (per-pixel temporal-median background subtraction, z 0.3-5 m), one figure per direction lane band, with the counting line s0; no automated detections, tracks or boxes are drawn. Each road user appears as a streak; I read the time at which each streak's centre crosses s0 (precision ~0.2 s). Ambiguous cases (pairs travelling together, objects at window boundaries, possible split objects) were checked on zoomed BEV contact sheets (0.2-0.4 s steps, views/manual/zoom_*.png). Group (motor_vehicle / non_motorized / unknown) is my impression from streak slope and size: speed >= 5 m/s or car-sized body -> motor_vehicle; < 3 m/s and small -> non_motorized (pedestrian/bicycle); 3-5 m/s -> unknown (bicycle vs two-wheeler indistinguishable). Speeds are read from the streak slope (+-1 m/s).


| interval | window (s) | direction | manual | manual uncertain | automatic | matched | missed by auto (t) | extra in auto (t) |
|---|---|---|---|---|---|---|---|---|
| I1 | 20–50 | Direction A (entry/exit mapping unconfirmed) | 2 | 0 | 2 | 2 | [] | [] |
| I1 | 20–50 | Direction B (entry/exit mapping unconfirmed) | 13 | 1 | 13 | 13 | [] | [] |
| I2 | 95–125 | Direction A (entry/exit mapping unconfirmed) | 2 | 0 | 2 | 2 | [] | [] |
| I2 | 95–125 | Direction B (entry/exit mapping unconfirmed) | 8 | 1 | 7 | 7 | [125.0] | [] |
| I3 | 170–200 | Direction A (entry/exit mapping unconfirmed) | 5 | 0 | 2 | 2 | [178.2, 189.1, 190.2] | [] |
| I3 | 170–200 | Direction B (entry/exit mapping unconfirmed) | 17 | 1 | 14 | 14 | [174.7, 185.4, 187.0] | [] |
| I4 | 245–275 | Direction A (entry/exit mapping unconfirmed) | 4 | 0 | 2 | 2 | [245.2, 256.9] | [] |
| I4 | 245–275 | Direction B (entry/exit mapping unconfirmed) | 10 | 2 | 9 | 9 | [253.8] | [] |


By road-user group (verified intervals only):

| group | manual | automatic |
|---|---|---|
| motor_vehicle | 45 | 37 |
| non_motorized | 5 | 5 |
| unknown | 11 | 9 |


Over the verified intervals only: count accuracy **83.6 %** (1 − |auto − manual| / manual), manual crossings found by the automation 83.6 %, automatic crossings confirmed 100.0 %. manual counts come from visual inspection of rendered point-cloud images by one annotator; uncertain cases are flagged in data/processed/manual_counts.json. No dataset-wide precision/recall is claimed (no ground truth outside these intervals).

![Manual verification image (I1)](../../outputs/visualizations/views/manual/I1_timespace_A.png)

*Manual verification image (I1)* (`outputs/visualizations/views/manual/I1_timespace_A.png`)

## 12. Visualizations

![01_raw](../../outputs/visualizations/views/01_raw_o3d.png)

*01_raw* (`outputs/visualizations/views/01_raw_o3d.png`)

![01_raw](../../outputs/visualizations/views/01_raw_bev.png)

*01_raw* (`outputs/visualizations/views/01_raw_bev.png`)

![02_preprocessed: visualization-level preprocessing (ROI crop, 0.1 m voxel, statistical outlier removal): 22702 -> 14762 points; pipeline preprocessing is A2's 07_preprocess](../../outputs/visualizations/views/02_preprocessed_o3d.png)

*02_preprocessed: visualization-level preprocessing (ROI crop, 0.1 m voxel, statistical outlier removal): 22702 -> 14762 points; pipeline preprocessing is A2's 07_preprocess* (`outputs/visualizations/views/02_preprocessed_o3d.png`)

![03_ground_removed: height threshold in level frame (ground_calibration.json) (visualization re-implementation)](../../outputs/visualizations/views/03_ground_removed_o3d.png)

*03_ground_removed: height threshold in level frame (ground_calibration.json) (visualization re-implementation)* (`outputs/visualizations/views/03_ground_removed_o3d.png`)

![03_ground_removed: height threshold in level frame (ground_calibration.json) (visualization re-implementation)](../../outputs/visualizations/views/03_ground_removed_bev.png)

*03_ground_removed: height threshold in level frame (ground_calibration.json) (visualization re-implementation)* (`outputs/visualizations/views/03_ground_removed_bev.png`)

![04_detections](../../outputs/visualizations/views/04_detections_o3d.png)

*04_detections* (`outputs/visualizations/views/04_detections_o3d.png`)

![04_detections](../../outputs/visualizations/views/04_detections_bev.png)

*04_detections* (`outputs/visualizations/views/04_detections_bev.png`)

![05_tracking](../../outputs/visualizations/views/05_tracking_bev.png)

*05_tracking* (`outputs/visualizations/views/05_tracking_bev.png`)

![05_tracking](../../outputs/visualizations/views/05_tracking_o3d.png)

*05_tracking* (`outputs/visualizations/views/05_tracking_o3d.png`)

![06_counting](../../outputs/visualizations/views/06_counting.png)

*06_counting* (`outputs/visualizations/views/06_counting.png`)

![06_counting](../../outputs/visualizations/views/06_counting_bev.png)

*06_counting* (`outputs/visualizations/views/06_counting_bev.png`)

![07_size](../../outputs/visualizations/views/07_size_trajectories.png)

*07_size* (`outputs/visualizations/views/07_size_trajectories.png`)

![07_size](../../outputs/visualizations/views/07_size_scatter.png)

*07_size* (`outputs/visualizations/views/07_size_scatter.png`)

![08_direction](../../outputs/visualizations/views/08_direction.png)

*08_direction* (`outputs/visualizations/views/08_direction.png`)

![09_tailgating](../../outputs/visualizations/views/09_tailgating_bev.png)

*09_tailgating* (`outputs/visualizations/views/09_tailgating_bev.png`)

![09_tailgating](../../outputs/visualizations/views/09_tailgating_hist.png)

*09_tailgating* (`outputs/visualizations/views/09_tailgating_hist.png`)


Animation: `outputs/visualizations/17_tracking_animation.gif` — tracks + gaps, frames [2407, 2605] (open the GIF separately; not embedded).

Interactive viewer: `python scripts/view_frames.py --start 100` (keys N/P, SPACE, 1–5 layers, C colour); offscreen: `--render --frames ...`.

## 13. Limitations

* Single static roadside flash LiDAR (FOV ≈ ±70° × ±44°, ground visible only to ~10–15 m): far-lane road users are partially occluded by near-lane traffic; box dimensions of truncated/occluded objects are unreliable.
* Each frame is read out over ~96 ms in row bands; a fast vehicle moves ~1.4 m within one frame (rolling-shutter distortion of shape and length).
* Road-user categories (two-wheeler vs bicycle vs pedestrian etc.) are heuristic (size + speed); bicycles and slow two-wheelers overlap in both, hence the 'unknown' group.
* Entry/exit labels depend on the gate side, which is unconfirmed in road_model.json; A/B are data-derived.
* Counting accuracy is only known for the manually verified intervals (single annotator reading point-cloud images); no dataset-wide precision/recall is reported.
* Tailgating results are preliminary measurements, not enforcement-grade evidence.

## 14. Recommendations

* Survey the sensor position and the gate location (or mark the gate zone in road coordinates) to confirm the entry/exit mapping and enable gate-referenced queue analysis.
* Collect a short synchronised video for ground truth of detection, counting and road-user classes; extend manual verification to more intervals and a second annotator.
* Fuse with a camera for category confirmation (bicycle vs motorcycle); fine-tune a learned detector on pseudo-labels from this pipeline.
* Correct per-point timestamps (rolling readout) in box fitting and speed estimation.
* Calibrate tailgating thresholds against local regulations / speed-dependent safe-distance rules before use.

## 15. Reproduction

Run from the project root (`E:\BTPwork\lidar_tailgating`), Python 3.13 environment:

```bash
python scripts/01_inspect_data.py
python scripts/02_decompress.py
python scripts/03_identify_sensor.py
python scripts/04_decode_packets.py
python scripts/04a_decoder_debug.py
python scripts/05_generate_frames.py
python scripts/06_analyze_frames.py
python scripts/07_preprocess.py
python scripts/08_ground_segmentation.py
python scripts/09_detect_objects.py
python scripts/10_track_objects.py
python scripts/11_direction_classification.py
python scripts/12_vehicle_classification.py
python scripts/13_vehicle_counting.py
python scripts/13b_traffic_analytics.py
python scripts/14_tailgating_analysis.py
python scripts/16_validate.py
python scripts/15_generate_report.py
python -m lidartg.report_viz --views --animation   # views + animation
python scripts/16_validate.py --prepare-manual      # manual-verification images
python -m pytest tests -q -p no:cacheprovider
```

See also `README.md`.

## 16. Agent task status and completion reports

| task | agent | status | title | error / next |
|---|---|---|---|---|
| T01 | A1 | COMPLETED | Inspect pcap & packet statistics (01_inspect_data.py) |  |
| T02 | A1 | COMPLETED | Identify sensor (03_identify_sensor.py) |  |
| T03 | A1 | COMPLETED | Decode full pcap into frame store (04_decode_packets.py) |  |
| T03a | A1 | COMPLETED | Decoder debug record & timestamp model (04a_decoder_debug.py) |  |
| T07 | A2 | COMPLETED | Ground segmentation + level-frame calibration (08_ground_segmentation.py) [PRIORITY] |  |
| T04 | A2 | COMPLETED | Point-cloud exports PCD/PLY/KITTI-BIN in batches (05_generate_frames.py) |  |
| T05 | A2 | COMPLETED | Representative frame & data-quality analysis (06_analyze_frames.py) |  |
| T06 | A2 | COMPLETED | Preprocessing pipeline + stats (07_preprocess.py) |  |
| T08a | A3 | COMPLETED | Detector survey: OpenPCDet/PointPillars compatibility report |  |
| T08 | A3 | COMPLETED | 3D detection on all frames (09_detect_objects.py) |  |
| T09 | A4 | COMPLETED | Multi-object tracking (10_track_objects.py) |  |
| T10 | A5 | COMPLETED | Road model + direction classification (11_direction_classification.py) |  |
| T11 | A5 | COMPLETED | Vehicle size classification (12_vehicle_classification.py) |  |
| T12 | A5 | COMPLETED | Direction-wise & size-wise counting (13_vehicle_counting.py) |  |
| T13 | A5 | COMPLETED | Traffic analytics (13b_traffic_analytics.py) |  |
| T14 | A6 | COMPLETED | Headway & tailgating analysis (14_tailgating_analysis.py) |  |
| T17 | A7 | COMPLETED | Visualization tools: Open3D viewer, box/track renders (view_frames.py etc.) |  |
| T15 | A7 | COMPLETED | Validation & manual count verification (16_validate.py) |  |
| T16 | A7 | COMPLETED | Final technical report (15_generate_report.py) |  |
| T18 | ORCH | IN_PROGRESS | End-to-end pipeline runner + README/requirements + final integration run |  |


## Appendix A — Agent completion reports

### `agents/agent_reports/A2_2026-12-13T124837_A2_completion.md`

#### A2 (Point-Cloud Processing Engineer): completion report

Site: Gate No. 5, IIT Roorkee. Tasks T07, T05, T06 and T04 are all COMPLETED. Phases 4, 5, 6 and 7 are COMPLETED, and every validation check passed. `pytest tests` reports 94 passed.

##### T07: Ground calibration and segmentation (`scripts/08_ground_segmentation.py`, `lidartg/ground.py`)
* Method:
  1. Per-pixel temporal median range over 300 frames (every 10th usable frame). This gives a static background with passing vehicles removed.
  2. IMU-gated RANSAC plane fit.
  3. Area-balanced refinement: a plane fitted to the median heights of 1 m cells, so the dense near field does not dominate.
* `data/processed/ground_calibration.json`:
  * height **2.633 m**
  * pitch **20.62°** (DIFOP IMU 20.49°, difference +0.13°)
  * roll **1.04°**
  * inlier RMSE 3.5 cm; inlier fraction 0.96
* Spread over 40 single frames: pitch 20.57 ± 0.09°, roll 1.03 ± 0.04°, height 2.628 ± 0.009 m.
* Plain RANSAC is biased towards the near field. On the background it gives pitch 21.43° and height 2.687 m, which explains the earlier estimate of about 20.95°.
* Single plane: **adequate to ±5 cm**. The largest median residual in any range bin is 4.4 cm, out to about 22 m. Residuals are about −4 cm directly under the sensor and +2 cm at 4–8 m.
* Height grid: `data/processed/ground_height_grid.npz`, 0.5 m cells, 819 observed cells. It reduces the residual RMS from 4.5 cm (plane) to 2.4 cm.
  * Lookup: `lidartg.ground.GroundGrid.load().lookup(x, y)`.
  * Beyond the observed area it uses nearest-cell extrapolation up to 10 m, then the plane.
* Segmentation (`ground.segment_ground`): a point is ground if `-0.5 ≤ h ≤ min(0.12 + 0.0053·r, 0.35)`.
  * The threshold is k=4 times a linear fit of the residual sigma against range, with a 0.12 m floor.
  * 99.8 % of background ground points are labelled ground.
  * 0 % of static structure above 0.5 m is labelled ground.
  * Median ground fraction per frame is 0.64 over all 2999 frames (`data/processed/ground_seg_per_frame.csv`).

##### T05: Data quality and representative frames (`scripts/06_analyze_frames.py`)
* Data quality:
  * About 23.5k points per frame, with less than 1 % variation.
  * 2,982 pixels never return (the corners outside the lens circle, and sky).
  * Static range noise is 0.7 cm median, 1.5 cm at 10–20 m and 4–6 cm beyond 20 m.
* The per-pixel background is saved as `data/processed/background_range_median.npy`.
* Per-frame statistics and per-frame vehicle-like clusters are in `data/processed/frame_analysis.csv` and `frame_clusters.csv`. The cluster classification is heuristic.
* 22 representative frames were selected:
  * empty: 315, 905, 2033, 2261
  * single vehicle: 688, 1066, 2165, 2938
  * multiple vehicles: 95, 1296, 1587, 2898
  * large vehicle: 1445, 1475
  * entering/leaving the field of view: 440, 759, 1864, 2631
  * near-field vehicle: 161, 975, 1895, 2751
* Preliminary road geometry in the level frame (input for A5):
  * Axis is [0.351, −0.936], i.e. **−69.5° from +x**. Direction concentration is 0.97.
  * There are two lanes with opposite motion. Near-lane vehicles (lateral offset d ≈ 3.3 m) move along −axis; far-lane vehicles (d ≈ 7.1 m) move along +axis.
  * Object occupancy on the far lane extends to about 40 m along the axis.
  * Entry/exit mapping is **unconfirmed**.
* Only one large vehicle passes in the near field: about 6.7 × 2.4 × 2.6 m, at t ≈ 143–148 s.

##### T06: Preprocessing (`scripts/07_preprocess.py`, `lidartg/preprocess.py`)
* Steps, with median points per frame after each step:
  1. Invalid removal: 23,528
  2. Level-frame ROI (x −3..32, y −50..20, height above ground −0.5..4.5 m): 19,242
  3. Range-adaptive statistical outlier removal (SOR, k=8, 3σ): 19,120
  4. Range-scaled radius outlier removal (ROR, 0.25 m + 0.02·r, at least 2 neighbours): 19,096
  5. 0.08 m voxel downsampling: 13,880
* Foreground object points kept by the outlier filters: 98.35 %.
* Change in vehicle-cluster dimensions after the pipeline (p90 of the absolute change): length 12 cm, width 9 cm, height 4.5 cm.
* Speed is about 70 ms per frame. The runs are resumable in batches of 250 frames.
* Processed clouds are saved for the 22 representative frames only: `data/processed/preprocessed_pcd/*.pcd` plus `manifest.json`.

##### T04: Exports (`scripts/05_generate_frames.py`)
* 320 frames were exported to PCD, PLY and KITTI .bin, all in the level frame: the 22 representative frames plus a 30 s window.
* The window is t = 172.7–202.7 s, chosen because it has the most vehicle-like clusters.
* PCD and PLY files carry intensity, t_offset and pixel fields.
* Total size is about 436 MB.
* Re-reading the files reproduces the source exactly. Open3D reads them.
* `--all` exports every usable frame (about 4 GB). This is documented in `data/pointclouds/README.md`.

##### Limitations and notes for other agents
* The ground is observed only to about 20 m. Beyond that the plane is used.
* Vehicle-like clusters need at least 30 points, so far-lane vehicles beyond about 15 m usually fall below the threshold. Detection (A3) should use range-adaptive minimum point counts.
* ROR also removes some sparse returns beyond about 30 m. For distant or small road users (two-wheelers, pedestrians), detect on the output of the valid + ROI stages, or turn ROR off.
* Single-frame vehicle boxes are partial because of self-occlusion and occlusion between lanes. Use statistics over each track.
* Tree canopy overhangs the far lane near (8.5, 0) in level-frame metres. Use p95 height rather than the maximum.
* Several A3–A6 tests may depend on synthetic data. I did not modify any shared modules.


### `agents/agent_reports/A2_completion.md`

#### A2 (Point-Cloud Processing Engineer): completion report

Site: Gate No. 5, IIT Roorkee. Tasks T07, T05, T06 and T04 are all COMPLETED. Phases 4, 5, 6 and 7 are COMPLETED, and every validation check passed. `pytest tests` reports 94 passed.

##### T07: Ground calibration and segmentation (`scripts/08_ground_segmentation.py`, `lidartg/ground.py`)
* Method:
  1. Per-pixel temporal median range over 300 frames (every 10th usable frame). This gives a static background with passing vehicles removed.
  2. IMU-gated RANSAC plane fit.
  3. Area-balanced refinement: a plane fitted to the median heights of 1 m cells, so the dense near field does not dominate.
* `data/processed/ground_calibration.json`:
  * height **2.633 m**
  * pitch **20.62°** (DIFOP IMU 20.49°, difference +0.13°)
  * roll **1.04°**
  * inlier RMSE 3.5 cm; inlier fraction 0.96
* Spread over 40 single frames: pitch 20.57 ± 0.09°, roll 1.03 ± 0.04°, height 2.628 ± 0.009 m.
* Plain RANSAC is biased towards the near field. On the background it gives pitch 21.43° and height 2.687 m, which explains the earlier estimate of about 20.95°.
* Single plane: **adequate to ±5 cm**. The largest median residual in any range bin is 4.4 cm, out to about 22 m. Residuals are about −4 cm directly under the sensor and +2 cm at 4–8 m.
* Height grid: `data/processed/ground_height_grid.npz`, 0.5 m cells, 819 observed cells. It reduces the residual RMS from 4.5 cm (plane) to 2.4 cm.
  * Lookup: `lidartg.ground.GroundGrid.load().lookup(x, y)`.
  * Beyond the observed area it uses nearest-cell extrapolation up to 10 m, then the plane.
* Segmentation (`ground.segment_ground`): a point is ground if `-0.5 ≤ h ≤ min(0.12 + 0.0053·r, 0.35)`.
  * The threshold is k=4 times a linear fit of the residual sigma against range, with a 0.12 m floor.
  * 99.8 % of background ground points are labelled ground.
  * 0 % of static structure above 0.5 m is labelled ground.
  * Median ground fraction per frame is 0.64 over all 2999 frames (`data/processed/ground_seg_per_frame.csv`).

##### T05: Data quality and representative frames (`scripts/06_analyze_frames.py`)
* Data quality:
  * About 23.5k points per frame, with less than 1 % variation.
  * 2,982 pixels never return (the corners outside the lens circle, and sky).
  * Static range noise is 0.7 cm median, 1.5 cm at 10–20 m and 4–6 cm beyond 20 m.
* The per-pixel background is saved as `data/processed/background_range_median.npy`.
* Per-frame statistics and per-frame vehicle-like clusters are in `data/processed/frame_analysis.csv` and `frame_clusters.csv`. The cluster classification is heuristic.
* 22 representative frames were selected:
  * empty: 315, 905, 2033, 2261
  * single vehicle: 688, 1066, 2165, 2938
  * multiple vehicles: 95, 1296, 1587, 2898
  * large vehicle: 1445, 1475
  * entering/leaving the field of view: 440, 759, 1864, 2631
  * near-field vehicle: 161, 975, 1895, 2751
* Preliminary road geometry in the level frame (input for A5):
  * Axis is [0.351, −0.936], i.e. **−69.5° from +x**. Direction concentration is 0.97.
  * There are two lanes with opposite motion. Near-lane vehicles (lateral offset d ≈ 3.3 m) move along −axis; far-lane vehicles (d ≈ 7.1 m) move along +axis.
  * Object occupancy on the far lane extends to about 40 m along the axis.
  * Entry/exit mapping is **unconfirmed**.
* Only one large vehicle passes in the near field: about 6.7 × 2.4 × 2.6 m, at t ≈ 143–148 s.

##### T06: Preprocessing (`scripts/07_preprocess.py`, `lidartg/preprocess.py`)
* Steps, with median points per frame after each step:
  1. Invalid removal: 23,528
  2. Level-frame ROI (x −3..32, y −50..20, height above ground −0.5..4.5 m): 19,242
  3. Range-adaptive statistical outlier removal (SOR, k=8, 3σ): 19,120
  4. Range-scaled radius outlier removal (ROR, 0.25 m + 0.02·r, at least 2 neighbours): 19,096
  5. 0.08 m voxel downsampling: 13,880
* Foreground object points kept by the outlier filters: 98.35 %.
* Change in vehicle-cluster dimensions after the pipeline (p90 of the absolute change): length 12 cm, width 9 cm, height 4.5 cm.
* Speed is about 70 ms per frame. The runs are resumable in batches of 250 frames.
* Processed clouds are saved for the 22 representative frames only: `data/processed/preprocessed_pcd/*.pcd` plus `manifest.json`.

##### T04: Exports (`scripts/05_generate_frames.py`)
* 320 frames were exported to PCD, PLY and KITTI .bin, all in the level frame: the 22 representative frames plus a 30 s window.
* The window is t = 172.7–202.7 s, chosen because it has the most vehicle-like clusters.
* PCD and PLY files carry intensity, t_offset and pixel fields.
* Total size is about 436 MB.
* Re-reading the files reproduces the source exactly. Open3D reads them.
* `--all` exports every usable frame (about 4 GB). This is documented in `data/pointclouds/README.md`.

##### Limitations and notes for other agents
* The ground is observed only to about 20 m. Beyond that the plane is used.
* Vehicle-like clusters need at least 30 points, so far-lane vehicles beyond about 15 m usually fall below the threshold. Detection (A3) should use range-adaptive minimum point counts.
* ROR also removes some sparse returns beyond about 30 m. For distant or small road users (two-wheelers, pedestrians), detect on the output of the valid + ROI stages, or turn ROR off.
* Single-frame vehicle boxes are partial because of self-occlusion and occlusion between lanes. Use statistics over each track.
* Tree canopy overhangs the far lane near (8.5, 0) in level-frame metres. Use p95 height rather than the maximum.
* Several A3–A6 tests may depend on synthetic data. I did not modify any shared modules.


### `agents/agent_reports/A3_2026-12-13T035647_A3_completion.md`

#### A3 completion report — 3D Object Detection Engineer (T08a, T08 / phase 8)

##### T08a — detector survey (`outputs/reports/09_detector_survey.md`)
* Checked runnability: `spconv-cu126 2.3.8` has a cp313 win_amd64 wheel (downloaded to scratch, not
  installed), but OpenPCDet is not on PyPI and must compile its own CUDA ops. Local nvcc is 11.6 on
  PATH (12.1/12.2 installed) vs torch cu126. VS Build Tools 2019/2026 exist. No cp313 wheels for
  torch-scatter 2.1.2 / mmcv 2.1.0. Checkpoints must be downloaded by hand. So a deep model would mean
  hours of fragile building and changes to the shared environment. **Not attempted.**
* Domain gap: flash LiDAR 144×192 (~0.7°/px), static mount at 2.63 m pitched 20.6° down, intensity
  0–255. KITTI/nuScenes models were trained on horizontal spinning sensors ~1.7 m high on a car. A
  pretrained model would at least need level-frame input shifted to the training sensor height, an
  intensity rescale and range cropping. There are no labels to fine-tune with.
* **Decision: the classical static-sensor pipeline is the primary detector.** No deep-model results
  exist or are claimed.

##### T08 — detection (`scripts/09_detect_objects.py`, `lidartg/detect.py`, `lidartg/background.py`,
`lidartg/detect_viz.py`, `configs/detection.yaml`, `tests/test_detect.py`)
Pipeline:
1. Per-pixel background from all 2999 usable frames, built in chunks of pixels: `bg = p70` of valid
   ranges, `spread = p70 − p40`. A pixel that returns in fewer than 20 % of frames is treated as
   "no-return background". Pixels from missing packets count as missing. Cached in
   `data/processed/background_{range,spread,validfrac}.npy` plus `background_meta.json`.
2. A pixel is foreground if `r < bg − max(0.6 m, 0.06·bg, 3·spread)`. Points go to the level frame
   using **A2's `ground_calibration.json`** (h=2.633 m, pitch 20.6°) and are kept if 0.25 < z < 5 m.
3. Clustering: connected components over two kinds of edge. (a) Pixel-grid neighbours (radius 2) with
   3D distance < 0.35 + 0.035·range·pixel-offset. (b) Any pair of foreground points < 0.5 m apart in
   level XY. Clusters need at least 10 points.
4. Box: min-area rectangle from a 1° yaw search. Min-area, L-shape closeness and variance gave the
   same yaw consistency (median deviation 10–11° from the apparent lane direction), so I kept the
   simplest. l ≥ w; yaw wrapped to (−π/2, π/2]; h = p98 of z, box bottom on the ground.
   `truncated` = touches the grid/FOV edge, or a neighbouring pixel ≥1 m nearer that is **above the
   ground**. The ground-pixel exclusion fixed false "occluded" flags on vehicles' lower edges.
5. Rejects: zmin > 1.5 m, h < 0.5 m, l > 20, w > 4, h > 5 m. Heuristic classes: pedestrian,
   two_wheeler, car, large_vehicle, unknown (`cls_source=heuristic_size`). Score =
   (1−exp(−n/60)) × 0.8 if truncated × 0.5 if unknown.
6. `t` = mean per-point time. `wall_ts` = frame wall_ts + (t − frame sensor_ts). `det_id` =
   frame·1000 + k. Output goes to batches of 100 frames plus `manifest.json` (keyed by a parameter
   hash, so re-runs resume), then merged into `detections.csv` and `frame_stats.csv`.

Executed on all **2999** usable frames in about 37 s for detection (~50 s with background and
visualisations). Phase 8 is COMPLETED with **12/12 checks passing**:
* every frame processed; no NaN; unique ids; l ≥ w; yaw range correct
* every object time falls inside its frame's readout window
* 100 % of the 2488 frames with ≥100 foreground points have a detection
* 0 % static-hotspot detections
* background defined for 98 % of in-FOV pixels
* median untruncated car 3.38×1.57×1.51 m; two-wheeler h 1.50 m
* the calibration used is A2's

Results:
* **8894 detections**, in 2842/2999 frames (94.8 %); 2.97 per frame on average, max 9.
* By class: two_wheeler 4239, pedestrian 4022, unknown 383, car 194, large_vehicle 56.
* 33.6 % flagged truncated.
* Median visible dims (l×w×h): two-wheeler 1.61×0.54×1.49 m, pedestrian 0.79×0.41×1.43,
  car 3.34×1.57×1.56, large vehicle 5.41×2.23×2.66 (a minibus passing ~3 m from the sensor; always
  truncated at the FOV edge).
* Scene: mostly two-wheelers in two lanes and pedestrians along both road edges. Very few cars.

Visual checks (read and inspected):
* `09_bev_representative.png`, `09_frame_*_o3d.png` (6 frames), `09_bev_montage.png`,
  `09_detection_sanity.png`.
* Boxes enclose the riders, pedestrians, the car and the minibus. Frames with no traffic show no
  detections.

Tests: `tests/test_detect.py` has 6 tests (box fit for all criteria, background stats with
traffic/missing/sky pixels, end-to-end synthetic frame, occlusion vs. ground neighbour,
classification). The full suite passes (77 tests).

##### Limitations / failure modes
* Dimensions are visible-extent lower bounds. For example, two-wheeler length median is 1.6 m
  against a real ~1.8–2 m.
* Objects within ~0.5 m of each other merge (riders side by side). Vehicles can split where glass or
  dark paint gives no return.
* Pedestrian vs. two-wheeler is a size heuristic only and overlaps. A4/A5 should use speed from
  tracks to separate walkers (~1.5 m/s) from riders.
* A vehicle stationary for more than ~30 % of the capture would be absorbed into the p70 background.
* Few points beyond ~20 m; far objects are low-score fragments.
* Small per-frame rolling-shutter skew inside an object is ignored (`t` = mean point time).

##### Notes for other agents
* A4 (tracking): detections are mostly small and fast-changing. Use `t` (not frame time) and treat
  `truncated` dims as unreliable.
* A5 (classes): the size-only classes are preliminary; combining them with track speed and the
  p90 dims over a track is recommended.


### `agents/agent_reports/A3_completion.md`

#### A3 completion report — 3D Object Detection Engineer (T08a, T08 / phase 8)

##### T08a — detector survey (`outputs/reports/09_detector_survey.md`)
* Checked runnability: `spconv-cu126 2.3.8` has a cp313 win_amd64 wheel (downloaded to scratch, not
  installed), but OpenPCDet is not on PyPI and must compile its own CUDA ops. Local nvcc is 11.6 on
  PATH (12.1/12.2 installed) vs torch cu126. VS Build Tools 2019/2026 exist. No cp313 wheels for
  torch-scatter 2.1.2 / mmcv 2.1.0. Checkpoints must be downloaded by hand. So a deep model would mean
  hours of fragile building and changes to the shared environment. **Not attempted.**
* Domain gap: flash LiDAR 144×192 (~0.7°/px), static mount at 2.63 m pitched 20.6° down, intensity
  0–255. KITTI/nuScenes models were trained on horizontal spinning sensors ~1.7 m high on a car. A
  pretrained model would at least need level-frame input shifted to the training sensor height, an
  intensity rescale and range cropping. There are no labels to fine-tune with.
* **Decision: the classical static-sensor pipeline is the primary detector.** No deep-model results
  exist or are claimed.

##### T08 — detection (`scripts/09_detect_objects.py`, `lidartg/detect.py`, `lidartg/background.py`,
`lidartg/detect_viz.py`, `configs/detection.yaml`, `tests/test_detect.py`)
Pipeline:
1. Per-pixel background from all 2999 usable frames, built in chunks of pixels: `bg = p70` of valid
   ranges, `spread = p70 − p40`. A pixel that returns in fewer than 20 % of frames is treated as
   "no-return background". Pixels from missing packets count as missing. Cached in
   `data/processed/background_{range,spread,validfrac}.npy` plus `background_meta.json`.
2. A pixel is foreground if `r < bg − max(0.6 m, 0.06·bg, 3·spread)`. Points go to the level frame
   using **A2's `ground_calibration.json`** (h=2.633 m, pitch 20.6°) and are kept if 0.25 < z < 5 m.
3. Clustering: connected components over two kinds of edge. (a) Pixel-grid neighbours (radius 2) with
   3D distance < 0.35 + 0.035·range·pixel-offset. (b) Any pair of foreground points < 0.5 m apart in
   level XY. Clusters need at least 10 points.
4. Box: min-area rectangle from a 1° yaw search. Min-area, L-shape closeness and variance gave the
   same yaw consistency (median deviation 10–11° from the apparent lane direction), so I kept the
   simplest. l ≥ w; yaw wrapped to (−π/2, π/2]; h = p98 of z, box bottom on the ground.
   `truncated` = touches the grid/FOV edge, or a neighbouring pixel ≥1 m nearer that is **above the
   ground**. The ground-pixel exclusion fixed false "occluded" flags on vehicles' lower edges.
5. Rejects: zmin > 1.5 m, h < 0.5 m, l > 20, w > 4, h > 5 m. Heuristic classes: pedestrian,
   two_wheeler, car, large_vehicle, unknown (`cls_source=heuristic_size`). Score =
   (1−exp(−n/60)) × 0.8 if truncated × 0.5 if unknown.
6. `t` = mean per-point time. `wall_ts` = frame wall_ts + (t − frame sensor_ts). `det_id` =
   frame·1000 + k. Output goes to batches of 100 frames plus `manifest.json` (keyed by a parameter
   hash, so re-runs resume), then merged into `detections.csv` and `frame_stats.csv`.

Executed on all **2999** usable frames in about 37 s for detection (~50 s with background and
visualisations). Phase 8 is COMPLETED with **12/12 checks passing**:
* every frame processed; no NaN; unique ids; l ≥ w; yaw range correct
* every object time falls inside its frame's readout window
* 100 % of the 2488 frames with ≥100 foreground points have a detection
* 0 % static-hotspot detections
* background defined for 98 % of in-FOV pixels
* median untruncated car 3.38×1.57×1.51 m; two-wheeler h 1.50 m
* the calibration used is A2's

Results:
* **8894 detections**, in 2842/2999 frames (94.8 %); 2.97 per frame on average, max 9.
* By class: two_wheeler 4239, pedestrian 4022, unknown 383, car 194, large_vehicle 56.
* 33.6 % flagged truncated.
* Median visible dims (l×w×h): two-wheeler 1.61×0.54×1.49 m, pedestrian 0.79×0.41×1.43,
  car 3.34×1.57×1.56, large vehicle 5.41×2.23×2.66 (a minibus passing ~3 m from the sensor; always
  truncated at the FOV edge).
* Scene: mostly two-wheelers in two lanes and pedestrians along both road edges. Very few cars.

Visual checks (read and inspected):
* `09_bev_representative.png`, `09_frame_*_o3d.png` (6 frames), `09_bev_montage.png`,
  `09_detection_sanity.png`.
* Boxes enclose the riders, pedestrians, the car and the minibus. Frames with no traffic show no
  detections.

Tests: `tests/test_detect.py` has 6 tests (box fit for all criteria, background stats with
traffic/missing/sky pixels, end-to-end synthetic frame, occlusion vs. ground neighbour,
classification). The full suite passes (77 tests).

##### Limitations / failure modes
* Dimensions are visible-extent lower bounds. For example, two-wheeler length median is 1.6 m
  against a real ~1.8–2 m.
* Objects within ~0.5 m of each other merge (riders side by side). Vehicles can split where glass or
  dark paint gives no return.
* Pedestrian vs. two-wheeler is a size heuristic only and overlaps. A4/A5 should use speed from
  tracks to separate walkers (~1.5 m/s) from riders.
* A vehicle stationary for more than ~30 % of the capture would be absorbed into the p70 background.
* Few points beyond ~20 m; far objects are low-score fragments.
* Small per-frame rolling-shutter skew inside an object is ignored (`t` = mean point time).

##### Notes for other agents
* A4 (tracking): detections are mostly small and fast-changing. Use `t` (not frame time) and treat
  `truncated` dims as unreliable.
* A5 (classes): the size-only classes are preliminary; combining them with track speed and the
  p90 dims over a track is recommended.


### `agents/agent_reports/A4_2026-12-13T124841_A4_completion.md`

#### A4 (Tracking Engineer): T09 completion report

##### Implemented
* `lidartg/track.py`: an AB3DMOT-style 3D multi-object tracker in the level frame.
  * **Filter:** constant-velocity Kalman filter on a reference point (x, y, vx, vy). Height z is smoothed with an EMA. Box sizes are kept per track as sample lists, with median and p90 reported, because detector dims are lower bounds.
  * **Timing:** dt comes from each detection's own `t` (sensor clock), not a fixed 0.1 s. Coasting uses the frame `sensor_ts` + 0.048 s (mid-readout).
  * **Visible-side bias:** in `size_compensated` mode the observed centre is shifted away from the sensor along the box axes by half of (track p90 size − observed size), clipped to 2.5 m. On synthetic data this cuts the car centre RMS error by more than 40 %. Long vehicles improve less until their full length has been seen.
  * **Association:** Hungarian assignment (scipy) on Mahalanobis² plus a size term. Gates:
    * Mahalanobis chi² (13.8).
    * Physical gate: gate_base + v_max·dt.
    * Size gate for tentative tracks, so static clutter cannot capture an entering vehicle.
  * **Track management:**
    * A track is confirmed after 3 hits in 5 frames, and only if its speed is ≤ the class v_max.
    * A confirmed track coasts up to 12 frames, or 30 frames when it is stationary (< 0.5 m/s, for queues and stop-and-go at the gate).
    * A tentative track dies after 1 miss.
    * Trailing coasted rows are trimmed when a track ends.
  * **Gate 5 site additions:**
    * All classes are tracked.
    * Class-aware `class_params` (sigma_accel, v_max, gate_base) are keyed by the track's dominant size-only class. Speed caps are kept loose because a fast "pedestrian" may be a rider.
    * A `class_gate` stops a clearly-pedestrian track from taking a non-truncated car or large_vehicle detection, and the reverse.
    * `cls_votes` (JSON) and `group_hint` (motor_vehicle / non_motorized / unknown, from a 0.6 vote share; size-only) are added to `tracks_summary.csv`.
* `scripts/10_track_objects.py`: produces the contract CSVs, checkpoints every 500 frames with resume (checked to match a full run exactly), real `t.check`s, stats, 4 figures, and the md/json report. A full run takes about 13 s.
* `configs/tracking.yaml` holds all parameters.
* `tests/test_track.py` has 12 tests:
  * the output contract
  * one track per object and no ID switch, covering close followers, opposite directions and a crossing
  * coasting through 3 missed frames
  * velocity and heading
  * the size compensation gain
  * irregular readout dt
  * the max-speed gate
  * clutter
  * resume equal to a full run
  * a pedestrian beside an occluded vehicle not being merged
  * a stopped vehicle keeping its ID through a 2 s detection gap
  * cls_votes / group_hint

##### Results on the real data (8894 detections, 2999 frames)
* There are 193 tracks, of which 180 are confirmed: 168 moving (displacement > 5 m) and 12 stationary. 99.8 % of detections are in confirmed tracks, so the detector output is clean.
* Median speed of moving tracks: 6.0 m/s (p10 2.8, p90 8.1, max 10.8). Median confirmed duration is 3.8 s (p90 8.7 s).
* By group_hint, confirmed tracks are:

  | group_hint | tracks | median speed |
  |---|---|---|
  | motor_vehicle | 100 | 6.3 m/s |
  | non_motorized | 23 | 1.3 m/s |
  | unknown | 57 | 6.1 m/s |

* Detections in confirmed tracks by class:

  | class | in confirmed tracks / total |
  |---|---|
  | two_wheeler | 4237/4239 |
  | pedestrian | 4015/4022 |
  | car | 194/194 |
  | large_vehicle | 56/56 |

* All 11 checks pass and phase 9 is COMPLETED.
* The trajectories form two diagonal road bands between the sensor and the hedge. Tracks start and end at the edge of the coverage area.

##### ID stability (heuristic; there is no ground truth)
* **Mid-FOV starts and ends:** 4 tracks start more than 4 m inside the coverage area and none end there.
* **Fragment pairs:** 8 cases where a track ends and a new one starts ≤ 1.5 s later within 4 m of the extrapolated position. That was 11 with an 8-frame coast; I raised it to 12 frames.
* **Duplicate pairs:** 13 pairs of confirmed tracks stay < 1.5 m apart for ≥ 5 frames. These are either side-by-side two-wheelers or pedestrians, or a split detection; the data cannot tell which.
* **Mixed class votes:** 6 confirmed tracks have ≥ 3 pedestrian votes and ≥ 3 car/large_vehicle votes. All are moving at 2.5–7 m/s and are heavily truncated, so this looks like size-class flicker on partial boxes, but I have not verified that.
* **Speed outlier removed:** with tentative_max_misses = 2, one 1-hit track jumped 9 m in 0.3 s and produced a spurious 24 m/s track. Setting it to 1 removed that.

##### Limitations
* There is no ground truth, so the ID-switch counts are heuristic.
* The tracker uses a single CV model.
* Size compensation assumes the hidden part of the object faces away from the sensor, and it depends on the detector's yaw.
* `group_hint` is size-only. A5 should assign the final group using speed.
* Row `state` is the online state. Select tracks with `tracks_summary.confirmed`.
* Detector splits and merges carry through into the tracks.

##### Notes for other agents
* `tests/test_tailgating.py::test_script_end_to_end_synthetic` (owned by A6) currently fails with `KeyError: 'Column not found: observed'`. My tests pass.


### `agents/agent_reports/A4_completion.md`

#### A4 (Tracking Engineer): T09 completion report

##### Implemented
* `lidartg/track.py`: an AB3DMOT-style 3D multi-object tracker in the level frame.
  * **Filter:** constant-velocity Kalman filter on a reference point (x, y, vx, vy). Height z is smoothed with an EMA. Box sizes are kept per track as sample lists, with median and p90 reported, because detector dims are lower bounds.
  * **Timing:** dt comes from each detection's own `t` (sensor clock), not a fixed 0.1 s. Coasting uses the frame `sensor_ts` + 0.048 s (mid-readout).
  * **Visible-side bias:** in `size_compensated` mode the observed centre is shifted away from the sensor along the box axes by half of (track p90 size − observed size), clipped to 2.5 m. On synthetic data this cuts the car centre RMS error by more than 40 %. Long vehicles improve less until their full length has been seen.
  * **Association:** Hungarian assignment (scipy) on Mahalanobis² plus a size term. Gates:
    * Mahalanobis chi² (13.8).
    * Physical gate: gate_base + v_max·dt.
    * Size gate for tentative tracks, so static clutter cannot capture an entering vehicle.
  * **Track management:**
    * A track is confirmed after 3 hits in 5 frames, and only if its speed is ≤ the class v_max.
    * A confirmed track coasts up to 12 frames, or 30 frames when it is stationary (< 0.5 m/s, for queues and stop-and-go at the gate).
    * A tentative track dies after 1 miss.
    * Trailing coasted rows are trimmed when a track ends.
  * **Gate 5 site additions:**
    * All classes are tracked.
    * Class-aware `class_params` (sigma_accel, v_max, gate_base) are keyed by the track's dominant size-only class. Speed caps are kept loose because a fast "pedestrian" may be a rider.
    * A `class_gate` stops a clearly-pedestrian track from taking a non-truncated car or large_vehicle detection, and the reverse.
    * `cls_votes` (JSON) and `group_hint` (motor_vehicle / non_motorized / unknown, from a 0.6 vote share; size-only) are added to `tracks_summary.csv`.
* `scripts/10_track_objects.py`: produces the contract CSVs, checkpoints every 500 frames with resume (checked to match a full run exactly), real `t.check`s, stats, 4 figures, and the md/json report. A full run takes about 13 s.
* `configs/tracking.yaml` holds all parameters.
* `tests/test_track.py` has 12 tests:
  * the output contract
  * one track per object and no ID switch, covering close followers, opposite directions and a crossing
  * coasting through 3 missed frames
  * velocity and heading
  * the size compensation gain
  * irregular readout dt
  * the max-speed gate
  * clutter
  * resume equal to a full run
  * a pedestrian beside an occluded vehicle not being merged
  * a stopped vehicle keeping its ID through a 2 s detection gap
  * cls_votes / group_hint

##### Results on the real data (8894 detections, 2999 frames)
* There are 193 tracks, of which 180 are confirmed: 168 moving (displacement > 5 m) and 12 stationary. 99.8 % of detections are in confirmed tracks, so the detector output is clean.
* Median speed of moving tracks: 6.0 m/s (p10 2.8, p90 8.1, max 10.8). Median confirmed duration is 3.8 s (p90 8.7 s).
* By group_hint, confirmed tracks are:

  | group_hint | tracks | median speed |
  |---|---|---|
  | motor_vehicle | 100 | 6.3 m/s |
  | non_motorized | 23 | 1.3 m/s |
  | unknown | 57 | 6.1 m/s |

* Detections in confirmed tracks by class:

  | class | in confirmed tracks / total |
  |---|---|
  | two_wheeler | 4237/4239 |
  | pedestrian | 4015/4022 |
  | car | 194/194 |
  | large_vehicle | 56/56 |

* All 11 checks pass and phase 9 is COMPLETED.
* The trajectories form two diagonal road bands between the sensor and the hedge. Tracks start and end at the edge of the coverage area.

##### ID stability (heuristic; there is no ground truth)
* **Mid-FOV starts and ends:** 4 tracks start more than 4 m inside the coverage area and none end there.
* **Fragment pairs:** 8 cases where a track ends and a new one starts ≤ 1.5 s later within 4 m of the extrapolated position. That was 11 with an 8-frame coast; I raised it to 12 frames.
* **Duplicate pairs:** 13 pairs of confirmed tracks stay < 1.5 m apart for ≥ 5 frames. These are either side-by-side two-wheelers or pedestrians, or a split detection; the data cannot tell which.
* **Mixed class votes:** 6 confirmed tracks have ≥ 3 pedestrian votes and ≥ 3 car/large_vehicle votes. All are moving at 2.5–7 m/s and are heavily truncated, so this looks like size-class flicker on partial boxes, but I have not verified that.
* **Speed outlier removed:** with tentative_max_misses = 2, one 1-hit track jumped 9 m in 0.3 s and produced a spurious 24 m/s track. Setting it to 1 removed that.

##### Limitations
* There is no ground truth, so the ID-switch counts are heuristic.
* The tracker uses a single CV model.
* Size compensation assumes the hidden part of the object faces away from the sensor, and it depends on the detector's yaw.
* `group_hint` is size-only. A5 should assign the final group using speed.
* Row `state` is the online state. Select tracks with `tracks_summary.confirmed`.
* Detector splits and merges carry through into the tracks.

##### Notes for other agents
* `tests/test_tailgating.py::test_script_end_to_end_synthetic` (owned by A6) currently fails with `KeyError: 'Column not found: observed'`. My tests pass.


### `agents/agent_reports/A5_2026-12-13T125318_A5_completion.md`

#### A5 — Traffic Analytics Engineer: completion report (T10–T13, phases 10–13)

All four phases ran on the final A4 tracks after T09 was COMPLETED (tracks written 2026-12-13 12:48 IST).
All phases are COMPLETED with all validation checks passing. Tests: `python -m pytest tests -q`, 98 passed
(A5 tests are in test_road.py, test_classify.py, test_counting.py and test_analytics.py, using synthetic
tracks from tests/a5_synth.py).

##### Implemented (own files only)
* `lidartg/road.py` + `scripts/11_direction_classification.py`. The road axis comes from the weighted doubled-angle
  mode of the net displacement of moving confirmed tracks. Lanes come from a GMM/BIC fit of per-track median lateral offset.
  The counting line is placed at the centre of the coverage plateau, where coverage means consecutive observations
  bracket the bin. Bins with anomalous dwell are excluded. Direction rules: ≥2 consecutive observed positions, minimum
  displacement and duration, a reversal check, a motion-consistency check and a lateral-motion check. Stationary tracks
  are detected. Unconfirmed tracks are never A/B. Gate-evidence analysis covers static structure across the road
  (from the background range model), per-track stop locations and segment traversal speeds. Outputs include zones
  with `source`, and `entry_exit`.
* `lidartg/classify.py` + `scripts/12_vehicle_classification.py` + `configs/classification.yaml`. Each track uses the
  p90 of its dimensions over good frames, where a good frame is not truncated, has ≥30 points and is ≤45 m away.
  Ordered size rules are combined with speed rules for two-wheeler- and pedestrian-sized objects (from the site
  config hints). The `group` column is motor_vehicle / non_motorized / unknown, and A4's `group_hint` is recorded
  alongside it. Everything is heuristic.
* `lidartg/counting.py` + `scripts/13_vehicle_counting.py` + `configs/counting.yaml`. Fragments are linked in
  space-time. Each chain is counted at most once, at its first crossing in its own direction, using a smoothed
  s(t). The crossing time is interpolated from per-object timestamps. Duplicate events are suppressed. wall_time is
  in IST, from frame_meta. Tables are grouped by road-user group, with by-group and entry/exit tables alongside.
* `lidartg/analytics.py` + `scripts/13b_traffic_analytics.py`. Covers volume (30 s and 1 min), zone speeds with a
  reliability flag, density per frame, headways by direction and by lane, per-lane spacing and gaps, queues (motor
  vehicles only, in the approach zones) and dimension summaries. All of these are split by direction and by group.

##### Road model (data-derived)
* Axis u = (0.352, −0.936), heading −69° in the level frame. R = 0.993, from 160 moving tracks.
* **A** (+axis): moves left→right as seen from the sensor (toward −y) and away from the sensor.
* **B**: moves right→left as seen from the sensor and toward it.
* There is one statistical lane per direction: B1 has d ∈ [−4.13, 0.70] m and A1 has d ∈ [1.35, 5.18] m.
  Low static points at d≈0.6–1 m between them suggest a divider.
* The counting line is at s0 = −6.5 m. The observation zone is s ∈ [−12, 12] m.
* The bins s≈−1.5 and s<−12 were excluded from the counting line. In them, box centres stall and box length shrinks
  by about 30%, which points to an occlusion shadow. Traversal speeds through that band are smooth, so it is not a
  real slowdown.

##### Gate / entry–exit
* **Gate zone: unavailable.** No static structure covers more than 21% of the carriageway width. Only 1 of 165
  directional tracks stops. Speed profiles are smooth in both directions.
* **Entry/exit: unconfirmed.** The gate side along s cannot be established from the data. The sensor is beside the
  road at s = −7.1 m, but that does not fix which end the gate is at.
* `counts_entry_exit.csv` reports A/B only, with status "unconfirmed". Setting `direction_mapping.gate_side` in the
  site config would turn it into Entry/Exit, using the rule toward the gate = EXIT.

##### Counts (HEURISTIC categories, 300 s, 17:35–17:40 IST)
| Group | Category | A | B | Total |
|---|---|---|---|---|
| Motor | Two-wheeler | 24 | 80 | 104 |
| Motor | Car | 1 | 7 | 8 |
| Motor | SUV/MUV, LCV, Bus, Truck | 0 | 0 | 0 |
| Motor | Other-motor | 0 | 3 | 3 |
| Motor | Subtotal | 25 | 90 | 115 |
| Non-motorized | Bicycle | 1 | 6 | 7 |
| Non-motorized | Pedestrian | 3 | 7 | 10 |
| Non-motorized | Subtotal | 4 | 13 | 17 |
| Unknown | Uncertain | 3 | 21 | 24 |
| All | Total | 32 | 124 | 156 |

* No crossing chains were merged from fragments.
* 6 A/B chains did not cross the line: they started after it or ended before it.
* 13 uncertain and 2 stationary confirmed tracks were not counted.

##### Analytics (key numbers)
* Motor-vehicle flow: A 300 veh/h, B 1081 veh/h.
* Median reliable zone speed: motor A 6.9 m/s and B 6.5 m/s (≈24 km/h); non-motorized ≈1.2–1.3 m/s.
  163 of 163 zone-speed tracks pass the reliability rule (filter speed agrees with displacement/time).
* Median motor-vehicle headway at the line: A 10.3 s, B 2.4 s.
* 0 queue events: nobody stopped in the approach zones.
* Charts: outputs/visualizations/13_{direction_counts, category_distribution, volume_over_time, speed_distribution,
  headway_spacing, density_over_time, queue, trajectories_counted}.png. I inspected all of them.

##### Limitations
* Classes are size+speed heuristics with no ground truth. No accuracy is claimed and count accuracy is not quantified.
* Size cannot separate bicycles from motorcycles. Two-wheeler-sized objects at 11–18 km/h are Uncertain (24 events).
  Faster ones are Two-wheeler, which may include some fast bicycles.
* LiDAR boxes are lower bounds. Cars seen end-on are only Car (low confidence) through a width rule. One large
  6.8 m vehicle is a Truck by rule but may be a bus, and it did not cross the line.
* The lanes are statistical. Each direction is ~4 m wide and two-wheelers ride abreast in it, so per-lane headway and
  spacing include side-by-side pairs: minimum headway is 0.07 s and some gaps are negative. **A6 should require
  longitudinal following (lateral offset < ~0.8 m) before treating a pair as tailgating.**
* The road is modelled as a straight axis. B tracks fan out laterally near s<−5, close to the sensor.
* A/B ↔ entry/exit remains unconfirmed.

##### Next improvements
* A manual or photo-assisted `gate_side` in the site config, to enable the entry/exit tables.
* A small manual ground-truth count from a video or point-cloud replay, to quantify count and class accuracy.
* Lateral-overlap-aware leader/follower pairing for headway and spacing.


### `agents/agent_reports/A5_completion.md`

#### A5 — Traffic Analytics Engineer: completion report (T10–T13, phases 10–13)

All four phases ran on the final A4 tracks after T09 was COMPLETED (tracks written 2026-12-13 12:48 IST).
All phases are COMPLETED with all validation checks passing. Tests: `python -m pytest tests -q`, 98 passed
(A5 tests are in test_road.py, test_classify.py, test_counting.py and test_analytics.py, using synthetic
tracks from tests/a5_synth.py).

##### Implemented (own files only)
* `lidartg/road.py` + `scripts/11_direction_classification.py`. The road axis comes from the weighted doubled-angle
  mode of the net displacement of moving confirmed tracks. Lanes come from a GMM/BIC fit of per-track median lateral offset.
  The counting line is placed at the centre of the coverage plateau, where coverage means consecutive observations
  bracket the bin. Bins with anomalous dwell are excluded. Direction rules: ≥2 consecutive observed positions, minimum
  displacement and duration, a reversal check, a motion-consistency check and a lateral-motion check. Stationary tracks
  are detected. Unconfirmed tracks are never A/B. Gate-evidence analysis covers static structure across the road
  (from the background range model), per-track stop locations and segment traversal speeds. Outputs include zones
  with `source`, and `entry_exit`.
* `lidartg/classify.py` + `scripts/12_vehicle_classification.py` + `configs/classification.yaml`. Each track uses the
  p90 of its dimensions over good frames, where a good frame is not truncated, has ≥30 points and is ≤45 m away.
  Ordered size rules are combined with speed rules for two-wheeler- and pedestrian-sized objects (from the site
  config hints). The `group` column is motor_vehicle / non_motorized / unknown, and A4's `group_hint` is recorded
  alongside it. Everything is heuristic.
* `lidartg/counting.py` + `scripts/13_vehicle_counting.py` + `configs/counting.yaml`. Fragments are linked in
  space-time. Each chain is counted at most once, at its first crossing in its own direction, using a smoothed
  s(t). The crossing time is interpolated from per-object timestamps. Duplicate events are suppressed. wall_time is
  in IST, from frame_meta. Tables are grouped by road-user group, with by-group and entry/exit tables alongside.
* `lidartg/analytics.py` + `scripts/13b_traffic_analytics.py`. Covers volume (30 s and 1 min), zone speeds with a
  reliability flag, density per frame, headways by direction and by lane, per-lane spacing and gaps, queues (motor
  vehicles only, in the approach zones) and dimension summaries. All of these are split by direction and by group.

##### Road model (data-derived)
* Axis u = (0.352, −0.936), heading −69° in the level frame. R = 0.993, from 160 moving tracks.
* **A** (+axis): moves left→right as seen from the sensor (toward −y) and away from the sensor.
* **B**: moves right→left as seen from the sensor and toward it.
* There is one statistical lane per direction: B1 has d ∈ [−4.13, 0.70] m and A1 has d ∈ [1.35, 5.18] m.
  Low static points at d≈0.6–1 m between them suggest a divider.
* The counting line is at s0 = −6.5 m. The observation zone is s ∈ [−12, 12] m.
* The bins s≈−1.5 and s<−12 were excluded from the counting line. In them, box centres stall and box length shrinks
  by about 30%, which points to an occlusion shadow. Traversal speeds through that band are smooth, so it is not a
  real slowdown.

##### Gate / entry–exit
* **Gate zone: unavailable.** No static structure covers more than 21% of the carriageway width. Only 1 of 165
  directional tracks stops. Speed profiles are smooth in both directions.
* **Entry/exit: unconfirmed.** The gate side along s cannot be established from the data. The sensor is beside the
  road at s = −7.1 m, but that does not fix which end the gate is at.
* `counts_entry_exit.csv` reports A/B only, with status "unconfirmed". Setting `direction_mapping.gate_side` in the
  site config would turn it into Entry/Exit, using the rule toward the gate = EXIT.

##### Counts (HEURISTIC categories, 300 s, 17:35–17:40 IST)
| Group | Category | A | B | Total |
|---|---|---|---|---|
| Motor | Two-wheeler | 24 | 80 | 104 |
| Motor | Car | 1 | 7 | 8 |
| Motor | SUV/MUV, LCV, Bus, Truck | 0 | 0 | 0 |
| Motor | Other-motor | 0 | 3 | 3 |
| Motor | Subtotal | 25 | 90 | 115 |
| Non-motorized | Bicycle | 1 | 6 | 7 |
| Non-motorized | Pedestrian | 3 | 7 | 10 |
| Non-motorized | Subtotal | 4 | 13 | 17 |
| Unknown | Uncertain | 3 | 21 | 24 |
| All | Total | 32 | 124 | 156 |

* No crossing chains were merged from fragments.
* 6 A/B chains did not cross the line: they started after it or ended before it.
* 13 uncertain and 2 stationary confirmed tracks were not counted.

##### Analytics (key numbers)
* Motor-vehicle flow: A 300 veh/h, B 1081 veh/h.
* Median reliable zone speed: motor A 6.9 m/s and B 6.5 m/s (≈24 km/h); non-motorized ≈1.2–1.3 m/s.
  163 of 163 zone-speed tracks pass the reliability rule (filter speed agrees with displacement/time).
* Median motor-vehicle headway at the line: A 10.3 s, B 2.4 s.
* 0 queue events: nobody stopped in the approach zones.
* Charts: outputs/visualizations/13_{direction_counts, category_distribution, volume_over_time, speed_distribution,
  headway_spacing, density_over_time, queue, trajectories_counted}.png. I inspected all of them.

##### Limitations
* Classes are size+speed heuristics with no ground truth. No accuracy is claimed and count accuracy is not quantified.
* Size cannot separate bicycles from motorcycles. Two-wheeler-sized objects at 11–18 km/h are Uncertain (24 events).
  Faster ones are Two-wheeler, which may include some fast bicycles.
* LiDAR boxes are lower bounds. Cars seen end-on are only Car (low confidence) through a width rule. One large
  6.8 m vehicle is a Truck by rule but may be a bus, and it did not cross the line.
* The lanes are statistical. Each direction is ~4 m wide and two-wheelers ride abreast in it, so per-lane headway and
  spacing include side-by-side pairs: minimum headway is 0.07 s and some gaps are negative. **A6 should require
  longitudinal following (lateral offset < ~0.8 m) before treating a pair as tailgating.**
* The road is modelled as a straight axis. B tracks fan out laterally near s<−5, close to the sensor.
* A/B ↔ entry/exit remains unconfirmed.

##### Next improvements
* A manual or photo-assisted `gate_side` in the site config, to enable the entry/exit tables.
* A small manual ground-truth count from a video or point-cloud replay, to quantify count and class accuracy.
* Lateral-overlap-aware leader/follower pairing for headway and spacing.


### `agents/agent_reports/A6_2026-12-13T125627_A6_completion.md`

#### A6 completion report: T14 headway and tailgating analysis (PRELIMINARY)

##### Implemented
* `lidartg/tailgating.py`: road model and coordinates (s, d), direction-signed progress p = σs.
  * Robust per-track length: p80 of the along-road box extent, using only detected and non-truncated states. It is clamped to classification-aware bounds, because LiDAR lengths are lower bounds.
  * Lane assignment with flicker suppression and lane-change detection.
  * Interpolation of every track onto a common 0.1 s grid from per-object timestamps.
  * Nearest vehicle ahead in the same direction and lane, **within a lateral tolerance of 0.8 m** (configurable).
  * Measurements: front-to-front distance, bumper gap (f2f − L_lead), relative speed, time gap, instantaneous headway and TTC (gated).
  * Occlusion overlap from the sensor's bearings; traffic-state tag (moving, queued or gate_zone); configuration tag (in_line, staggered, side_by_side or overlap).
  * Front-point counting-line crossings and time headway from consecutive crossings. A pair counts as following only if the lateral offset is ≤ tol and the bumper gap is > 0.
  * Sustained-event flagging and crossing-only candidates (confidence capped).
* `scripts/14_tailgating_analysis.py`:
  * Site scope from `configs/site_gate5.yaml`: motor vehicles only, queue and gate exclusion, min follower speed 3 m/s.
  * Entry/exit labels come from `road_model.json` `entry_exit` (currently UNCONFIRMED, so results are reported as Direction A/B).
  * Side-by-side pairs are reported separately; "motor vehicle behind a bicycle" is reported as context only.
  * Sensitivity analysis, 8 real `t.check`s, dashboard stat `tailgating`, 4 plots and a report.
* `configs/tailgating.yaml`: measurement parameters are kept separate from event thresholds.
* `tests/test_tailgating.py`: 21 tests.
  * Known gap and event; large gap; short overlap is never flagged; queue.
  * Per-object timestamp alignment; direction B; closing scenario and TTC; lane change; lane flicker; three vehicles.
  * Length bounds; crossings and headway; coasting; occlusion.
  * Side-by-side skipping; staggered and overlap handling; queued and gate-zone tagging; entry/exit labels; lateral-skip reporting.
  * An end-to-end script run on synthetic inputs with a sandboxed status file.
* The full suite passes: 99 tests.

##### Executed on real data (final A4/A5 outputs; phase 14 COMPLETED, all 8 checks passed)
* 122 motor vehicles analysed (A: 28, B: 94). Directional confirmed tracks by group: 122 motor, 26 unknown, 17 non-motorised. The non-motor and unknown tracks are excluded.
* 134 following pairs: 70 tracked simultaneously and 112 from consecutive counting-line crossings.
* 101 ahead/behind combinations were excluded as not following and are listed in `excluded_side_by_side.csv`: 94 by lateral offset > 0.8 m, 7 by negative gap.
* Time headway at the counting line (front point), n = 112:
  * median 3.82 s, p10 1.14 s, min 0.59 s; 7 % are < 1 s and 23 % are < 2 s.
  * Median per direction: A 12.1 s, B 3.3 s.
* Simultaneous moving samples: median bumper gap 8.3 m, median f2f 10.3 m, median time gap 1.28 s.
* **14 sustained events**, all in direction B:
  * time gap < 1.0 s for ≥ 1.0 s, follower ≥ 3 m/s, moving, both tracks confirmed.
  * 10 in_line and 4 staggered.
  * Severity: 3 critical, 8 high, 5 moderate.
  * Medians: time gap 0.64 s, gap 4.8 m, duration 1.8 s, follower speed 7.1 m/s, confidence 0.66.
* 2 crossing-only candidates, which are not verified.
* 1 context pair of a motor vehicle behind a bicycle.

##### Sensitivity
* Leader length shifts the gap 1:1, about 0.077 s per 0.5 m at the median speed. Event counts for length changes of −0.5, 0, +0.5, +1.0 and +1.5 m are 13, 14, 16, 18 and 19. Since lengths are lower bounds, the true count is likely ≥ 14.
* Time-gap threshold × minimum duration gives 3 to 52 events (see `sensitivity.json` and `14_sensitivity.png`).
* Using per-object time instead of frame time: median |Δgap| is about 0.06 m and p95 about 0.15 m.
* Gap definitions: observed rear edge vs robust length differs by a median 0.03 m; the centre-based definition differs by 0.18 m.
* Occlusion: 8 % of samples are occluded, with a median |Δgap| of 0.09 m vs 0.03 m when clear.
* Tracking jitter: about 0.05 m (std).
* Constant-speed inferred gap vs directly measured gap: median difference of about 0.18 m; the follower speed coefficient of variation is about 0.19.

##### Limitations / caveats
* PRELIMINARY: there is no ground truth and the classes are heuristic.
* Entry/exit is unconfirmed, because no gate evidence was found in the data.
* There is no gate zone (A5: unavailable), so gate-zone exclusion is inactive. The queue rule is speed-based (< 2 m/s). A5's queue_events.csv is empty and has no track ids, so it was not used.
* The observation zone is about 24 m. At about 6.5 m/s (two-wheelers) this is just enough to verify a 1 s gap for 1 s: 39 pairs were seen together for ≥ 1 s. Faster vehicles would not be verifiable.
* Tracker speed is unreliable in the first state of a track. This inflates the time gap at pair start, which is conservative.
* The lateral tolerance (0.8 m) and the staggered rule strongly affect two-wheeler results. Both are configurable.
* A bicycle or pedestrian between two motor vehicles is ignored when pairing.
* Fragment chains: A5 reports none. If chains appear, pairs within the same chain should be excluded; this is not implemented.

##### Next improvements
* Use A5 chain membership to drop self-pairs from fragmented tracks.
* Use per-track speed only after filter convergence.
* Manually confirm the gate side or entry direction to enable entry/exit labels and gate-zone exclusion.


### `agents/agent_reports/A6_completion.md`

#### A6 completion report: T14 headway and tailgating analysis (PRELIMINARY)

##### Implemented
* `lidartg/tailgating.py`: road model and coordinates (s, d), direction-signed progress p = σs.
  * Robust per-track length: p80 of the along-road box extent, using only detected and non-truncated states. It is clamped to classification-aware bounds, because LiDAR lengths are lower bounds.
  * Lane assignment with flicker suppression and lane-change detection.
  * Interpolation of every track onto a common 0.1 s grid from per-object timestamps.
  * Nearest vehicle ahead in the same direction and lane, **within a lateral tolerance of 0.8 m** (configurable).
  * Measurements: front-to-front distance, bumper gap (f2f − L_lead), relative speed, time gap, instantaneous headway and TTC (gated).
  * Occlusion overlap from the sensor's bearings; traffic-state tag (moving, queued or gate_zone); configuration tag (in_line, staggered, side_by_side or overlap).
  * Front-point counting-line crossings and time headway from consecutive crossings. A pair counts as following only if the lateral offset is ≤ tol and the bumper gap is > 0.
  * Sustained-event flagging and crossing-only candidates (confidence capped).
* `scripts/14_tailgating_analysis.py`:
  * Site scope from `configs/site_gate5.yaml`: motor vehicles only, queue and gate exclusion, min follower speed 3 m/s.
  * Entry/exit labels come from `road_model.json` `entry_exit` (currently UNCONFIRMED, so results are reported as Direction A/B).
  * Side-by-side pairs are reported separately; "motor vehicle behind a bicycle" is reported as context only.
  * Sensitivity analysis, 8 real `t.check`s, dashboard stat `tailgating`, 4 plots and a report.
* `configs/tailgating.yaml`: measurement parameters are kept separate from event thresholds.
* `tests/test_tailgating.py`: 21 tests.
  * Known gap and event; large gap; short overlap is never flagged; queue.
  * Per-object timestamp alignment; direction B; closing scenario and TTC; lane change; lane flicker; three vehicles.
  * Length bounds; crossings and headway; coasting; occlusion.
  * Side-by-side skipping; staggered and overlap handling; queued and gate-zone tagging; entry/exit labels; lateral-skip reporting.
  * An end-to-end script run on synthetic inputs with a sandboxed status file.
* The full suite passes: 99 tests.

##### Executed on real data (final A4/A5 outputs; phase 14 COMPLETED, all 8 checks passed)
* 122 motor vehicles analysed (A: 28, B: 94). Directional confirmed tracks by group: 122 motor, 26 unknown, 17 non-motorised. The non-motor and unknown tracks are excluded.
* 134 following pairs: 70 tracked simultaneously and 112 from consecutive counting-line crossings.
* 101 ahead/behind combinations were excluded as not following and are listed in `excluded_side_by_side.csv`: 94 by lateral offset > 0.8 m, 7 by negative gap.
* Time headway at the counting line (front point), n = 112:
  * median 3.82 s, p10 1.14 s, min 0.59 s; 7 % are < 1 s and 23 % are < 2 s.
  * Median per direction: A 12.1 s, B 3.3 s.
* Simultaneous moving samples: median bumper gap 8.3 m, median f2f 10.3 m, median time gap 1.28 s.
* **14 sustained events**, all in direction B:
  * time gap < 1.0 s for ≥ 1.0 s, follower ≥ 3 m/s, moving, both tracks confirmed.
  * 10 in_line and 4 staggered.
  * Severity: 3 critical, 8 high, 5 moderate.
  * Medians: time gap 0.64 s, gap 4.8 m, duration 1.8 s, follower speed 7.1 m/s, confidence 0.66.
* 2 crossing-only candidates, which are not verified.
* 1 context pair of a motor vehicle behind a bicycle.

##### Sensitivity
* Leader length shifts the gap 1:1, about 0.077 s per 0.5 m at the median speed. Event counts for length changes of −0.5, 0, +0.5, +1.0 and +1.5 m are 13, 14, 16, 18 and 19. Since lengths are lower bounds, the true count is likely ≥ 14.
* Time-gap threshold × minimum duration gives 3 to 52 events (see `sensitivity.json` and `14_sensitivity.png`).
* Using per-object time instead of frame time: median |Δgap| is about 0.06 m and p95 about 0.15 m.
* Gap definitions: observed rear edge vs robust length differs by a median 0.03 m; the centre-based definition differs by 0.18 m.
* Occlusion: 8 % of samples are occluded, with a median |Δgap| of 0.09 m vs 0.03 m when clear.
* Tracking jitter: about 0.05 m (std).
* Constant-speed inferred gap vs directly measured gap: median difference of about 0.18 m; the follower speed coefficient of variation is about 0.19.

##### Limitations / caveats
* PRELIMINARY: there is no ground truth and the classes are heuristic.
* Entry/exit is unconfirmed, because no gate evidence was found in the data.
* There is no gate zone (A5: unavailable), so gate-zone exclusion is inactive. The queue rule is speed-based (< 2 m/s). A5's queue_events.csv is empty and has no track ids, so it was not used.
* The observation zone is about 24 m. At about 6.5 m/s (two-wheelers) this is just enough to verify a 1 s gap for 1 s: 39 pairs were seen together for ≥ 1 s. Faster vehicles would not be verifiable.
* Tracker speed is unreliable in the first state of a track. This inflates the time gap at pair start, which is conservative.
* The lateral tolerance (0.8 m) and the staggered rule strongly affect two-wheeler results. Both are configurable.
* A bicycle or pedestrian between two motor vehicles is ignored when pairing.
* Fragment chains: A5 reports none. If chains appear, pairs within the same chain should be excluded; this is not implemented.

##### Next improvements
* Use A5 chain membership to drop self-pairs from fragmented tracks.
* Use per-track speed only after filter convergence.
* Manually confirm the gate side or entry direction to enable entry/exit labels and gate-zone exclusion.


### `agents/agent_reports/A7_2026-12-13T125811_A7_completion.md`

#### A7 — Visualization & Reporting Engineer: completion report

##### Tasks
| task | status | outputs |
|---|---|---|
| T17 visualization tools | COMPLETED | `scripts/view_frames.py`, `lidartg/report_viz.py`, `outputs/visualizations/17_tracking_animation.gif`, `outputs/visualizations/views/` (00–09 + manifest.json) |
| T15 validation & manual count verification (phase 15) | COMPLETED (14/14 checks pass) | `scripts/16_validate.py`, `outputs/reports/16_validation_report.md/.json`, `data/processed/manual_counts.json`, `outputs/visualizations/views/manual/` |
| T16 final report (phase 16) | COMPLETED | `scripts/15_generate_report.py`, `lidartg/report.py`, `outputs/reports/FINAL_REPORT.md/.html` |

Config: `configs/report_viz.yaml` (all view, validation and manual-interval settings). Tests: `tests/test_report.py` (9 tests; full suite passes).

##### What was implemented
* **view_frames.py**: Open3D `VisualizerWithKeyCallback` viewer (N/P or arrows step, SPACE play/pause, 1 raw, 2 ground-removed,
  3 detections, 4 tracks + trails, 5 moving points, C height/intensity colour, [ ] step size). Labels (timestamp, track ID,
  category, direction, speed, gaps) go to the console. `--render` uses the same `build_scene()` code path offscreen and adds a
  matplotlib side panel with the labels (tested; e.g. `views/view_frames_741.png`).
* **report_viz.py**: level transform (ground_calibration.json; provisional/sensor fallback is labelled), missing-tolerant
  `Outputs` loader, BEV rendering with boxes / IDs / category / direction / speed / road axis / lanes / counting line /
  leader–follower gaps (A6 gaps when given per frame, else visual-only gaps between consecutive motor vehicles), GIF/MP4
  animation, per-pixel temporal-median background model ("moving points"), occupancy heatmap, contact sheets, time-space
  projection. `python -m lidartg.report_viz --views --animation` renders spec views 1–9 (raw, preprocessed*, ground-removed*,
  detections, tracking, counting, size, direction, tailgating) as BEV + Open3D PNGs. *Views 2/3 are visualization
  re-implementations (voxel/SOR; height threshold) — pipeline preprocessing/segmentation are A2's.
* **16_validate.py**: decoded-point plausibility, A2 ground calibration summary, ground removal vs moving points inside
  detection boxes (A2's `segment_ground` applied to 80 sampled frames), box-vs-point residuals, detection consistency,
  ID stability / fragmentation candidates, road axis vs trajectories, direction sanity, duplicate counting, size plausibility,
  headway reference-point consistency, manual-vs-automatic comparison. Every section degrades to "not available" + reason.
* **15_generate_report.py**: assembles FINAL_REPORT.md/.html (images base64-embedded) purely from output files: summary,
  site section (Gate No. 5 config, entry/exit status from `road_model.json`, site photo flagged as context only), dataset,
  sensor, data quality, methodology excerpts from upstream reports, counts by road-user group × direction (motor_vehicle /
  non_motorized / unknown kept separate) with entry/exit status, category tables, traffic analytics, queue analysis,
  tailgating (preliminary), validation incl. manual verification, figures, limitations, recommendations, reproduction
  commands, task table and all agent completion reports (appendix).

##### Validation results (16_validation_report)
* 14/14 checks pass: usable frames 2999/3001; 10 Hz timestamps; ground removal labels 0.4 % of moving points inside detection
  boxes as ground; median 100 % of non-ground footprint points inside boxes (length residual median 0.10 m, p90 0.28 m);
  det-to-track residual median 0.09 m; road axis vs trajectories median 1.5° (165 tracks); direction vs displacement 1.000;
  no track counted twice; crossing speed p95 8.5 m/s; 0 % implausible sizes; headway reference points consistent
  (gap = front-to-front − leader length; time gap = gap / follower speed); in-line pairs never overlap (negative gaps occur
  only for staggered pairs, 5.3 % of all samples).
* ID stability: 33 fragmentation candidates (track ends and another starts ≤ 1.5 s / ≤ 4 m + v·dt later) — reported, not a check.

##### Manual verification (counting line s0 = −6.5 m, 4 × 30 s, intervals fixed before automated counts existed)
Method: time-space diagrams (time vs s) of background-subtracted moving points per direction lane band, no automated boxes;
ambiguous cases checked on zoomed BEV contact sheets and a connected-component size check. Group from streak speed/size
(≥ 5 m/s or car-sized → motor; < 3 m/s → non-motorized; 3–5 m/s → unknown). Read blind to `crossing_events.csv`
(only the whole-capture cumulative plot had been seen).

| interval | dir | manual | auto | matched (±1.5 s) | manual crossings missed by auto (s) |
|---|---|---|---|---|---|
| I1 20–50 s | A / B | 2 / 13 | 2 / 13 | 2 / 13 | – |
| I2 95–125 s | A / B | 2 / 8 | 2 / 7 | 2 / 7 | B 125.0 (window edge; auto at 125.08) |
| I3 170–200 s | A / B | 5 / 17 | 2 / 14 | 2 / 14 | A 178.2, 189.1 (car), 190.2; B 174.7 (pair merged), 185.4 (car), 187.0 |
| I4 245–275 s | A / B | 4 / 10 | 2 / 9 | 2 / 9 | A 245.2 (edge; auto 244.0), 256.9; B 253.8 (pair; uncertain) |

Totals (verified intervals only): manual 61 (5 uncertain → range 56–61), automatic 51, matched 51, **0 automatic crossings
without a manual counterpart**; count accuracy 83.6 % (1 − |auto − manual| / manual); 2 of the 10 misses are window-edge
effects. By group (manual / auto): motor 45/37, non-motorized 5/5, unknown 11/9. Typical misses: two road users travelling
side by side merged into one track, and 2 cars not counted. No dataset-wide precision/recall is claimed.

##### Limitations
* Single annotator reading point-cloud images (no video); group labels are speed/size judgments; side-by-side pairs could
  occasionally be one occluded vehicle (flagged uncertain).
* Entry/exit mapping is still **unconfirmed** in `road_model.json` (gate side not identified in the data), so the report shows
  Direction A/B with "mapping unconfirmed".
* view_frames interactive mode could not be tested here (no display); the shared offscreen path is tested.
* Visual-only gaps in BEV plots (when A6 gaps are not per frame) are centre-to-centre minus half lengths, labelled "[viz]".

##### Next improvements
* Re-run `python scripts/16_validate.py --prepare-manual` and re-read counts if A5 moves the counting line (the script flags a
  line mismatch as a failed check).
* More intervals / a second annotator; synchronized video for true ground truth.


### `agents/agent_reports/A7_completion.md`

#### A7 — Visualization & Reporting Engineer: completion report

##### Tasks
| task | status | outputs |
|---|---|---|
| T17 visualization tools | COMPLETED | `scripts/view_frames.py`, `lidartg/report_viz.py`, `outputs/visualizations/17_tracking_animation.gif`, `outputs/visualizations/views/` (00–09 + manifest.json) |
| T15 validation & manual count verification (phase 15) | COMPLETED (14/14 checks pass) | `scripts/16_validate.py`, `outputs/reports/16_validation_report.md/.json`, `data/processed/manual_counts.json`, `outputs/visualizations/views/manual/` |
| T16 final report (phase 16) | COMPLETED | `scripts/15_generate_report.py`, `lidartg/report.py`, `outputs/reports/FINAL_REPORT.md/.html` |

Config: `configs/report_viz.yaml` (all view, validation and manual-interval settings). Tests: `tests/test_report.py` (9 tests; full suite passes).

##### What was implemented
* **view_frames.py**: Open3D `VisualizerWithKeyCallback` viewer (N/P or arrows step, SPACE play/pause, 1 raw, 2 ground-removed,
  3 detections, 4 tracks + trails, 5 moving points, C height/intensity colour, [ ] step size). Labels (timestamp, track ID,
  category, direction, speed, gaps) go to the console. `--render` uses the same `build_scene()` code path offscreen and adds a
  matplotlib side panel with the labels (tested; e.g. `views/view_frames_741.png`).
* **report_viz.py**: level transform (ground_calibration.json; provisional/sensor fallback is labelled), missing-tolerant
  `Outputs` loader, BEV rendering with boxes / IDs / category / direction / speed / road axis / lanes / counting line /
  leader–follower gaps (A6 gaps when given per frame, else visual-only gaps between consecutive motor vehicles), GIF/MP4
  animation, per-pixel temporal-median background model ("moving points"), occupancy heatmap, contact sheets, time-space
  projection. `python -m lidartg.report_viz --views --animation` renders spec views 1–9 (raw, preprocessed*, ground-removed*,
  detections, tracking, counting, size, direction, tailgating) as BEV + Open3D PNGs. *Views 2/3 are visualization
  re-implementations (voxel/SOR; height threshold) — pipeline preprocessing/segmentation are A2's.
* **16_validate.py**: decoded-point plausibility, A2 ground calibration summary, ground removal vs moving points inside
  detection boxes (A2's `segment_ground` applied to 80 sampled frames), box-vs-point residuals, detection consistency,
  ID stability / fragmentation candidates, road axis vs trajectories, direction sanity, duplicate counting, size plausibility,
  headway reference-point consistency, manual-vs-automatic comparison. Every section degrades to "not available" + reason.
* **15_generate_report.py**: assembles FINAL_REPORT.md/.html (images base64-embedded) purely from output files: summary,
  site section (Gate No. 5 config, entry/exit status from `road_model.json`, site photo flagged as context only), dataset,
  sensor, data quality, methodology excerpts from upstream reports, counts by road-user group × direction (motor_vehicle /
  non_motorized / unknown kept separate) with entry/exit status, category tables, traffic analytics, queue analysis,
  tailgating (preliminary), validation incl. manual verification, figures, limitations, recommendations, reproduction
  commands, task table and all agent completion reports (appendix).

##### Validation results (16_validation_report)
* 14/14 checks pass: usable frames 2999/3001; 10 Hz timestamps; ground removal labels 0.4 % of moving points inside detection
  boxes as ground; median 100 % of non-ground footprint points inside boxes (length residual median 0.10 m, p90 0.28 m);
  det-to-track residual median 0.09 m; road axis vs trajectories median 1.5° (165 tracks); direction vs displacement 1.000;
  no track counted twice; crossing speed p95 8.5 m/s; 0 % implausible sizes; headway reference points consistent
  (gap = front-to-front − leader length; time gap = gap / follower speed); in-line pairs never overlap (negative gaps occur
  only for staggered pairs, 5.3 % of all samples).
* ID stability: 33 fragmentation candidates (track ends and another starts ≤ 1.5 s / ≤ 4 m + v·dt later) — reported, not a check.

##### Manual verification (counting line s0 = −6.5 m, 4 × 30 s, intervals fixed before automated counts existed)
Method: time-space diagrams (time vs s) of background-subtracted moving points per direction lane band, no automated boxes;
ambiguous cases checked on zoomed BEV contact sheets and a connected-component size check. Group from streak speed/size
(≥ 5 m/s or car-sized → motor; < 3 m/s → non-motorized; 3–5 m/s → unknown). Read blind to `crossing_events.csv`
(only the whole-capture cumulative plot had been seen).

| interval | dir | manual | auto | matched (±1.5 s) | manual crossings missed by auto (s) |
|---|---|---|---|---|---|
| I1 20–50 s | A / B | 2 / 13 | 2 / 13 | 2 / 13 | – |
| I2 95–125 s | A / B | 2 / 8 | 2 / 7 | 2 / 7 | B 125.0 (window edge; auto at 125.08) |
| I3 170–200 s | A / B | 5 / 17 | 2 / 14 | 2 / 14 | A 178.2, 189.1 (car), 190.2; B 174.7 (pair merged), 185.4 (car), 187.0 |
| I4 245–275 s | A / B | 4 / 10 | 2 / 9 | 2 / 9 | A 245.2 (edge; auto 244.0), 256.9; B 253.8 (pair; uncertain) |

Totals (verified intervals only): manual 61 (5 uncertain → range 56–61), automatic 51, matched 51, **0 automatic crossings
without a manual counterpart**; count accuracy 83.6 % (1 − |auto − manual| / manual); 2 of the 10 misses are window-edge
effects. By group (manual / auto): motor 45/37, non-motorized 5/5, unknown 11/9. Typical misses: two road users travelling
side by side merged into one track, and 2 cars not counted. No dataset-wide precision/recall is claimed.

##### Limitations
* Single annotator reading point-cloud images (no video); group labels are speed/size judgments; side-by-side pairs could
  occasionally be one occluded vehicle (flagged uncertain).
* Entry/exit mapping is still **unconfirmed** in `road_model.json` (gate side not identified in the data), so the report shows
  Direction A/B with "mapping unconfirmed".
* view_frames interactive mode could not be tested here (no display); the shared offscreen path is tested.
* Visual-only gaps in BEV plots (when A6 gaps are not per frame) are centre-to-centre minus half lengths, labelled "[viz]".

##### Next improvements
* Re-run `python scripts/16_validate.py --prepare-manual` and re-read counts if A5 moves the counting line (the script flags a
  line mismatch as a failed check).
* More intervals / a second annotator; synchronized video for true ground truth.

