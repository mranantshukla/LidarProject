# Phase 15 — Validation & QC report (16_validate.py)

_Generated 2026-12-13T13:02:54+05:30 from the pipeline outputs; sections whose inputs are missing are marked **not available** with the reason._

## Validation checks

| check | result | detail |
|---|---|---|
| decoded: >= 99% of frames usable | PASS | 2999/3001 |
| decoded: sensor timestamps strictly increasing at ~10 Hz | PASS | median dt 0.1000 s, min 0.1000 |
| decoded: usable frames have >= 15k valid points (p1) | PASS | p1 = 23249 |
| ground removal keeps vehicle points: <= 10% of moving points inside detection boxes labelled ground | PASS | 0.4% |
| boxes enclose their points: median fraction of footprint non-ground points inside the box >= 0.8 | PASS | 1.00 |
| detections consistent with tracks: median det-to-filtered residual <= 1.5 m | PASS | 0.09 m |
| road axis agrees with trajectories: median angle <= 12.0 deg | PASS | 1.5 deg over 165 tracks |
| direction labels agree with displacement along the axis (>= 0.95) | PASS | 1.000 of 165 |
| no track counted more than once at the counting line | PASS | 0 tracks with >1 crossing |
| crossing speeds plausible (< 45.0 m/s for >= 99%) | PASS | p95 8.5 m/s |
| size plausibility: <= 5% implausible boxes | PASS | 0.0% |
| headway: in-line pairs never overlap (gap < -0.5 m for <= 1% of in-line samples) | PASS | 0.00% of 603 in-line samples |
| headway reference points: gap = front-to-front distance - leader length (rear of leader to front of follower) within 5 cm for 99% of samples | PASS | p99 /diff/ 0.000 m |
| headway reference points: time gap = gap / follower speed (median relative diff <= 5%) | PASS | median rel diff -0.000, p90 /rel/ 0.000 |

## 1. Decoded point plausibility

| item | value |
|---|---|
| frames | 3,001 |
| usable_frames | 2,999 |
| valid_points_per_frame.median | 23,528.000 |
| valid_points_per_frame.p1 | 23,248.880 |
| valid_points_per_frame.min | 22,994 |
| valid_points_per_frame.max | 23,700 |
| frame_interval_s.median | 0.100 |
| frame_interval_s.min | 0.100 |
| frame_interval_s.max | 0.100 |
| temperature_c | [53, 54] |
| duration_s | 300.000 |
| packets_missing | 327 |
| direction_mismatch_packets | 0 |
| range_percentiles_m.p1 | 3.050 |
| range_percentiles_m.p50 | 7.320 |
| range_percentiles_m.p95 | 23.430 |
| range_percentiles_m.p99 | 39.810 |
| range_percentiles_m.max | 67.150 |

## 2. Ground calibration / segmentation (A2)

| item | value |
|---|---|
| height_m | 2.633 |
| pitch_deg | 20.616 |
| roll_deg | 1.036 |
| inlier_rmse_m | 0.035 |
| imu_pitch_diff_deg | 0.126 |
| segmentation_params.base | 0.120 |
| segmentation_params.slope | 0.005 |
| segmentation_params.max_thr | 0.350 |
| segmentation_params.below | -0.500 |
| bg_ground_recall | 0.998 |
| foreground_px_labelled_ground_median | 0.037 |
| upstream_checks_passed | 9/9 |

## 3. Ground removal preserves vehicle points

| item | value |
|---|---|
| frame_label | level frame (ground_calibration.json) |
| n_detections_sampled | 248 |
| n_frames_sampled | 80 |
| moving_points_in_boxes_labelled_ground.median | 0.000 |
| moving_points_in_boxes_labelled_ground.p90 | 0.088 |
| moving_points_in_boxes_labelled_ground.mean_weighted | 0.004 |
| footprint_points_near_ground_frac.median | 0.356 |
| footprint_points_near_ground_frac.p90 | 0.625 |
| detections_mostly_ground_frac | 0.190 |
| note | A2 ground segmentation (lidartg.ground.segment_ground with 08 params) applied to sampled frames; moving points = background-subtracted pixels (range < median background - drop) |

## 4. Boxes vs points (fit residuals)

