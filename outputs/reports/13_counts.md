# Direction-wise vehicle counts (Phase 12)

Counting line s0 = -6.5 m along the data-derived road axis (see 11_road_model.md). Observation period: 2026-10-13 17:35:00.007112 – 2026-10-13 17:39:59.812526 IST (frame_meta wall clock).

* Direction A (entry/exit mapping unconfirmed) — left -> right as seen from the sensor (toward -y), while moving away from the sensor; heading -69 deg in level XY
* Direction B (entry/exit mapping unconfirmed) — right -> left as seen from the sensor (toward +y), while approaching the sensor; heading +111 deg in level XY

## Category x direction (groups in separate blocks; HEURISTIC classes)

| Group | Vehicle Category | Direction A | Direction B | Total |
|---|---|---|---|---|
| Motor vehicles | Two-wheeler | 24 | 80 | 104 |
| Motor vehicles | Car | 1 | 7 | 8 |
| Motor vehicles | SUV/MUV | 0 | 0 | 0 |
| Motor vehicles | LCV | 0 | 0 | 0 |
| Motor vehicles | Bus | 0 | 0 | 0 |
| Motor vehicles | Truck | 0 | 0 | 0 |
| Motor vehicles | Other-motor | 0 | 3 | 3 |
| Motor vehicles | Subtotal motor vehicles | 25 | 90 | 115 |
| Non-motorized | Bicycle | 1 | 6 | 7 |
| Non-motorized | Pedestrian | 3 | 7 | 10 |
| Non-motorized | Subtotal non-motorized | 4 | 13 | 17 |
| Unknown | Uncertain | 3 | 21 | 24 |
| All | Total | 32 | 124 | 156 |

## By road-user group

| group | Direction A | Direction B | Total |
|---|---|---|---|
| motor_vehicle | 25 | 90 | 115 |
| non_motorized | 4 | 13 | 17 |
| unknown | 3 | 21 | 24 |
| all | 32 | 124 | 156 |

## Entry / exit (mapping status: **unconfirmed**)

| group | Entry | Exit | Direction A (mapping unconfirmed) | Direction B (mapping unconfirmed) | Total | entry_direction | status |
|---|---|---|---|---|---|---|---|
| motor_vehicle | - | - | 25 | 90 | 115 | - | unconfirmed |
| non_motorized | - | - | 4 | 13 | 17 | - | unconfirmed |
| unknown | - | - | 3 | 21 | 24 | - | unconfirmed |
| all | - | - | 32 | 124 | 156 | - | unconfirmed |

Entry/exit needs the gate side along the road axis; no data evidence for it was found (see 11_road_model.md), so only A/B are reported.

Categories are HEURISTIC size(+speed) classes (see 12_classification_rules.md). 'Uncertain' includes two-wheeler-sized objects at 11-18 km/h that may be bicycles or motorised two-wheelers.

## Counting safeguards

* 156 crossing events; 0 of them come from chains of >1 track fragment merged in space-time (ID switches).
* A/B chains that did not produce a crossing: 6 — {'starts after the line': 5, 'ends before the line': 1}.
* Stationary / uncertain chains are never counted: {'uncertain': 13, 'stationary': 2}.
* Each chain is counted at most once (first crossing in its own direction after s(t) smoothing);
  simultaneous same-direction events < 0.25 s and < 1.0 m apart are merged.

No manual ground truth exists for this recording, so count accuracy is not quantified.