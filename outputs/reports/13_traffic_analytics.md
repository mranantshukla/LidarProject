# Traffic analytics (Phase 13) — Gate 5, IIT Roorkee

Observation period 300 s. Direction A (entry/exit mapping unconfirmed): left -> right as seen from the sensor (toward -y), while moving away from the sensor; heading -69 deg in level XY. Direction B (entry/exit mapping unconfirmed): right -> left as seen from the sensor (toward +y), while approaching the sensor; heading +111 deg in level XY.
Entry/exit mapping: **unconfirmed**.

## Flow (veh/h) by group

* A: Motor vehicles 300, Non-motorized 48, Unknown (Uncertain) 36
* B: Motor vehicles 1081, Non-motorized 156, Unknown (Uncertain) 252

## Zone speeds (m/s, reliable tracks)

* A / Motor vehicles: n=27, mean=6.94, median=6.88, std=1.45, p10=4.99, p90=8.57, min=4.00, max=10.64
* A / Non-motorized: n=4, mean=1.47, median=1.19, std=0.70, p10=1.06, p90=2.12, min=1.02, max=2.51
* A / Unknown (Uncertain): n=3, mean=3.73, median=3.67, std=0.36, p10=3.46, p90=4.03, min=3.41, max=4.12
* B / Motor vehicles: n=94, mean=6.59, median=6.52, std=1.33, p10=5.18, p90=8.38, min=2.50, max=9.21
* B / Non-motorized: n=13, mean=1.39, median=1.30, std=0.69, p10=0.94, p90=2.20, min=0.06, max=2.95
* B / Unknown (Uncertain): n=22, mean=4.12, median=4.37, std=0.65, p10=3.13, p90=4.81, min=3.01, max=4.86

Speed reliability: {'n_tracks_ok': 163, 'n_tracks_low': 0, 'rule': 'ok if >=3 obs and >=0.5 s in zone and filter speed agrees with displacement/time within max(1.5 m/s, 20%)'}

## Headways at the line (motor vehicles)

* A: n=24, mean=11.78, median=10.31, std=9.36, p10=1.61, p90=27.12, min=0.30, max=32.21
* B: n=89, mean=3.30, median=2.40, std=2.73, p10=0.65, p90=7.14, min=0.07, max=11.37

## Density (road users in zone per frame)

* motor_vehicle: A n=2999, mean=0.30, median=0.00, std=0.55, p10=0.00, p90=1.00, min=0.00, max=3.00; B n=2999, mean=1.03, median=1.00, std=0.94, p10=0.00, p90=2.00, min=0.00, max=5.00
* non_motorized: A n=2999, mean=0.20, median=0.00, std=0.47, p10=0.00, p90=1.00, min=0.00, max=2.00; B n=2999, mean=0.51, median=0.00, std=0.73, p10=0.00, p90=2.00, min=0.00, max=3.00
* unknown: A n=2999, mean=0.06, median=0.00, std=0.24, p10=0.00, p90=0.00, min=0.00, max=1.00; B n=2999, mean=0.31, median=0.00, std=0.58, p10=0.00, p90=1.00, min=0.00, max=3.00
* all: A n=2999, mean=0.56, median=0.00, std=0.76, p10=0.00, p90=2.00, min=0.00, max=3.00; B n=2999, mean=1.86, median=2.00, std=1.25, p10=0.00, p90=4.00, min=0.00, max=6.00

## Spacing (approx. bumper gap, motor-motor same lane, m)

* A: n=86, mean=5.21, median=4.43, std=4.33, p10=-0.60, p90=10.95, min=-1.76, max=12.57
* B: n=727, mean=5.07, median=4.11, std=4.96, p10=-0.82, p90=13.15, min=-4.33, max=17.84

## Queues

Scope: motor vehicles in each direction's approach zone (gate zone unavailable); parameters {'stopped_speed_mps': 0.5, 'slow_speed_mps': 2.0, 'max_gap_m': 8.0, 'min_stopped_s': 2.0}.
0 queue events; max queue length A 0.0 m, B 0.0 m; fraction of time with a queue A 0.0%, B 0.0%.

Notes: categories and groups are HEURISTIC (size + speed); speeds: tracker velocity projected on the road axis; queue speeds: +-1 s displacement; gap_m_approx uses LiDAR box lengths (lower bounds) -> gaps are upper bounds; entry/exit mapping unconfirmed: results are per data direction A/B.

CSV/JSON: outputs/traffic_analytics/. Charts: outputs/visualizations/13_*.png.