| item | value |
|---|---|
| n | 248 |
| length_residual_m.median | 0.101 |
| length_residual_m.p10 | 0.005 |
| length_residual_m.p90 | 0.280 |
| width_residual_m.median | 0.027 |
| width_residual_m.p10 | -0.035 |
| width_residual_m.p90 | 0.120 |
| height_residual_m.median | 0.003 |
| height_residual_m.p10 | -9.89e-07 |
| height_residual_m.p90 | 0.013 |
| non_ground_points_inside_box_frac.median | 1.000 |
| non_ground_points_inside_box_frac.p10 | 0.979 |
| definition | residual = box extent - (p98 - p2) extent of non-ground points in the box footprint (+0.3 m margin) along the box axes; positive = box larger than points |

## 5. Detection consistency

| item | value |
|---|---|
| detections_total | 8,894 |
| frames_with_detections | 2,842 |
| per_frame.mean | 2.966 |
| per_frame.median | 3.000 |
| per_frame.max | 9 |
| frame_to_frame_abs_change.median | 0.000 |
| frame_to_frame_abs_change.p95 | 1.000 |
| class_counts.two_wheeler | 4,239 |
| class_counts.pedestrian | 4,022 |
| class_counts.unknown | 383 |
| class_counts.car | 194 |
| class_counts.large_vehicle | 56 |
| truncated_frac | 0.336 |
| detection_vs_track_filtered_residual_m.median | 0.085 |
| detection_vs_track_filtered_residual_m.p90 | 0.408 |
| detection_vs_track_filtered_residual_m.n | 8,894 |
| per_track_length_cv.median | 0.265 |
| per_track_length_cv.p90 | 0.396 |
| per_track_length_cv.tracks | 181 |

## 6. Track ID stability

