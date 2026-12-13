# A6 completion report: T14 headway and tailgating analysis (PRELIMINARY)

## Implemented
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

## Executed on real data (final A4/A5 outputs; phase 14 COMPLETED, all 8 checks passed)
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

## Sensitivity
* Leader length shifts the gap 1:1, about 0.077 s per 0.5 m at the median speed. Event counts for length changes of −0.5, 0, +0.5, +1.0 and +1.5 m are 13, 14, 16, 18 and 19. Since lengths are lower bounds, the true count is likely ≥ 14.
* Time-gap threshold × minimum duration gives 3 to 52 events (see `sensitivity.json` and `14_sensitivity.png`).
* Using per-object time instead of frame time: median |Δgap| is about 0.06 m and p95 about 0.15 m.
* Gap definitions: observed rear edge vs robust length differs by a median 0.03 m; the centre-based definition differs by 0.18 m.
* Occlusion: 8 % of samples are occluded, with a median |Δgap| of 0.09 m vs 0.03 m when clear.
* Tracking jitter: about 0.05 m (std).
* Constant-speed inferred gap vs directly measured gap: median difference of about 0.18 m; the follower speed coefficient of variation is about 0.19.

## Limitations / caveats
* PRELIMINARY: there is no ground truth and the classes are heuristic.
* Entry/exit is unconfirmed, because no gate evidence was found in the data.
* There is no gate zone (A5: unavailable), so gate-zone exclusion is inactive. The queue rule is speed-based (< 2 m/s). A5's queue_events.csv is empty and has no track ids, so it was not used.
* The observation zone is about 24 m. At about 6.5 m/s (two-wheelers) this is just enough to verify a 1 s gap for 1 s: 39 pairs were seen together for ≥ 1 s. Faster vehicles would not be verifiable.
* Tracker speed is unreliable in the first state of a track. This inflates the time gap at pair start, which is conservative.
* The lateral tolerance (0.8 m) and the staggered rule strongly affect two-wheeler results. Both are configurable.
* A bicycle or pedestrian between two motor vehicles is ignored when pairing.
* Fragment chains: A5 reports none. If chains appear, pairs within the same chain should be excluded; this is not implemented.

## Next improvements
* Use A5 chain membership to drop self-pairs from fragmented tracks.
* Use per-track speed only after filter convergence.
* Manually confirm the gate side or entry direction to enable entry/exit labels and gate-zone exclusion.
