# Phase 9 — Multi-object tracking report (A4)

## Method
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

## Results
| quantity | value |
|---|---|
| detections (kept / raw) | 8894 / 8894 |
| frames processed | 2999 |
| tracks total (incl. tentative) | 193 |
| confirmed tracks | 180 (moving, disp > 5 m: 168; stationary: 12) |
| detections in confirmed tracks | 99.8 % |
| coasted state rows | 311 of 9205 |
| median speed of moving tracks (median / p10 / p90 / max) | 6.0 / 2.8 / 8.1 / 10.8 m/s |
| confirmed track duration median / p90 | 3.8 / 8.7 s |
| confirmed-track states > 45 m/s | 0.00 % |
| runtime | 7.25 s |

## ID stability (heuristic, no ground truth)
* Observed region = closed occupancy grid of all detection centres; a start/end deeper than
  4.0 m inside it is "mid-FOV" (vehicles should enter/leave at the region edge).
* Mid-FOV starts: **4** (2.2 % of confirmed);
  mid-FOV ends: **0** (0.0 %). These include genuine
  cases (parked / stopping vehicles, objects emerging from occlusion shadows) as well as fragmentation.
* Fragment pairs (track ends, another starts ≤ gap s later within the extrapolated-position radius):
  **8** — an upper-bound-style estimate of ID switches/fragmentations.
* Duplicate pairs (two confirmed tracks < 1.5 m apart for ≥ 5 frames, e.g. a split detection):
  **13**.

Figures: `outputs/visualizations/10_trajectories.png`, `10_track_stats.png`, `10_frames_with_ids.png`,
`10_track_timeline.png`.

## Gate 5 site additions (mixed traffic)
* All size-only classes are tracked (no class filter). Detections in confirmed tracks by class:
  two_wheeler: 4237/4239, pedestrian: 4015/4022, unknown: 378/383, car: 194/194, large_vehicle: 56/56.
* Class-aware gating / process noise keyed by the track's dominant size-only class (`class_params` in
  configs/tracking.yaml; speed caps kept loose because a fast "pedestrian" may be a rider).
* Pedestrian/vehicle separation: a track whose votes are clearly pedestrian never takes a non-truncated
  car/large_vehicle detection and vice versa (`class_gate`); size compensation also keeps small boxes
  away from vehicle tracks.
* Stop-and-go / queues: confirmed tracks slower than 0.5 m/s coast up to
  30 frames (otherwise 12).
  Confirmed-track state rows below that speed: 613.
* `tracks_summary.csv` has `cls_votes` (JSON, per-frame size-only class counts) and `group_hint`
  (size-only, heuristic; threshold 0.6 of votes). Confirmed tracks by hint: {'motor_vehicle': 100, 'unknown': 57, 'non_motorized': 23}.
  Per hint: motor_vehicle: 100 tracks, median speed 6.3 m/s, non_motorized: 23 tracks, median speed 1.3 m/s, unknown: 57 tracks, median speed 6.1 m/s.
  **A5 assigns the final group with speed/behaviour** (slow "two_wheeler" may be a bicycle, fast
  "pedestrian" may be a rider).

## Limitations
* No ground truth: ID-switch counts are heuristic.
* Single CV model; strongly accelerating/turning vehicles rely on process noise (σa = 3.0 m/s²).
* Size compensation assumes the hidden part of a vehicle lies away from the sensor along the box axes; it
  cannot fix boxes truncated at the FOV edge on the far side, and the detector's yaw (±π/2 ambiguity)
  defines the axes.
* Detector over-/under-segmentation (one vehicle split in two, or two merged) propagates into tracks.