| item | value |
|---|---|
| tracks_total | 193 |
| tracks_confirmed | 180 |
| confirmed_duration_s.median | 3.783 |
| confirmed_duration_s.p10 | 2.474 |
| confirmed_duration_s.p90 | 8.721 |
| confirmed_shorter_than_1s_frac | 0.022 |
| confirmed_disp_m.median | 22.802 |
| confirmed_disp_m.p90 | 33.124 |
| fragmentation_candidates | 33 |
| fragmentation_candidate_rate | 0.183 |
| fragmentation_examples | [(10, 12, 0.19819999998435378, 4.94820091952621), (21, 26, 1.2304000000003725, 8.39990332920564), (22, 26, 0.5226999999722466, 7.06998860678007), (23, 28, 1.2192999999970198, 6.123583781577582), (25, 28, 0.3229999999748543, 5.7672190499407945), (27, 31, 0.10110000008717179, 2.072183543994113), (29,  |
| definition | candidate = confirmed track ending and another confirmed track starting within 1.5 s and within 4.0 m + speed*gap of its last position (possible ID switch/fragmentation; A5's linking step may merge these before counting) |
| linking_columns_in_track_direction | [] |

## 7. Road orientation vs trajectories

| item | value |
|---|---|
| axis | [0.3519183475857769, -0.9360307028257654] |
| axis_angle_deg_level_xy | -69.395 |
| n_tracks_disp_gt_8m | 165 |
| track_vs_axis_angle_deg.median | 1.458 |
| track_vs_axis_angle_deg.p90 | 4.303 |
| track_vs_axis_angle_deg.within_20deg_frac | 0.982 |
| counting_line_s | -6.500 |
| lanes | [{'id': 'B1', 'direction': 'B', 'd_min': -4.132590557043546, 'd_max': 0.6966205896070565, 'd_center': -1.1937750828372977, 'd_sd': 0.8780464581749011, 'n_tracks': 124}, {'id': 'A1', 'direction': 'A', 'd_min': 1.3466361273529017, 'd_max': 5.1791932859790615, 'd_center': 3.175923301524156, 'd_sd': 0.7 |
| direction_labels.A | A: left -> right as seen from the sensor (toward -y), while moving away from the sensor; heading -69 deg in level XY |
| direction_labels.B | B: right -> left as seen from the sensor (toward +y), while approaching the sensor; heading +111 deg in level XY |
| entry_exit_status | unconfirmed |

## 8. Direction classification sanity

| item | value |
|---|---|
| direction_counts_tracks.B | 129 |
| direction_counts_tracks.A | 36 |
| direction_counts_tracks.uncertain | 26 |
| direction_counts_tracks.stationary | 2 |
| displacement_sign_consistency | 1.000 |
| n_moving_classified | 165 |
| lane_side_consistency | 1.000 |
| lane_side_note | fraction of A/B tracks whose mid-trajectory lateral offset lies in a lane of the same direction |

## 9. Counting / duplicate checks

| item | value |
|---|---|
| crossings_total | 156 |
| by_direction.B | 124 |
| by_direction.A | 32 |
| by_direction_group | {'A': {'motor_vehicle': 25, 'non_motorized': 4, 'unknown': 3}, 'B': {'motor_vehicle': 90, 'non_motorized': 13, 'unknown': 21}} |
| by_direction_category | {'A': {'Bicycle': 1, 'Car': 1, 'Other-motor': 0, 'Pedestrian': 3, 'Two-wheeler': 24, 'Uncertain': 3}, 'B': {'Bicycle': 6, 'Car': 7, 'Other-motor': 3, 'Pedestrian': 7, 'Two-wheeler': 80, 'Uncertain': 21}} |
| tracks_counted_more_than_once | 0 |
| near_simultaneous_same_lane_pairs_lt_0_5s | 18 |
| near_simultaneous_note | pairs of crossings in the same direction+lane < 0.5 s apart: physically implausible for distinct vehicles -> likely duplicates (reported, not removed) |
| crossing_speed_mps.median | 6.020 |
| crossing_speed_mps.p5 | 1.187 |
| crossing_speed_mps.p95 | 8.536 |
| crossing_speed_mps.over_limit_frac | 0.000 |
| counts_json | {'table': [{'Group': 'Motor vehicles', 'Vehicle Category': 'Two-wheeler', 'Direction A': 24, 'Direction B': 80, 'Total': 104}, {'Group': 'Motor vehicles', 'Vehicle Category': 'Car', 'Direction A': 1, 'Direction B': 7, 'Total': 8}, {'Group': 'Motor vehicles', 'Vehicle Category': 'SUV/MUV', 'Direction |

## 10. Size plausibility

| item | value |
|---|---|
| category_counts_tracks.Two-wheeler | 112 |
| category_counts_tracks.Uncertain | 32 |
| category_counts_tracks.Pedestrian | 12 |
| category_counts_tracks.Car | 9 |
| category_counts_tracks.Bicycle | 9 |
| category_counts_tracks.Other-motor | 5 |
| category_counts_tracks.Truck | 1 |
| per_category | {'Bicycle': {'l_median': 1.64006, 'w_median': 0.5735, 'h_median': 1.627, 'l_p10_p90': [1.2783200000000003, 2.036026], 'h_p10_p90': [1.463632, 1.6790399999999999]}, 'Car': {'l_median': 3.3914500000000003, 'w_median': 1.74532, 'h_median': 1.57436, 'l_p10_p90': [1.916008, 3.929958], 'h_p10_p90': [1.475 |
| implausible_size_frac | 0.000 |
| implausible_definition | l > 22.0 m or w > 3.5 m or h > 4.8 m or l/h < 0.3 m |
| confidence_levels.medium | 76 |
| confidence_levels.high | 49 |
| confidence_levels.none | 32 |
| confidence_levels.low | 23 |

## 11. Headway reference-point consistency

| item | value |
|---|---|
| summary_keys | ['preliminary', 'note', 'thresholds', 'method', 'scope', 'entry_exit', 'direction_descriptions', 'per_direction', 'context_motor_behind_bicycle', 'tracked_vehicles', 'vehicles_per_direction', 'direction_labels', 'n_pairs', 'n_pairs_simultaneous', 'n_pairs_sequential', 'n_crossings', 'excluded_not_fo |
| preliminary | yes |
| columns | ['k', 't', 'direction', 'lane', 'lead_id', 'follow_id', 'lead_p', 'follow_p', 'lead_front_p', 'follow_front_p', 'lead_v', 'follow_v', 'lead_len', 'follow_len', 'lead_d', 'follow_d', 'lead_observed', 'follow_observed', 'lead_truncated', 'follow_truncated', 'lateral_offset_m', 'f2f_m', 'space_headway_ |
| n_rows | 928 |
| negative_gap_frac_all | 0.033 |
| configuration_counts.in_line | 603 |
| configuration_counts.staggered | 294 |
| configuration_counts.overlap | 17 |
| configuration_counts.side_by_side | 14 |
| negative_gap_frac_in_line | 0.000 |
| negative_gap_note | negative gaps are physically possible for staggered / side-by-side pairs (mixed traffic, two-wheelers) but not for in-line pairs |
| gap_minus_(front_to_front_minus_lead_length)_m.median | 0.000 |
| gap_minus_(front_to_front_minus_lead_length)_m.p99_abs | 0.0001 |
| headway_vs_gap_over_follower_speed.median_rel_diff | -1.52e-06 |
| headway_vs_gap_over_follower_speed.p90_abs_rel_diff | 5.31e-05 |
| headway_vs_gap_over_follower_speed.n | 924 |
| reference_point_note | headway compared with gap / follower speed at the same sample: agreement means gap and headway use the same reference points (rear of lead / front of follower) |

## 12. Manual verification of counts (verified intervals only)

Method: For 4 fixed 30-s intervals (chosen in configs/report_viz.yaml before any automated counts existed) I rendered time-space diagrams (time vs position s along the data-derived road axis) of MOVING points only (per-pixel temporal-median background subtraction, z 0.3-5 m), one figure per direction lane band, with the counting line s0; no automated detections, tracks or boxes are drawn. Each road user appears as a streak; I read the time at which each streak's centre crosses s0 (precision ~0.2 s). Ambiguous cases (pairs travelling together, objects at window boundaries, possible split objects) were checked on zoomed BEV contact sheets (0.2-0.4 s steps, views/manual/zoom_*.png). Group (motor_vehicle / non_motorized / unknown) is my impression from streak slope and size: speed >= 5 m/s or car-sized body -> motor_vehicle; < 3 m/s and small -> non_motorized (pedestrian/bicycle); 3-5 m/s -> unknown (bicycle vs two-wheeler indistinguishable). Speeds are read from the streak slope (+-1 m/s).

Counted by: agent A7 (Claude), single annotator, visual reading of rendered images

| interval | window (s) | direction | manual | uncertain (manual) | automatic | matched (±tol) | missed by auto (t) | extra in auto (t) |
|---|---|---|---|---|---|---|---|---|
| I1 | 20–50 | A | 2 | 0 | 2 | 2 | [] | [] |
| I1 | 20–50 | B | 13 | 1 | 13 | 13 | [] | [] |
| I2 | 95–125 | A | 2 | 0 | 2 | 2 | [] | [] |
| I2 | 95–125 | B | 8 | 1 | 7 | 7 | [125.0] | [] |
| I3 | 170–200 | A | 5 | 0 | 2 | 2 | [178.2, 189.1, 190.2] | [] |
| I3 | 170–200 | B | 17 | 1 | 14 | 14 | [174.7, 185.4, 187.0] | [] |
| I4 | 245–275 | A | 4 | 0 | 2 | 2 | [245.2, 256.9] | [] |
| I4 | 245–275 | B | 10 | 2 | 9 | 9 | [253.8] | [] |


By road-user group (manual group from point-cloud size/speed impression; automatic from crossing_events):

| group | manual | automatic |
|---|---|---|
| motor_vehicle | 45 | 37 |
| non_motorized | 5 | 5 |
| unknown | 11 | 9 |


**Totals over the verified intervals only**: manual 61, automatic 51, matched 51; count accuracy 83.6 % (1 − |auto − manual| / manual); manual crossings found by the automation 83.6 %; automatic crossings confirmed manually 100.0 %. manual count 61 includes 5 uncertain crossings; plausible manual range 56-61. Scope: ONLY the manually verified intervals; not a dataset-wide accuracy. manual counts come from visual inspection of rendered point-cloud images by one annotator; uncertain cases are flagged in data/processed/manual_counts.json. manual counts read at s0 = -6.5 m; current road_model counting_line_s = -6.5 m. Matching tolerance ±1.5 s; automatic events are selected by their own crossing time, so crossings within ~1 s of a window edge can fall on different sides of the edge.

Images used: `outputs/visualizations/views/manual/I1_timespace_A.png`, `outputs/visualizations/views/manual/I1_timespace_B.png`, `outputs/visualizations/views/manual/I1_sheet.png`, `outputs/visualizations/views/manual/I2_timespace_A.png`, `outputs/visualizations/views/manual/I2_timespace_B.png`, `outputs/visualizations/views/manual/I2_sheet.png`, `outputs/visualizations/views/manual/I3_timespace_A.png`, `outputs/visualizations/views/manual/I3_timespace_B.png`, `outputs/visualizations/views/manual/I3_sheet.png`, `outputs/visualizations/views/manual/I4_timespace_A.png`, `outputs/visualizations/views/manual/I4_timespace_B.png`, `outputs/visualizations/views/manual/I4_sheet.png`

