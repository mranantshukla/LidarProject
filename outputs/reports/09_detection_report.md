# Phase 8 — 3D object detection report

Detector: classical static-sensor pipeline (per-pixel background range model → foreground → level frame via A2's ground calibration → pixel-grid + XY connected components → min-area oriented boxes → heuristic size classes). Why not a pretrained network: see `09_detector_survey.md`.

**All classes are heuristic** (`cls_source=heuristic_size`) and computed from the *visible* extent of each object; dimensions are lower bounds. No ground truth exists, so no accuracy is claimed.

## Numbers

* frames processed: 2999 (all usable frames)
* detections: 8894; frames with ≥1 detection: 2842 (94.8%)
* detections/frame: mean 2.97, median 3, max 9
* truncated fraction: 33.6%
* frames with ≥100 foreground points: 2488, of which 100.0% have a detection
* static-hotspot fraction (detections in 1 m cells occupied in >20 % of frames): 0.00%
* runtime: 8 s

## By heuristic class (visible dimensions, p10 / p50 / p90)

| class | n | truncated | l [m] | w [m] | h [m] | points | min range [m] |
|---|---|---|---|---|---|---|---|
| two_wheeler | 4239 | 20% | 1.28 / 1.61 / 1.85 | 0.38 / 0.54 / 0.64 | 1.35 / 1.49 / 1.59 | 40 / 170 / 539 | 3.40 / 6.54 / 13.71 |
| pedestrian | 4022 | 44% | 0.46 / 0.79 / 1.12 | 0.20 / 0.41 / 0.63 | 1.24 / 1.43 / 1.64 | 13 / 39 / 242 | 3.73 / 11.11 / 22.60 |
| unknown | 383 | 62% | 0.30 / 1.15 / 3.02 | 0.11 / 0.36 / 1.56 | 0.65 / 0.88 / 1.56 | 13 / 54 / 805 | 3.39 / 5.83 / 14.30 |
| car | 194 | 35% | 2.37 / 3.34 / 3.93 | 1.27 / 1.57 / 1.84 | 1.45 / 1.56 / 1.66 | 91 / 592 / 2185 | 3.38 / 6.25 / 12.29 |
| large_vehicle | 56 | 100% | 2.19 / 5.41 / 6.77 | 0.99 / 2.23 / 2.43 | 2.55 / 2.66 / 2.69 | 42 / 1622 / 6786 | 2.92 / 4.30 / 14.89 |

## Visualisations

* `outputs/visualizations/09_bev_representative.png` — 6 representative frames (BEV, labels)
* `outputs/visualizations/09_frame_<frame>_o3d.png` — Open3D renders with 3D boxes (blue = foreground points; red car, orange large vehicle, cyan two-wheeler, green pedestrian, grey unknown)
* `outputs/visualizations/09_bev_montage.png` — 16 frames spread over the 300 s
* `outputs/visualizations/09_detection_sanity.png` — detections/frame, positions, dims

## Known failure modes

* Dimensions are visible-extent lower bounds (only near sides seen); `truncated` marks objects at the grid/FOV edge or behind a nearer above-ground surface.
* Objects closer than ~0.5 m to each other (riders side by side, pedestrian beside a bike) merge into one cluster; a vehicle can split when large parts return nothing (glass, dark paint).
* Vehicles stationary for more than ~30 % of the sequence would be absorbed into the background (p70 background); the static-hotspot check above found no 1 m cell occupied in >20 % of frames, but long queues / parked vehicles would break this.
* Heuristic classes overlap: a walking pedestrian seen at an angle may be labelled two_wheeler and vice versa; car vs. large_vehicle uses visible length/height only.
* Few points beyond ~25 m (ground visible only to ~15 m, hedge/wall behind the road), so far objects are small fragments with low scores.
* Per-point timestamps: an object's points span a few ms of the 95.7 ms readout; `t` is their mean.

## Validation checks

See the phase-8 checks in project_status.json (all listed in the script `validate()`).