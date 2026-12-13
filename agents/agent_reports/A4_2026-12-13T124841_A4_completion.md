# A4 (Tracking Engineer): T09 completion report

## Implemented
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

## Results on the real data (8894 detections, 2999 frames)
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

## ID stability (heuristic; there is no ground truth)
* **Mid-FOV starts and ends:** 4 tracks start more than 4 m inside the coverage area and none end there.
* **Fragment pairs:** 8 cases where a track ends and a new one starts ≤ 1.5 s later within 4 m of the extrapolated position. That was 11 with an 8-frame coast; I raised it to 12 frames.
* **Duplicate pairs:** 13 pairs of confirmed tracks stay < 1.5 m apart for ≥ 5 frames. These are either side-by-side two-wheelers or pedestrians, or a split detection; the data cannot tell which.
* **Mixed class votes:** 6 confirmed tracks have ≥ 3 pedestrian votes and ≥ 3 car/large_vehicle votes. All are moving at 2.5–7 m/s and are heavily truncated, so this looks like size-class flicker on partial boxes, but I have not verified that.
* **Speed outlier removed:** with tentative_max_misses = 2, one 1-hit track jumped 9 m in 0.3 s and produced a spurious 24 m/s track. Setting it to 1 removed that.

## Limitations
* There is no ground truth, so the ID-switch counts are heuristic.
* The tracker uses a single CV model.
* Size compensation assumes the hidden part of the object faces away from the sensor, and it depends on the detector's yaw.
* `group_hint` is size-only. A5 should assign the final group using speed.
* Row `state` is the online state. Select tracks with `tracks_summary.confirmed`.
* Detector splits and merges carry through into the tracks.

## Notes for other agents
* `tests/test_tailgating.py::test_script_end_to_end_synthetic` (owned by A6) currently fails with `KeyError: 'Column not found: observed'`. My tests pass.
