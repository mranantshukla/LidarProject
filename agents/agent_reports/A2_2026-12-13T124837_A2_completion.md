# A2 (Point-Cloud Processing Engineer): completion report

Site: Gate No. 5, IIT Roorkee. Tasks T07, T05, T06 and T04 are all COMPLETED. Phases 4, 5, 6 and 7 are COMPLETED, and every validation check passed. `pytest tests` reports 94 passed.

## T07: Ground calibration and segmentation (`scripts/08_ground_segmentation.py`, `lidartg/ground.py`)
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

## T05: Data quality and representative frames (`scripts/06_analyze_frames.py`)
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

## T06: Preprocessing (`scripts/07_preprocess.py`, `lidartg/preprocess.py`)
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

## T04: Exports (`scripts/05_generate_frames.py`)
* 320 frames were exported to PCD, PLY and KITTI .bin, all in the level frame: the 22 representative frames plus a 30 s window.
* The window is t = 172.7–202.7 s, chosen because it has the most vehicle-like clusters.
* PCD and PLY files carry intensity, t_offset and pixel fields.
* Total size is about 436 MB.
* Re-reading the files reproduces the source exactly. Open3D reads them.
* `--all` exports every usable frame (about 4 GB). This is documented in `data/pointclouds/README.md`.

## Limitations and notes for other agents
* The ground is observed only to about 20 m. Beyond that the plane is used.
* Vehicle-like clusters need at least 30 points, so far-lane vehicles beyond about 15 m usually fall below the threshold. Detection (A3) should use range-adaptive minimum point counts.
* ROR also removes some sparse returns beyond about 30 m. For distant or small road users (two-wheelers, pedestrians), detect on the output of the valid + ROI stages, or turn ROR off.
* Single-frame vehicle boxes are partial because of self-occlusion and occlusion between lanes. Use statistics over each track.
* Tree canopy overhangs the far lane near (8.5, 0) in level-frame metres. Use p95 height rather than the maximum.
* Several A3–A6 tests may depend on synthetic data. I did not modify any shared modules.
