# A3 completion report — 3D Object Detection Engineer (T08a, T08 / phase 8)

## T08a — detector survey (`outputs/reports/09_detector_survey.md`)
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

## T08 — detection (`scripts/09_detect_objects.py`, `lidartg/detect.py`, `lidartg/background.py`,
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

## Limitations / failure modes
* Dimensions are visible-extent lower bounds. For example, two-wheeler length median is 1.6 m
  against a real ~1.8–2 m.
* Objects within ~0.5 m of each other merge (riders side by side). Vehicles can split where glass or
  dark paint gives no return.
* Pedestrian vs. two-wheeler is a size heuristic only and overlaps. A4/A5 should use speed from
  tracks to separate walkers (~1.5 m/s) from riders.
* A vehicle stationary for more than ~30 % of the capture would be absorbed into the p70 background.
* Few points beyond ~20 m; far objects are low-score fragments.
* Small per-frame rolling-shutter skew inside an object is ignored (`t` = mean point time).

## Notes for other agents
* A4 (tracking): detections are mostly small and fast-changing. Use `t` (not frame time) and treat
  `truncated` dims as unreliable.
* A5 (classes): the size-only classes are preliminary; combining them with track speed and the
  p90 dims over a track is recommended.
