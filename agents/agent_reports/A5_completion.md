# A5 — Traffic Analytics Engineer: completion report (T10–T13, phases 10–13)

All four phases ran on the final A4 tracks after T09 was COMPLETED (tracks written 2026-12-13 12:48 IST).
All phases are COMPLETED with all validation checks passing. Tests: `python -m pytest tests -q`, 98 passed
(A5 tests are in test_road.py, test_classify.py, test_counting.py and test_analytics.py, using synthetic
tracks from tests/a5_synth.py).

## Implemented (own files only)
* `lidartg/road.py` + `scripts/11_direction_classification.py`. The road axis comes from the weighted doubled-angle
  mode of the net displacement of moving confirmed tracks. Lanes come from a GMM/BIC fit of per-track median lateral offset.
  The counting line is placed at the centre of the coverage plateau, where coverage means consecutive observations
  bracket the bin. Bins with anomalous dwell are excluded. Direction rules: ≥2 consecutive observed positions, minimum
  displacement and duration, a reversal check, a motion-consistency check and a lateral-motion check. Stationary tracks
  are detected. Unconfirmed tracks are never A/B. Gate-evidence analysis covers static structure across the road
  (from the background range model), per-track stop locations and segment traversal speeds. Outputs include zones
  with `source`, and `entry_exit`.
* `lidartg/classify.py` + `scripts/12_vehicle_classification.py` + `configs/classification.yaml`. Each track uses the
  p90 of its dimensions over good frames, where a good frame is not truncated, has ≥30 points and is ≤45 m away.
  Ordered size rules are combined with speed rules for two-wheeler- and pedestrian-sized objects (from the site
  config hints). The `group` column is motor_vehicle / non_motorized / unknown, and A4's `group_hint` is recorded
  alongside it. Everything is heuristic.
* `lidartg/counting.py` + `scripts/13_vehicle_counting.py` + `configs/counting.yaml`. Fragments are linked in
  space-time. Each chain is counted at most once, at its first crossing in its own direction, using a smoothed
  s(t). The crossing time is interpolated from per-object timestamps. Duplicate events are suppressed. wall_time is
  in IST, from frame_meta. Tables are grouped by road-user group, with by-group and entry/exit tables alongside.
* `lidartg/analytics.py` + `scripts/13b_traffic_analytics.py`. Covers volume (30 s and 1 min), zone speeds with a
  reliability flag, density per frame, headways by direction and by lane, per-lane spacing and gaps, queues (motor
  vehicles only, in the approach zones) and dimension summaries. All of these are split by direction and by group.

## Road model (data-derived)
* Axis u = (0.352, −0.936), heading −69° in the level frame. R = 0.993, from 160 moving tracks.
* **A** (+axis): moves left→right as seen from the sensor (toward −y) and away from the sensor.
* **B**: moves right→left as seen from the sensor and toward it.
* There is one statistical lane per direction: B1 has d ∈ [−4.13, 0.70] m and A1 has d ∈ [1.35, 5.18] m.
  Low static points at d≈0.6–1 m between them suggest a divider.
* The counting line is at s0 = −6.5 m. The observation zone is s ∈ [−12, 12] m.
* The bins s≈−1.5 and s<−12 were excluded from the counting line. In them, box centres stall and box length shrinks
  by about 30%, which points to an occlusion shadow. Traversal speeds through that band are smooth, so it is not a
  real slowdown.

## Gate / entry–exit
* **Gate zone: unavailable.** No static structure covers more than 21% of the carriageway width. Only 1 of 165
  directional tracks stops. Speed profiles are smooth in both directions.
* **Entry/exit: unconfirmed.** The gate side along s cannot be established from the data. The sensor is beside the
  road at s = −7.1 m, but that does not fix which end the gate is at.
* `counts_entry_exit.csv` reports A/B only, with status "unconfirmed". Setting `direction_mapping.gate_side` in the
  site config would turn it into Entry/Exit, using the rule toward the gate = EXIT.

## Counts (HEURISTIC categories, 300 s, 17:35–17:40 IST)
| Group | Category | A | B | Total |
|---|---|---|---|---|
| Motor | Two-wheeler | 24 | 80 | 104 |
| Motor | Car | 1 | 7 | 8 |
| Motor | SUV/MUV, LCV, Bus, Truck | 0 | 0 | 0 |
| Motor | Other-motor | 0 | 3 | 3 |
| Motor | Subtotal | 25 | 90 | 115 |
| Non-motorized | Bicycle | 1 | 6 | 7 |
| Non-motorized | Pedestrian | 3 | 7 | 10 |
| Non-motorized | Subtotal | 4 | 13 | 17 |
| Unknown | Uncertain | 3 | 21 | 24 |
| All | Total | 32 | 124 | 156 |

* No crossing chains were merged from fragments.
* 6 A/B chains did not cross the line: they started after it or ended before it.
* 13 uncertain and 2 stationary confirmed tracks were not counted.

## Analytics (key numbers)
* Motor-vehicle flow: A 300 veh/h, B 1081 veh/h.
* Median reliable zone speed: motor A 6.9 m/s and B 6.5 m/s (≈24 km/h); non-motorized ≈1.2–1.3 m/s.
  163 of 163 zone-speed tracks pass the reliability rule (filter speed agrees with displacement/time).
* Median motor-vehicle headway at the line: A 10.3 s, B 2.4 s.
* 0 queue events: nobody stopped in the approach zones.
* Charts: outputs/visualizations/13_{direction_counts, category_distribution, volume_over_time, speed_distribution,
  headway_spacing, density_over_time, queue, trajectories_counted}.png. I inspected all of them.

## Limitations
* Classes are size+speed heuristics with no ground truth. No accuracy is claimed and count accuracy is not quantified.
* Size cannot separate bicycles from motorcycles. Two-wheeler-sized objects at 11–18 km/h are Uncertain (24 events).
  Faster ones are Two-wheeler, which may include some fast bicycles.
* LiDAR boxes are lower bounds. Cars seen end-on are only Car (low confidence) through a width rule. One large
  6.8 m vehicle is a Truck by rule but may be a bus, and it did not cross the line.
* The lanes are statistical. Each direction is ~4 m wide and two-wheelers ride abreast in it, so per-lane headway and
  spacing include side-by-side pairs: minimum headway is 0.07 s and some gaps are negative. **A6 should require
  longitudinal following (lateral offset < ~0.8 m) before treating a pair as tailgating.**
* The road is modelled as a straight axis. B tracks fan out laterally near s<−5, close to the sensor.
* A/B ↔ entry/exit remains unconfirmed.

## Next improvements
* A manual or photo-assisted `gate_side` in the site config, to enable the entry/exit tables.
* A small manual ground-truth count from a video or point-cloud replay, to quantify count and class accuracy.
* Lateral-overlap-aware leader/follower pairing for headway and spacing.
