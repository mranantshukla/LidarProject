# Phase 14 — Headway & tailgating analysis (PRELIMINARY)

> PRELIMINARY, motor vehicles only (pedestrians/bicycles excluded; queued and gate-zone pairs measured but never flagged; entry/exit unconfirmed/unconfirmed): no ground truth; ground visible only to ~10-15 m, observation zone ~24 m along the road -> vehicles are visible ~3.6 s and pairs are rarely seen together (39 pairs simultaneously tracked >= 1.0 s). Lengths are LiDAR lower bounds (gaps = upper bounds). Crossing-only low time gaps are candidates, not verified events.

## Method

* **Road coordinates**: `s = (p - origin)·axis`, `d = (p - origin)·lateral` from `road_model.json`; direction-signed progress `p = σ s`, `v = σ v_s` (σ = +1 for A, −1 for B) so that *ahead* = larger `p`.
* **Vehicle length**: p80 of the along-road box extent `l|cosΔψ| + w|sinΔψ|` over detected, non-truncated states, then clamped to class bounds from `configs/tailgating.yaml` (heuristic classes from A5). The LiDAR only sees the sensor-facing sides, so measured lengths are **lower bounds**; raising a length to the class minimum is recorded as `raised_to_class_min`.
* **Front reference point**: `observed_edge` — box centre + half the observed along-road extent in the direction of travel. Front-to-front distance `f2f = front_lead − front_follow` (= space headway).
* **Bumper gap** = `f2f − L_lead` (orientation correction: extent projected on the road axis; the leader's rear bumper lies `L_lead` behind its front). Because `L_lead` is a lower bound, the gap is an **upper bound** (errors make following look safer, not worse). Alternatives (observed rear edge, centre-based) are in the sensitivity section.
* **Timing**: each track state carries its own acquisition time (frame readout 95.7 ms). All tracks are interpolated (no extrapolation, gaps ≤ 0.35 s) onto a common 0.1 s grid before pairing.
* **Pairing**: at every grid time, the nearest vehicle ahead in the same direction and lane (lanes from lateral offset, flickers < 0.5 s suppressed, lane changes reported).
* **Time headway**: difference of the crossing times of the counting line `s0` by the FRONT point of both vehicles (consecutive crossings in the same direction & lane). This does not require the vehicles to be visible simultaneously. Inferred gap / time gap at the line assume constant speed.
* **Time gap** = bumper gap / follower speed; **TTC** = gap / closing speed only when closing speed > 0.5 m/s and both states detected & non-truncated.
* **Events** (thresholds separate from measurements): time gap < 1.0 s sustained ≥ 1.0 s (≥ 8 grid samples), follower ≥ 3.0 m/s, both tracks confirmed, ≥ 60% of samples with both vehicles detected. Severity by median time gap: {'critical': 0.5, 'high': 0.7, 'moderate': 1.0}. Confidence = observed fraction × (1−½·occluded fraction) × (1−½·truncated fraction) × continuity × length quality. Pairs never tracked together long enough but with a low crossing-inferred time gap are listed only as **candidates** (confidence capped at 0.4).

## Site scope (Gate No. 5, IIT Roorkee)

* **Motor vehicles only** (`group == motor_vehicle` in A5's vehicle_classes.csv; heuristic classes). Directional confirmed tracks by group: {'motor_vehicle': 122, 'unknown': 26, 'non_motorized': 17}. Pedestrians, bicycles and Uncertain tracks are excluded from pairs, headway and tailgating statistics. A motor vehicle close behind a bicycle is listed separately as context only (1 pairs, `context_motor_behind_bicycle.csv`). Note: a bicycle/pedestrian between two motor vehicles is ignored when pairing, so the 'leader' is the nearest MOTOR vehicle ahead.
* **Traffic state per sample**: `gate_zone` if either vehicle is in the gate zone (unavailable (no gate zone in road_model or site config) -> gate-zone exclusion inactive); `queued` if either vehicle is slower than 2.0 m/s (site `queue.slow_speed_mps`) or inside an A5 queue interval (0 tracks); else `moving`. Headway and bumper distance are reported for ALL motor-vehicle pairs with this tag; states ['queued', 'gate_zone'] are never flagged. Follower must be ≥ 3.0 m/s to be flagged.
* **Same lane / staggered two-wheelers**: A5 provides one wide lane per direction, so a vehicle ahead is the leader only if it is in the same lane AND within ±0.8 m laterally; vehicles further to the side are skipped (parallel riding) and the follower pairs with the nearest vehicle ahead within tolerance. Pairs with lateral offset > 0.5 m are tagged `staggered`; longitudinally overlapping pairs (gap < 0) are `side_by_side` (offset) or `overlap` (in line, i.e. measurement error) and are never flagged. Staggered policy: `tag` (flagged but tagged, confidence ×0.7). The same lateral rule is used for consecutive counting-line crossings.
* **Entry/exit**: user rule *toward gate = EXIT*; mapping from road_model.json `entry_exit`: A: Direction A (entry/exit mapping unconfirmed); B: Direction B (entry/exit mapping unconfirmed). Data-derived direction descriptions: A: A: left -> right as seen from the sensor (toward -y), while moving away from the sensor; heading -69 deg in level XY; B: B: right -> left as seen from the sensor (toward +y), while approaching the sensor; heading +111 deg in level XY

* **Excluded (not following, reported separately)**: 101 ahead/behind combinations — following only if leader ahead, bumper gap > 0 and lateral offset <= 0.8 m; others listed in excluded_side_by_side.csv. Counts by source × direction: {'A': {'crossing_lateral_offset': 10, 'crossing_negative_gap': 0, 'simultaneous_lateral_offset': 9, 'simultaneous_negative_gap_overlap': 0, 'simultaneous_negative_gap_side_by_side': 0}, 'B': {'crossing_lateral_offset': 32, 'crossing_negative_gap': 1, 'simultaneous_lateral_offset': 43, 'simultaneous_negative_gap_overlap': 3, 'simultaneous_negative_gap_side_by_side': 3}}. A5's per-lane headways include such side-by-side pairs (min 0.07 s, negative gaps); the headways here do not.

### Per direction

| direction | vehicles | sim. pairs | seq. pairs (moving / queued+gate) | median headway s | median gap m | events | candidates |
|---|---|---|---|---|---|---|---|
| Direction A (entry/exit mapping unconfirmed) | 28 | 10 | 23 (23 / 0) | 12.05 | 9.03 | 0 | 0 |
| Direction B (entry/exit mapping unconfirmed) | 94 | 64 | 89 (89 / 0) | 3.26 | 8.07 | 14 | 2 |

## Results

* Vehicles analysed: **122** (Direction B (entry/exit mapping unconfirmed): 94, Direction A (entry/exit mapping unconfirmed): 28); lane changes detected: 0; length sources: {'measured': 113, 'raised_to_class_min': 9}
* Pairs: **134** (70 simultaneously tracked, 112 consecutive counting-line crossings; 118 front crossings)
* Time headway (counting line): n=112, median 3.82 s, p10 1.14 s, p90 14.55 s, min 0.59 s; 7% < 1 s, 23% < 2 s
* Simultaneous `gap_m`: n=844 samples, median 8.29 m, p10 3.51, p90 15.26, min 1.33
* Simultaneous `f2f_m`: n=844 samples, median 10.29 m, p10 5.29, p90 17.38, min 3.24
* Simultaneous `time_gap_s`: n=844 samples, median 1.28 s, p10 0.55, p90 2.65, min 0.23
* Simultaneous `rel_speed_mps`: n=844 samples, median 0.42 m/s, p10 -1.51, p90 1.93, min -5.16
* **Sustained events: 14**; crossing-only candidates: 2

In-line events: 10; staggered (laterally offset 0.5–0.8 m): 4.

| start (IST) | lead→follow | dir | lane | config | dur s | min/mean gap m | median time gap s | headway s | rel v m/s | conf | severity |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-10-13T17:35:00.207+05:30 | 2→4 | B | B1 | staggered (0.69 m) | 1.8 | 2.7/2.9 | 0.53 | 0.81 | -0.2 | 0.64 | high |
| 2026-10-13T17:35:38.807+05:30 | 21→22 | B | B1 | staggered (0.58 m) | 1.2 | 3.7/4.7 | 0.62 | 0.86 | +1.9 | 0.64 | high |
| 2026-10-13T17:36:13.208+05:30 | 46→47 | B | B1 | staggered (0.69 m) | 1.5 | 2.6/3.2 | 0.47 | 0.81 | +0.7 | 0.36 | critical |
| 2026-10-13T17:37:07.209+05:30 | 71→72 | B | B1 | in_line (0.41 m) | 1.8 | 5.5/6.3 | 0.87 | 1.14 | +0.6 | 0.75 | moderate |
| 2026-10-13T17:37:18.009+05:30 | 75→76 | B | B1 | in_line (0.40 m) | 1.9 | 3.9/6.2 | 0.73 | 1.01 | +2.6 | 0.92 | moderate |
| 2026-10-13T17:37:29.109+05:30 | 89→91 | B | B1 | staggered (0.72 m) | 1.1 | 2.8/3.2 | 0.55 | 0.86 | +0.3 | 0.17 | high |
| 2026-10-13T17:37:30.009+05:30 | 89→92 | B | B1 | in_line (0.16 m) | 2.7 | 2.8/4.0 | 0.63 | 0.95 | +0.9 | 0.94 | high |
| 2026-10-13T17:38:14.510+05:30 | 129→130 | B | B1 | in_line (0.35 m) | 1.9 | 2.8/3.3 | 0.40 | 0.64 | +0.7 | 0.95 | critical |
| 2026-10-13T17:38:25.310+05:30 | 134→135 | B | B1 | in_line (0.41 m) | 1.9 | 6.7/7.0 | 0.96 | 1.19 | +0.1 | 0.76 | moderate |
| 2026-10-13T17:38:27.010+05:30 | 135→136 | B | B1 | in_line (0.39 m) | 1.3 | 4.4/5.9 | 0.71 | 0.84 | +1.3 | 0.43 | moderate |
| 2026-10-13T17:38:27.810+05:30 | 136→138 | B | B1 | in_line (0.39 m) | 1.3 | 1.3/2.2 | 0.33 | 0.59 | -2.6 | 0.68 | critical |
| 2026-10-13T17:39:47.011+05:30 | 184→186 | B | B1 | in_line (0.21 m) | 2.3 | 4.3/5.4 | 0.68 | 0.96 | +0.9 | 0.91 | high |
| 2026-10-13T17:39:48.511+05:30 | 186→188 | B | B1 | in_line (0.51 m) | 1.7 | 5.2/5.4 | 0.83 | 1.17 | -0.5 | 0.85 | moderate |
| 2026-10-13T17:39:49.211+05:30 | 188→189 | B | B1 | in_line (0.38 m) | 2.6 | 3.6/5.0 | 0.65 | 0.98 | +1.1 | 0.56 | high |

Crossing-only candidates (NOT verified, constant-speed inference at the counting line):

| time (IST) | lead→follow | dir | headway s | inferred time gap s | inferred gap m | conf |
|---|---|---|---|---|---|---|
| 2026-10-13T17:35:41.316+05:30 | 22→23 | B | 0.93 | 0.67 | 4.2 | 0.39 |
| 2026-10-13T17:36:13.326+05:30 | 43→45 | B | 1.10 | 0.60 | 4.0 | 0.27 |

## Observation-zone limitation

* Zone length ≈ 24.0 m (road_model.observation_zone); median track span 24.1 m, median visible time 3.6 s, median speed 6.5 m/s.
* To observe one follower at the 1.0 s threshold for 1.0 s needs ≈ 22 m of continuous tracking; simultaneously tracked pairs: 70 (≥ 1.0 s: 39, longest 4.8 s).
* **Verdict**: all measurements are preliminary; the crossing-based headway distribution is the most robust output.

## Sensitivity

```json
{
 "leader_length": [
  {
   "length_delta_m": 0.0,
   "n_events": 14,
   "median_time_gap_shift_s": 0.0
  },
  {
   "length_delta_m": -0.5,
   "n_events": 13,
   "median_time_gap_shift_s": 0.07697148438054202
  },
  {
   "length_delta_m": 0.5,
   "n_events": 16,
   "median_time_gap_shift_s": -0.07697148438054202
  },
  {
   "length_delta_m": 1.0,
   "n_events": 18,
   "median_time_gap_shift_s": -0.15394296876108404
  },
  {
   "length_delta_m": 1.5,
   "n_events": 19,
   "median_time_gap_shift_s": -0.23091445314162606
  }
 ],
 "leader_length_note": "LiDAR lengths are lower bounds: true gap <= reported gap; +1 m of leader length reduces the time gap by ~0.15 s at the median follower speed",
 "reference_point": {
  "median_abs_gap_vs_observed_rear_edge_m": 0.03297123829591442,
  "median_abs_gap_vs_centre_based_m": 0.21904800789711132,
  "n_events_observed_rear_edge": 14,
  "n_events_centre_based": 15
 },
 "occlusion": {
  "frac_samples_occluded": 0.05172413793103448,
  "median_abs_gap_diff_occluded_m": 0.7975281831249212,
  "median_abs_gap_diff_clear_m": 0.03089595518427135,
  "median_follower_ext_occluded_m": null
 },
 "tracking": {
  "gap_jitter_std_m": 0.05405362714394998,
  "frac_samples_with_coasting": 0.057112068965517244
 },
 "timestamps": {
  "basis": "per-object t vs frame mid-readout time",
  "n_matched": 925,
  "median_abs_gap_diff_m": 0.07003364230032627,
  "p95_abs_gap_diff_m": 0.15514938265537875,
  "n_events_frame_time": 14
 },
 "variable_speed": {
  "n_pairs_compared": 11,
  "median_abs_inferred_vs_direct_gap_m": 0.19820029294828512,
  "follower_speed_cv_median": 0.18774423473612337
 },
 "thresholds": [
  {
   "threshold_s": 0.5,
   "min_duration_s": 0.5,
   "n_events": 5
  },
  {
   "threshold_s": 0.5,
   "min_duration_s": 1.0,
   "n_events": 2
  },
  {
   "threshold_s": 0.5,
   "min_duration_s": 1.5,
   "n_events": 1
  },
  {
   "threshold_s": 0.5,
   "min_duration_s": 2.0,
   "n_events": 0
  },
  {
   "threshold_s": 0.75,
   "min_duration_s": 0.5,
   "n_events": 15
  },
  {
   "threshold_s": 0.75,
   "min_duration_s": 1.0,
   "n_events": 10
  },
  {
   "threshold_s": 0.75,
   "min_duration_s": 1.5,
   "n_events": 5
  },
  {
   "threshold_s": 0.75,
   "min_duration_s": 2.0,
   "n_events": 0
  },
  {
   "threshold_s": 1.0,
   "min_duration_s": 0.5,
   "n_events": 21
  },
  {
   "threshold_s": 1.0,
   "min_duration_s": 1.0,
   "n_events": 14
  },
  {
   "threshold_s": 1.0,
   "min_duration_s": 1.5,
   "n_events": 10
  },
  {
   "threshold_s": 1.0,
   "min_duration_s": 2.0,
   "n_events": 3
  },
  {
   "threshold_s": 1.5,
   "min_duration_s": 0.5,
   "n_events": 35
  },
  {
   "threshold_s": 1.5,
   "min_duration_s": 1.0,
   "n_events": 25
  },
  {
   "threshold_s": 1.5,
   "min_duration_s": 1.5,
   "n_events": 17
  },
  {
   "threshold_s": 1.5,
   "min_duration_s": 2.0,
   "n_events": 8
  },
  {
   "threshold_s": 2.0,
   "min_duration_s": 0.5,
   "n_events": 43
  },
  {
   "threshold_s": 2.0,
   "min_duration_s": 1.0,
   "n_events": 33
  },
  {
   "threshold_s": 2.0,
   "min_duration_s": 1.5,
   "n_events": 23
  },
  {
   "threshold_s": 2.0,
   "min_duration_s": 2.0,
   "n_events": 11
  }
 ]
}
```

Interpretation: the bumper gap shifts 1:1 with the leader length (lower-bound bias → gaps over-estimated); `timestamps` shows the gap error avoided by using per-object times instead of frame times; `reference_point` compares alternative gap definitions; `variable_speed` compares the constant-speed inferred gap with the directly measured gap.

## Limitations

* No ground truth: no accuracy is claimed. Heuristic vehicle classes drive the length bounds.
* Short visible road section (ground visible to ~10–15 m): few vehicle pairs are visible simultaneously; sustained-gap verification is only possible for slow/close pairs.
* Occlusion of the follower by the leader (and vice versa) truncates boxes; the observed-edge front point can then be biased; such samples lower the event confidence.
* Speeds are tracker estimates (filter); variable speed between crossings biases inferred gaps.

Outputs: `outputs/tailgating_events/` (pairs, gap_timeseries, events, events.json, summary.json, vehicles, lane_changes, crossings, sequential_pairs, sensitivity.json), `outputs/visualizations/14_*.png`.