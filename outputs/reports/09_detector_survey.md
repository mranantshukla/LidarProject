# T08a — Detector survey: pretrained deep 3D detectors vs. a classical static-sensor pipeline

Author: A3 (3D Object Detection Engineer). Time-boxed (~20 min) evidence-based check. **No deep model was
run, so no model results are reported.**

## 1. Can OpenPCDet / PointPillars / SECOND / CenterPoint run here?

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

## 2. Domain fit (the decisive argument)

| Aspect | KITTI / nuScenes training data | This capture (RoboSense E1R) |
|---|---|---|
| Sensor type | spinning mechanical LiDAR, 360° (nuScenes) / front 90° crop (KITTI) | solid-state **flash** LiDAR, fixed 144 × 192 pixel grid, ±70° az × ±44° el |
| Mount | on a car roof, ~1.73 m (KITTI) / ~1.84 m (nuScenes), horizontal | **static roadside pole, 2.63 m, pitched 20.6° down** (A2 calibration) |
| Angular resolution | HDL-64: ~0.08° az × 0.4° el; 32-beam nuScenes: ~0.33° × 1.33° | ~0.73° az × 0.61° el (≈1.3 cm/m) → at 20 m one pixel ≈ 0.25 m |
| Points per object | dense near the car; hundreds of points on a car at 20 m (HDL-64) | measured here (untruncated detections, median): car ~470 pts at 5–10 m, ~96 at 10–15 m, ~41 at 15–20 m; two-wheeler ~59 at 10–15 m, ~18 at 20–30 m. Ground visible only to ~15 m, so almost all detections are within 20 m |
| Intensity | KITTI reflectance 0–1, calibrated per beam | 0–255, median ~10 (different scale/statistics) |
| Viewpoint | side/rear views from road level | top-down-oblique views (roofs visible), objects seen from above |
| Object mix | cars dominate; few two-wheelers | this scene is dominated by **two-wheelers and pedestrians** (see 09_detection_report.md) |

A pretrained model would at minimum need the points transformed into a **level frame** with the
z-origin shifted to KITTI's sensor height (the model's anchors and z-ranges assume a horizontal sensor
~1.7 m above the road), an intensity rescaling, and point-cloud-range cropping. Even then the point
density/pattern and viewpoint differ strongly from training data; out-of-domain degradation for
LiDAR detectors under sensor/mount changes is well documented, and a fine-tune is impossible without
labels (none exist for this capture).

## 3. Decision

**Primary detector: classical static-sensor pipeline** (`lidartg/detect.py`,
`scripts/09_detect_objects.py`). Because the flash LiDAR's pixel directions are fixed and the sensor is
static, a per-pixel background range model removes the road, hedge, trees and poles in one step, and
everything moving (vehicles, two-wheelers, pedestrians) becomes foreground with no training data. It
runs at ~10 ms/frame on the CPU, so all 2999 usable frames are processed. Boxes are fitted in A2's
level frame; classes are heuristic (`cls_source=heuristic_size`).

Blocker for the deep path (documented, not attempted): OpenPCDet needs a source build of CUDA ops on
Windows/Python 3.13 (nvcc 12.2 vs torch cu126, plus torch-scatter/mmcv source builds for alternatives),
manually downloaded checkpoints, and changes to the shared environment. The expected benefit is low
because of the domain gap. If a deep detector is wanted later, the best path is to export the level
frame clouds (A2's KITTI-bin export) on a Linux machine with a matching CUDA toolchain, run
PointPillars/CenterPoint zero-shot, and compare against these classical detections as weak labels.
