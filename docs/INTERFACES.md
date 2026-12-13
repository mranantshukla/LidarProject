# Module interfaces (data contracts between agents)

All paths are relative to the project root `lidar_tailgating/`. Every script resolves paths through
`lidartg.paths` (never the terminal cwd) and writes only inside the project. Times: `t` = sensor clock
seconds (see `frame_meta.csv`), `wall_ts` = UTC epoch seconds (pcap clock; IST = UTC+5:30).

## 0. Decoded frames (Phase 3, DONE) — `data/extracted/frames/`
Read with `lidartg.frames.FrameStore` (memory-mapped, frame-by-frame):
`S.frame(i)` → `Frame(idx, sensor_ts, wall_ts, xyz[N,3] sensor frame, intensity[N], pixel[N], t[N])`;
`S.xyz_full(i)` organised (27648,3) with zeros for no-return; `S.range_m(i)` (27648,);
`S.usable()` frame indices with ≥280/288 packets (2999 of 3001). Pixel grid 144 rows × 192 cols,
`pixel = row*192 + col`; row 0 = lowest elevation (nearest ground). 10 Hz, 3001 frames, 300 s.
Per-point time matters: one frame is read out over 95.7 ms (vehicle moves ~1.4 m at 15 m/s).

## 1. Ground calibration (Phase 7, A2) — `data/processed/ground_calibration.json`
```json
{"R": [[...],[...],[...]], "t": [0,0,h], "height_m": h, "pitch_deg": .., "roll_deg": ..,
 "normal_sensor": [..], "d_sensor": .., "inlier_rmse_m": .., "frames_used": [..], "method": "..."}
```
`p_level = R @ p_sensor + t`; build R,t with `lidartg.geometry.level_from_plane(n, d)`.
Use `lidartg.geometry.to_level(xyz)` everywhere. Level frame: z = height above ground, x = horizontal
forward, y = left, origin on the ground below the sensor.

## 2. Detections (Phase 8, A3) — `outputs/detections/`
* `detections.csv` (all frames, one row per detected object), columns:
  `frame, t, wall_ts, det_id, cx, cy, cz, l, w, h, yaw, n_points, score, cls, cls_source,
   min_range_m, truncated`
  - `cx,cy,cz` = 3D box centre in the **level frame**; `l ≥ w` box extents (m); `h` height;
    `yaw` rad, orientation of the box's long axis in level XY, wrapped to (-π/2, π/2].
  - `t` = mean acquisition time of the object's points (sensor clock); `det_id` globally unique int.
  - `cls` heuristic class (`cls_source="heuristic_size"`) unless a model provides it.
  - `truncated` = True when the object touches the FOV edge / an occluder (dimensions unreliable).
* `batches/det_<f0>_<f1>.csv` + `manifest.json` (`{"processed": [[f0,f1],...], "params": {...}}`) so a
  re-run resumes and skips finished batches.

## 3. Tracks (Phase 9, A4) — `outputs/tracking/`
* `track_states.csv`: `track_id, frame, t, x, y, z, vx, vy, speed, heading, l, w, h, det_id, state, n_hits`
  (filtered box centre in level frame; `det_id=-1` when coasting; state ∈ tentative/confirmed/coasted).
* `tracks_summary.csv`: `track_id, first_frame, last_frame, t_first, t_last, duration_s, n_hits,
   confirmed, x_first, y_first, x_last, y_last, disp_m, path_len_m, mean_speed, median_speed,
   l_med, w_med, h_med, l_p90, w_p90, h_p90, n_truncated`

## 4. Road model + direction/size/counting (Phases 10–13, A5) — `outputs/traffic_analytics/`
* `road_model.json`: `{"axis": [ux,uy], "lateral": [-uy,ux], "origin": [x0,y0], "counting_line_s": s0,
   "lanes": [{"id":..,"direction":"A|B","d_min":..,"d_max":..}], "direction_labels": {"A":"..","B":".."},
   "observation_zone": {"s_min":..,"s_max":..,"d_min":..,"d_max":..}}`
  (`s` = longitudinal coordinate along `axis`, `d` = lateral offset; Direction A = +axis).
* `track_direction.csv` (track_id, direction ∈ A/B/stationary/uncertain, lane, ...),
  `vehicle_classes.csv` (track_id, category, confidence, rule, l/w/h used),
  `crossing_events.csv` (track_id, direction, lane, category, t_cross, wall_time, speed_mps),
  `counts_direction_category.csv/.json`, analytics CSVs/plots.

## 5. Tailgating (Phase 14, A6) — `outputs/tailgating_events/`
`pairs.csv`, `gap_timeseries.csv`, `events.csv`, `events.json`, `summary.json`;
thresholds in `configs/tailgating.yaml` (separate from measurements).

## 6. Status / dashboard
Wrap every script's main work in `with status.task(<script>, phase=<n>, activity=..., inputs=..., outputs=...) as t:`
and use `t.progress(done,total,msg)`, `t.event(msg)`, `t.check(name, ok, detail)`, `t.stat(key, value)`.
A phase only becomes COMPLETED when the script ran and **all checks passed**.
Dashboard stats keys: `frames_processed, detections_total, tracks_total, tracks_confirmed,
count_direction_A, count_direction_B, category_counts{cat:n}, direction_labels{A,B}`, and
`tailgating = {tracked_vehicles, n_pairs, n_events, vehicles_per_direction{}, preliminary(bool), note,
thresholds{}, headway_hist{edges[],counts[]}, spacing_stats{}, events[{time, lead, follow, direction,
gap_m, headway_s, duration_s, confidence, reason}]}`.
Agent task updates: `python -m lidartg.agents start|done|fail|block|note ...` (see lidartg/agents.py).

## Phase → script map (lidartg/status.py)
1: 01, 02 · 2: 03 · 3: 04, 04a · 4: 05 · 5: 06 · 6: 07 · 7: 08 · 8: 09 · 9: 10 · 10: 11 · 11: 12 ·
12: 13 · 13: 13b · 14: 14 · 15: 16_validate · 16: 15_generate_report

## Site update (Gate 5, IIT Roorkee) — contract additions
* `detections.csv.cls` (as produced by A3, final): size-only heuristic classes `pedestrian, two_wheeler, car,
  large_vehicle, unknown`. No per-detection `group` column — groups are assigned per TRACK (A4 `group_hint`
  from votes, A5 final `group` using speed/behaviour) because size alone can't separate bicycle/motorcycle
  or pedestrian/rider.
* `tracks_summary.csv`: add `cls_votes` (json of per-frame class counts) and `group_hint`.
* `vehicle_classes.csv`: `category` uses the site categories incl. Bicycle, Pedestrian; add `group`.
* `road_model.json`: add `zones` {observation, counting_line_s, approach_A, approach_B, gate} each with
  `source` = "data" | "manual" | "unavailable"; add `entry_exit` {entry_direction, gate_side, status:
  "confirmed"|"unconfirmed", evidence}.
* Counting/analytics outputs: separate tables per group (`counts_by_group.csv`), entry/exit tables
  (`counts_entry_exit.csv`, labelled unconfirmed while the mapping is null), queue outputs
  (`queue_timeseries.csv`, `queue_events.csv`).
* Tailgating: motor vehicles only (`tailgating_scope` in site config), excluding gate-zone queues.
