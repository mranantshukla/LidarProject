# Vehicle size classification rules (Phase 11) — HEURISTIC

Classes are assigned from box dimensions only (no appearance model, no ground truth). LiDAR boxes
cover only the faces visible to the sensor, so per-frame l/w/h are lower bounds; each track uses
the p90 of l, w, h over 'good' frames (detection not truncated, >= 30 points, min range <= 45.0 m). With < 3 good frames all observed frames are used (confidence low); with < 3 observed frames the track is Uncertain.

## Rules (ordered; first match wins)

1. `Bus: l>=8.5 & w>=1.8 & 2.7<=h<=3.9`
2. `Truck: l>=6.0 & h>=2.4 — may include partially-seen buses (length is a lower bound)`
3. `LCV: 4.0<=l<=7.0 & w>=1.3 & 1.95<=h<=3.2`
4. `SUV/MUV: 3.4<=l<=5.6 & w>=1.3 & 1.68<=h<=2.1`
5. `Car: 2.8<=l<=5.2 & w>=1.2 & 1.0<=h<=1.75`
6. `Car: 1.4<=l<=2.8 & 1.4<=w<=2.1 & 1.2<=h<=1.75 (confidence <= low) — car width/height but short visible length (front/rear face only)`
7. `Two-wheeler: 1.0<=l<=2.8 & w<=1.3 & 0.9<=h<=2.1 & v>=7.0`
8. `Two-wheeler: 1.0<=l<=2.8 & w<=1.3 & 0.9<=h<=2.1 & v>=5.0 (confidence <= medium) — 18-25 km/h: typical scooter/motorcycle speed at the gate; a fast bicycle is possible`
9. `Uncertain: 1.0<=l<=2.8 & w<=1.3 & 0.9<=h<=2.1 & v>=3.0 — 11-18 km/h: bicycle and motorised two-wheeler both plausible`
10. `Bicycle: 1.0<=l<=2.8 & w<=1.3 & 0.9<=h<=2.1 & v>=0.0 (confidence <= low) — two-wheeler size below 11 km/h (could also be a slow / pushed motorcycle)`
11. `Pedestrian: l<=1.2 & w<=1.0 & 1.0<=h<=2.1 & v<=2.5 (confidence <= medium)`
12. `Uncertain: l<=1.2 & w<=1.0 & 0.9<=h<=2.1 — small but fast: partially seen two-wheeler?`
13. `Other-motor: l>=0.5`

Speed (`v`, median tracker speed, m/s) is used only for two-wheeler- and pedestrian-sized objects, as soft evidence to keep non-motorised road users (Bicycle, Pedestrian) separate (configs/site_gate5.yaml).

Anything not matching (e.g. smaller than a two-wheeler) → Uncertain. 'Other' collects vehicle-
sized objects outside all ranges (e.g. 3-wheeler autos, tractors, oddly-truncated boxes).

## Observed distributions (moving confirmed tracks, aggregated dims in m)

| quantile | l | w | h | good frames | median speed m/s |
|---|---|---|---|---|---|
| 0.05 | 0.72 | 0.42 | 1.44 | 3 | 1.31 |
| 0.10 | 1.54 | 0.50 | 1.45 | 13 | 2.62 |
| 0.25 | 1.63 | 0.57 | 1.49 | 20 | 4.64 |
| 0.50 | 1.77 | 0.63 | 1.53 | 25 | 6.06 |
| 0.75 | 1.85 | 0.67 | 1.58 | 31 | 7.21 |
| 0.90 | 1.95 | 0.74 | 1.64 | 39 | 8.13 |
| 0.95 | 2.43 | 1.40 | 1.69 | 49 | 8.67 |

## Result (moving confirmed tracks; counting uses crossing events, see 13_*)

| group | category | tracks | high | medium | low |
|---|---|---|---|---|---|
| motor_vehicle | Two-wheeler | 108 | 47 | 58 | 3 |
| motor_vehicle | Car | 8 | 2 | 2 | 4 |
| motor_vehicle | SUV/MUV | 0 | 0 | 0 | 0 |
| motor_vehicle | LCV | 0 | 0 | 0 | 0 |
| motor_vehicle | Bus | 0 | 0 | 0 | 0 |
| motor_vehicle | Truck | 1 | 0 | 0 | 1 |
| motor_vehicle | Other-motor | 5 | 0 | 0 | 5 |
| non_motorized | Bicycle | 7 | 0 | 0 | 7 |
| non_motorized | Pedestrian | 10 | 0 | 10 | 0 |
| unknown | Uncertain | 26 | 0 | 0 | 0 |

Figures: `outputs/visualizations/12_dimension_distributions.png`, `outputs/visualizations/12_size_rules_l_vs_h.png`.

Limitations: bus vs truck and car vs SUV are separated by size thresholds only and overlap in
reality; occlusion by nearer vehicles shortens boxes; no labelled ground truth exists, so no
accuracy is claimed.

## Threshold tuning notes

* Real-data inspection (2026-12-13): 169 moving tracks; ~85% form one tight cluster l 1.6-2.0, w 0.5-0.75, h 1.45-1.7 m (two-wheeler-sized); only ~6 car-sized tracks and 1 large vehicle.
* SUV/MUV h_min raised 1.6 -> 1.68 m because observed car-sized tracks have h 1.45-1.66 m (car roofs are fully visible, so h is a good estimate).
* Car end-on rule added after inspection: 4 tracks with w 1.45-1.86 m, h ~1.5 m, l 1.8-2.2 m, 5.5-6.9 m/s were 'Other' (too wide for two-wheelers).
* Speed bounds added for two-wheeler/pedestrian-sized tracks (bicycles, pedestrians are separate road-user groups at this campus gate); 3-5 m/s is left Uncertain.