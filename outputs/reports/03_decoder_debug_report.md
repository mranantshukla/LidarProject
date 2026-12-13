# Phase 3 — Decoder debug report

## Symptom
`RuntimeError: Stage A validation failed: per-point times non-decreasing in pixel order; frame span < 100 ms`
(observed span 95.73 ms). Earlier attempts also failed with `IndexError` (0 complete frames).

## Root causes (in order found)
1. **Frame assembly keyed on header timestamp (IndexError, 0 complete frames).** The first decoder split
   frames whenever the MSOP header timestamp changed, assuming one timestamp per frame. Measurement:
   the header timestamp is constant only within **groups of 8 packets** and advances by
   2667.4 µs per group (36 groups per 288-packet frame). The script 01 report line
   "header timestamp is per-frame" was wrong for the same reason (7 of every 8 inter-packet
   Δts are 0 → median 0); it is corrected below.
   **Fix:** frames are split on `pkt_seq` rewind (`seq < prev_seq − 10`), the same rule as rs_driver's
   `SplitStrategyBySeq`; every packet's header timestamp is stored (`pkt_ts.npy`, shape F×288).
2. **Wrong validation assumption (the reported failure).** The validator assumed acquisition time is
   non-decreasing in pixel storage order. On the E1R, `time_offset` runs 0→2376 µs in 12 steps of 216 µs
   inside *each* packet and restarts in the next packet (identical 96-entry pattern in all 288 packets),
   so time is not monotonic in storage order: in 0 of 2977 frames is it monotonic.
   The 95.73 ms span part of the check **passed**; it is exactly the model value
   35 × 2667.4 µs + 2376 µs = 95.73 ms, followed by
   ≈4.27 ms idle before the next frame (period 100.000 ms).
   A 95.73 ms span is therefore a **complete** frame, not a truncated one.
   **Fix:** `rse1.validate_readout()` checks the measured acquisition model (constant ts within 8-packet
   groups, uniform group step, offsets non-decreasing within each packet, identical pattern in every
   packet, span equal to model, span < period). The check was replaced by a stricter, correct one — not
   disabled. Points, XYZ, intensity and pixel indices are never re-ordered; time is attached per pixel.

## Validation after the fix
* Acquisition model holds in **2977/2977** complete frames (failures per check: {'header_ts_constant_within_8_packet_groups': 0, 'header_ts_uniform_group_step': 0, 'time_offset_non_decreasing_within_packet': 0, 'time_offset_pattern_identical_in_all_packets': 0, 'span_matches_model_within_10us': 0, 'span_less_than_frame_period': 0}).
* Span 95.73–95.74 ms; group step 2667.4–2667.4 µs;
  frame period 99.993–100.001 ms.
* Frame 1500 (2026-10-13 17:37:29.909528 IST) independently re-decoded from the raw pcap and compared with the
  frame store: same valid-pixel set = True, max |Δxyz| = 0.0e+00 m, intensity identical =
  True, max |Δt| = 0.0e+00 s.
* Frame 1500: 23366 points, no NaN/inf = True, range 1.22–67.12 m, intensity
  1–255, ground pitch 20.96°,
  height 2.67 m (inliers 0.56).
* Full decode: 3001 frames (2999 usable, 2977 complete), 863,961/863,961 packets placed, 0 duplicates,
  0 packets with deviating direction vectors or time-offset tables.

## Physical consequence carried downstream
The frame is read out row-band by row-band over 95.7 ms. A vehicle at 15 m/s moves ≈1.4 m during a frame,
so per-point timestamps (`FrameStore.point_time`) are used for object timing instead of one frame time.

## Preserved history
Failure messages and tracebacks are kept in `project_status.json` (errors, resolved) and
`logs/activity.jsonl`. From now on every Stage-A report is also archived in `outputs/reports/history/`.

![frame](../visualizations/03_validated_frame.png)
![views](../visualizations/03_validated_frame_views.png)
