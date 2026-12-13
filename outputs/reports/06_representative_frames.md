# Phase 5 - Data quality and representative frames (06_analyze_frames.py)

## Data quality (all usable frames)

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

## Representative frames (selected from evidence)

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
| 95 | multiple_vehicles | 9.5 | 23251 | 1340 | 3 | 0 | 0 | 2.5 | 1.6 | 1.8 |
| 1296 | multiple_vehicles | 129.6 | 23316 | 1378 | 4 | 0 | 1 | 1.8 | 1.6 | 1.7 |
| 1587 | multiple_vehicles | 158.7 | 23406 | 1287 | 5 | 0 | 0 | 1.7 | 1.5 | 3.5 |
| 2898 | multiple_vehicles | 289.8 | 23362 | 1372 | 4 | 0 | 1 | 1.9 | 1.5 | 3.5 |
| 1445 | large_vehicle | 144.5 | 23658 | 2448 | 3 | 1 | 0 | 6.9 | 2.5 | 2.8 |
| 1475 | large_vehicle | 147.5 | 23434 | 1859 | 1 | 1 | 1 | 2.1 | 2.4 | 4.0 |
| 440 | entering_leaving_fov | 44.0 | 23523 | 1163 | 2 | 0 | 1 | 2.0 | 1.5 | 3.4 |
| 759 | entering_leaving_fov | 75.9 | 23534 | 1011 | 2 | 0 | 1 | 1.7 | 1.3 | 3.8 |
| 1864 | entering_leaving_fov | 186.4 | 23239 | 2594 | 2 | 0 | 1 | 1.9 | 1.5 | 1.2 |
| 2631 | entering_leaving_fov | 263.1 | 23382 | 2768 | 1 | 0 | 1 | 4.0 | 1.6 | 3.0 |
| 161 | near_field_vehicle | 16.1 | 23419 | 1461 | 3 | 0 | 0 | 1.9 | 1.4 | 2.3 |
| 975 | near_field_vehicle | 97.5 | 23416 | 1331 | 1 | 0 | 0 | 3.9 | 1.4 | 2.6 |
| 1895 | near_field_vehicle | 189.5 | 23490 | 1638 | 4 | 0 | 1 | 3.4 | 1.6 | 3.9 |
| 2751 | near_field_vehicle | 275.1 | 23391 | 1124 | 3 | 0 | 0 | 1.7 | 1.6 | 2.3 |

Frame ids: `[315, 905, 2033, 2261, 688, 1066, 2165, 2938, 95, 1296, 1587, 2898, 1445, 1475, 440, 759, 1864, 2631, 161, 975, 1895, 2751]`

## Preliminary road geometry (level frame) - input for A5

* method: frame-to-frame nearest-centroid displacements of vehicle-like foreground clusters (heuristic, preliminary); axis = doubled-angle mean of displacement directions
* motion vectors: 2567; axis unit [0.351, -0.936] = **-69.5 deg** from +x (towards +y); direction concentration 0.97 (1 = all parallel)
* fraction of displacements along +axis: 0.27; median apparent centroid speed 5.9 m/s (centroid motion includes visibility changes - preliminary)
* lateral offset d of +axis movers: {'median': 7.0780121206163455, 'p10': 6.191073859223878, 'p90': 7.759320694185354}; of -axis movers: {'median': 3.3377931781634183, 'p10': 2.52029962880329, 'p90': 4.067294408194096}
* moving-vehicle band (p2-p98 along axis, p5-p95 lateral): s in [-4.3, 13.5] m, d in [2.4, 7.5] m
* object-occupancy along-axis extent (all / -axis lane / +axis lane): [-7.0, 23.0] / [-5.0, 20.0] / [-7.0, 40.0] m (lane split at d = 5.21 m); object points accumulated over 300 s in 0.5 m cells; extent = s-range of 1 m bins holding >= 0.5 % of the peak bin (includes distant vehicles too sparse to form vehicle-like clusters)

## Observations (from viewing the renders)

* Static scene is very stable: median per-pixel range noise 0.7 cm (1.5 cm at 10-20 m, ~4-6 cm beyond 20 m); ~23.5k points/frame with < 1 % variation; 2,982 pixels never return (lens-circle corners of the 144x192 grid and open sky at the top rows).
* Ground is observed only to ~15-20 m; a hedge/tree line (2-5 m high) runs diagonally from about (x=8, y=12) to (x=24, y=-20) (level frame) and its canopy overhangs the far lane around (x~8.5, y~0): sparse vegetation points there merge with vehicle clusters (we use p95 height, not max).
* The traffic is in two lanes close to the sensor (centroids mostly at x = 1-15 m). Object occupancy forms two parallel streaks at about -69.5 deg from +x; the far-lane streak continues to ~40 m along the axis (towards -y), where vehicles are too sparse (< 30 points) to form 'vehicle-like' clusters - detection thresholds must be range-adaptive (A3).
* Opposite motion per lane: near-lane (d ~ 3.3 m) clusters move along -axis (towards +y / sensor-left), far-lane (d ~ 7.1 m) clusters along +axis. Most displacement vectors are near-lane (-axis) movers.
* Typical car clusters look 1.7-4 m long, 0.5-1.7 m wide and ~1.4-1.6 m high: the sensor sees mainly the near side/roof, and near-lane vehicles occlude far-lane vehicles (visible as shadows in the BEVs) - box dimensions from single frames are partial; use per-track robust statistics (A3/A4/A5).
* Only one large vehicle (about 6.7 x 2.4 x 2.6 m, bus/truck-like) passes in the near field, at t ~ 143-148 s (frames ~1431-1475); frames 1445/1475 show it fully visible and leaving the FOV.
* Near-field vehicles (< 3 m) occlude large parts of the scene (f95, f1296, f1864) and the two static near-field objects at ~1-3 m cast permanent shadows; frames are otherwise complete (2999/3001 usable).

## Checks

* [PASS] all usable frames analysed: 2999/2999
* [PASS] points per frame consistent with decode (~23.5k): median 23528
* [PASS] road direction evidence: 2567 frame-to-frame centroid displacements
* [PASS] 15-30 representative frames selected: 22 frames
* [PASS] all categories represented: ['empty', 'entering_leaving_fov', 'large_vehicle', 'multiple_vehicles', 'near_field_vehicle', 'single_vehicle']

## Outputs

* `outputs\visualizations\06_quality_timeseries.png`
* `outputs\visualizations\06_quality_pixel_rates.png`
* `outputs\visualizations\06_quality_range_intensity_hist.png`
* `outputs\visualizations\06_quality_occupancy_road.png`
* `outputs\visualizations\06_representative\overview.png`
* `outputs/visualizations/06_representative/f<frame>_<category>_bev.png|_o3d.png` per representative frame
* `data/processed/frame_analysis.csv` per-frame statistics, `data/processed/frame_clusters.csv` vehicle-like clusters per frame, `data/processed/background_range_median.npy` per-pixel background range (m, 0 = unstable)
