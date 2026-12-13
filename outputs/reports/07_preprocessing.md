# Phase 6 - Point-cloud preprocessing (07_preprocess.py)

Pipeline (`lidartg.preprocess.preprocess_frame`, config `configs/preprocessing.yaml: preprocess`):

1. **invalid removal**: no-return pixels, non-finite, range outside [0.3, 200.0] m
2. **ROI (level frame)**: x [-3.0, 32.0], y [-50.0, 20.0], height above local ground [-0.5, 4.5] m - covers both lanes to ~45 m along the preliminary road axis (06 report) and removes the tree canopy (> 4.5 m) and below-ground returns
3. **statistical outlier removal**: k=8, std_ratio=3.0, range-adaptive (k-NN distance divided by range, because the E1R's angular spacing grows linearly with range)
4. **radius outlier removal**: >= 2 neighbours within 0.25 + 0.02 x range m
5. **voxel downsampling**: 0.08 m centroid voxels (intensity and height averaged)

Why these values: the static-scene range noise is ~1 cm (<= 6 cm beyond 20 m) and the decoded data has virtually no isolated spikes, so the outlier filters are deliberately mild; they mainly remove isolated vegetation/edge returns. The voxel (8 cm) is well below the vehicle-dimension tolerance and mainly thins the very dense near field (1-2 cm spacing at < 3 m). Detection can also run on the un-downsampled output (`voxel_m: 0`).

## Per-stage point counts (all usable frames)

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

## Vehicle dimensions before/after (representative frames)

* length: median change -0.2 cm, p90 |change| 11.9 cm
* width: median change -0.2 cm, p90 |change| 9.3 cm
* h95: median change -0.3 cm, p90 |change| 4.5 cm
* clusters compared: 39

## Saved processed clouds (representative frames only)

`data/processed/preprocessed_pcd/f<frame>.pcd` (binary PCD, level frame, fields x y z intensity height_above_ground) + `manifest.json`. All other frames are processed on the fly by `preprocess_frame` (no 3000-file copy).

## Checks

* [PASS] all usable frames preprocessed: 2999/2999
* [PASS] stage counts monotonically non-increasing: raw>=valid>=roi>=sor>=ror>=voxel
* [PASS] object (vehicle) points retained by outlier filters >= 97 %: 0.9835 of 1934132 foreground object points kept (static: 0.9926)
* [PASS] processed PCDs saved for representative frames: 22 files
* [PASS] vehicle cluster dimensions preserved (p90 |change| <= 0.15 m): p90 |dL|=0.119, |dW|=0.093, |dH95|=0.045 m over 39 clusters

## Visualisations

* `outputs\visualizations\07_preprocess_before_after_bev_empty_f0315.png`
* `outputs\visualizations\07_preprocess_o3d_before_empty_f0315.png`
* `outputs\visualizations\07_preprocess_o3d_after_empty_f0315.png`
* `outputs\visualizations\07_preprocess_before_after_bev_multiple_vehicles_f0095.png`
* `outputs\visualizations\07_preprocess_o3d_before_multiple_vehicles_f0095.png`
* `outputs\visualizations\07_preprocess_o3d_after_multiple_vehicles_f0095.png`
* `outputs\visualizations\07_preprocess_before_after_bev_large_vehicle_f1445.png`
* `outputs\visualizations\07_preprocess_o3d_before_large_vehicle_f1445.png`
* `outputs\visualizations\07_preprocess_o3d_after_large_vehicle_f1445.png`
* `outputs\visualizations\07_preprocess_stage_counts.png`
