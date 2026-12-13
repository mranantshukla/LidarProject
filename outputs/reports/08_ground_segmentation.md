# Phase 7 - Ground calibration and segmentation (08_ground_segmentation.py)

## Ground plane (primary contract: data/processed/ground_calibration.json)

* method: per-pixel temporal median range over every 10-th usable frame (300 frames) -> static background cloud; IMU-gated RANSAC plane; area-balanced refinement (RANSAC+LSQ plane on 1.0 m cell median heights, 3 iterations). inlier_rmse_m = RMSE of background ground-band points with |residual| < 0.1 m.
* height **2.633 m**, pitch **20.62 deg** (nose-down), roll **1.04 deg**
* DIFOP IMU pitch 20.49 deg -> difference +0.13 deg
* inlier RMSE 3.5 cm, inlier fraction 0.960
* plain RANSAC on the background cloud (dominated by dense 0-7 m returns): pitch 21.43, roll 0.73, height 2.687 m

### Per-frame spread (40 single frames over 300 s)

| quantity | mean | std | min | max |
|---|---|---|---|---|
| bal_pitch | 20.570 | 0.0913 | 20.406 | 21.004 |
| bal_roll | 1.029 | 0.0357 | 0.863 | 1.087 |
| bal_height | 2.628 | 0.0086 | 2.606 | 2.659 |
| ransac_pitch | 21.363 | 0.1114 | 21.185 | 21.895 |
| ransac_roll | 0.744 | 0.0323 | 0.601 | 0.807 |
| ransac_height | 2.684 | 0.0049 | 2.674 | 2.706 |

## Is the ground a single plane?

* max |median residual| over 12 range bins: 4.4 cm -> single plane adequate (<= 5 cm bias): **True**
* RMS of ground-band residuals: plane 4.5 cm, grid 2.4 cm
* ground-height grid: `data/processed/ground_height_grid.npz` (819 observed 0.5 m cells, z p1/p50/p99 = -0.088/0.005/0.109 m). Lookup: `lidartg.ground.GroundGrid.load().lookup(x, y)` (level frame) -> local ground height; nearest-cell extrapolation up to 10.0 m, plane (0) beyond.

| range bin (m) | n | plane median (m) | plane p5..p95 | grid median | grid robust sigma |
|---|---|---|---|---|---|
| 0-2 | 1565 | -0.044 | -0.065..-0.023 | -0.004 | 0.007 |
| 2-4 | 5746 | -0.019 | -0.083..+0.018 | -0.001 | 0.006 |
| 4-6 | 3355 | +0.019 | -0.074..+0.039 | +0.000 | 0.004 |
| 6-8 | 1865 | +0.022 | -0.048..+0.041 | +0.000 | 0.003 |
| 8-10 | 1114 | +0.004 | -0.061..+0.037 | -0.000 | 0.004 |
| 10-12 | 839 | -0.017 | -0.069..+0.125 | +0.000 | 0.008 |
| 12-14 | 493 | -0.001 | -0.060..+0.158 | +0.001 | 0.014 |
| 14-16 | 313 | +0.010 | -0.080..+0.225 | +0.000 | 0.038 |
| 16-18 | 142 | -0.007 | -0.108..+0.203 | -0.019 | 0.060 |
| 18-20 | 89 | -0.010 | -0.123..+0.216 | -0.051 | 0.064 |
| 20-22 | 34 | -0.025 | -0.147..+0.169 | -0.053 | 0.052 |
| 22-24 | 22 | +0.004 | -0.180..+0.214 | +0.012 | 0.172 |

## Segmentation

* height above local ground h = z - grid(x,y); ground if -0.5 m <= h <= thr(r), thr(r) = min(0.120 + 0.0053 r, 0.35) m
* derived from residual sigma(r) = 0.0001 + 0.00131 r (robust sigma of background ground points wrt grid per range bin), k = 4.0, clipped to the configured min/max (min keeps a margin for frame-to-frame range noise and grid interpolation; max keeps vehicle bumpers/undercarriage > 0.35 m as non-ground).
* background ground recall 0.9978; static structures > 0.5 m labelled ground: 0.0000
* 2999 usable frames: median ground fraction 0.643 (p5 0.591, p95 0.664); median non-ground points/frame 8403 of 23528
* foreground pixels (range < background - 0.5 m) labelled ground: median fraction 0.037 per frame (wheels/shadows near the ground and range noise)
* per-frame counts: `data/processed/ground_seg_per_frame.csv`

## Checks

* [PASS] IMU pitch agreement: plane pitch 20.62 deg vs DIFOP IMU 20.49 deg (|diff| 0.13)
* [PASS] ground inlier RMSE: 3.5 cm (|res|<0.1 m)
* [PASS] ground inlier fraction: 0.960 of ground-band points within 0.1 m; cells 0.832
* [PASS] per-frame pitch stability: std 0.091 deg over 40 frames
* [PASS] per-frame height stability: std 0.86 cm over 40 frames
* [PASS] background ground recall: 0.9978 of background points within +-0.25 m of the plane labelled ground
* [PASS] static structures above 0.5 m labelled non-ground: 0.0000 of 7577 background points with z>0.5 m labelled ground
* [PASS] all usable frames segmented: 2999/2999
* [PASS] ground fraction plausible: median ground fraction 0.643 (p5 0.591, p95 0.664)

## Visualisations

* `outputs\visualizations\08_ground_background_bev_grid.png`
* `outputs\visualizations\08_ground_residuals_vs_range.png`
* `outputs\visualizations\08_ground_perframe_fit.png`
* `outputs\visualizations\08_ground_seg_timeseries.png`
* `outputs\visualizations\08_ground_seg_bev_empty_f0564.png`
* `outputs\visualizations\08_ground_seg_o3d_empty_f0564.png`
* `outputs\visualizations\08_ground_seg_bev_busy_f1461.png`
* `outputs\visualizations\08_ground_seg_o3d_busy_f1461.png`
* `outputs\visualizations\08_ground_seg_bev_typical_vehicle_f0163.png`
* `outputs\visualizations\08_ground_seg_o3d_typical_vehicle_f0163.png`

## Notes / limitations

* The ground is only observed to ~20-25 m (grazing incidence); beyond the grid's extrapolation band the plane (z = 0) is used.
* Single-frame plain RANSAC is biased towards the dense near field (pitch ~21.4 deg); the area-balanced fit weights every 1 m cell equally and agrees with the IMU.
