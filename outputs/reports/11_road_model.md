# Road model and direction classification (Phase 10, heuristic, data-derived)

* Axis (level frame): u = (0.352, -0.936), heading -69.4 deg; axial concentration R = 0.993 from 160 moving confirmed tracks (net displacement >= 8.0 m).
* Origin (centroid of moving-track positions): (6.58, -5.11).
* A: left -> right as seen from the sensor (toward -y), while moving away from the sensor; heading -69 deg in level XY
* B: right -> left as seen from the sensor (toward +y), while approaching the sensor; heading +111 deg in level XY
* Counting line s0 = -6.50 m; observation zone s in [-12.0, 12.0], d in [-4.1, 5.2] m.

## Lanes (GMM with BIC on per-track median lateral offset)

| lane | direction | d_min | d_max | centre | sd | n tracks |
|---|---|---|---|---|---|---|
| B1 | B | -4.13 | 0.70 | -1.19 | 0.88 | 124 |
| A1 | A | 1.35 | 5.18 | 3.18 | 0.78 | 36 |

## Zones (road coordinates)

| zone | values | source |
|---|---|---|
| observation | {'s_min': -12.0, 's_max': 12.0, 'd_min': -4.13, 'd_max': 5.18} | data |
| counting_line_s | {'s': -6.5} | data |
| approach_A | {'s_min': -12.0, 's_max': -6.5, 'd_min': 1.35, 'd_max': 5.18} | data |
| approach_B | {'s_min': -6.5, 's_max': 12.0, 'd_min': -4.13, 'd_max': 0.7} | data |
| gate | {'s_min': None, 's_max': None, 'd_min': None, 'd_max': None} | unavailable |

## Entry / exit mapping: **unconfirmed**

Rule (user-confirmed): toward the gate = EXIT, away from the gate = ENTRY. gate_side = None, entry direction = None.

Evidence examined:

* static structure spanning >= 60% of the carriageway width: none (max span 21% at s = 11.5)
* 1 of 165 directional tracks stop (windowed speed < 0.5 m/s) at s = [-1.2]
* traversal speed A along s: [-12,-9]=5.8, [-9,-6]=6.5, [-6,-3]=6.6, [-3,0]=6.8, [0,3]=6.9, [3,6]=6.9, [6,9]=7.2, [9,12]=7.3 m/s
* traversal speed B along s: [-12,-9]=6.3, [-9,-6]=6.0, [-6,-3]=5.9, [-3,0]=6.1, [0,3]=6.3, [3,6]=6.6, [6,9]=7.3, [9,12]=7.7 m/s
* no gate evidence: no static structure across the road and no consistent stopping location
* sensor projects to s = -7.1 m, d = -4.4 m (beside the B lane); the user note 'sensor on the campus side of the gate' does not by itself fix whether the gate is at the +s or -s end, so it is not used as evidence

Counting-line placement excluded s-bins with anomalous dwell (box-centre stall, likely an occlusion shadow): s = [-14.5, -13.5, -12.5, -1.5].

## Direction classes (confirmed tracks)

* B: 129
* A: 36
* uncertain: 13
* stationary: 2

Uncertain reasons: {'displacement along axis too small': 6, 'reversal of 16.9 m': 1, 'reversal of 2.2 m': 1, 'reversal of 2.6 m': 1, 'motion not along road axis': 1, 'reversal of 22.0 m': 1, 'reversal of 30.0 m': 1, 'duration too short': 1}

Figures: `outputs/visualizations/11_trajectories_by_direction.png`, `outputs/visualizations/11_road_model_evidence.png`.
Lanes are statistical clusters of lateral position (no lane markings are observed).