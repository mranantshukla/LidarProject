# Phase 3 — Stage A decode validation

Validation frame sensor_ts 946425.500221 (23514 valid of 27648 pixels).

| check | result | detail |
|---|---|---|
| direction vectors unit-norm (Q15 interpretation) | PASS | |v| range 0.99995-1.00003 |
| ranges within sensor spec 0-200 m | PASS | 2.94-67.15 m |
| valid-return fraction plausible (>50%) | PASS | 0.850 |
| all points in front of sensor (x>0, +-70 deg FOV) | PASS | 1.0000 |
| intensity spans a usable range | PASS | min 1 median 10 max 255, 125 levels |
| dominant ground plane found (RANSAC) | PASS | 13332/23514 inliers (0.57) |
| ground below sensor; plausible mount height 1-10 m | PASS | 2.65 m |
| ground-plane pitch agrees with DIFOP IMU (<2 deg) | PASS | RANSAC 20.79 deg vs IMU 20.49 deg |
| z axis points up (ground normal has +z) | PASS | n=[-0.355, 0.017, 0.935] |
| above-ground objects present (DBSCAN clusters) | PASS | 29 clusters, largest 746 pts |
| header ts advances in uniform groups of 8 packets | PASS | 36 groups, step 2667.4 us |
| readout timing matches E1R acquisition model (8-pkt ts groups, per-packet offset pattern) | PASS | span 95.73 ms (model 95.73), 36 groups x 2667.4 us, idle 4.27 ms; failed: [] |
| pixel direction table identical across sample frames | PASS | 29 complete frames |
| per-pixel time-offset table identical across sample frames | PASS |  |

Ground plane (sensor frame): pitch 20.79°, height 2.65 m; IMU pitch 20.49°.
Above-ground clusters (0.3–4 m, <40 m): 29.

![open3d](../visualizations/04_validation_frame_open3d.png)
![bev](../visualizations/04_validation_frame_open3d_bev.png)
![diag](../visualizations/04_validation_frame_diagnostics.png)