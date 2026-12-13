# A7 — Visualization & Reporting Engineer: completion report

## Tasks
| task | status | outputs |
|---|---|---|
| T17 visualization tools | COMPLETED | `scripts/view_frames.py`, `lidartg/report_viz.py`, `outputs/visualizations/17_tracking_animation.gif`, `outputs/visualizations/views/` (00–09 + manifest.json) |
| T15 validation & manual count verification (phase 15) | COMPLETED (14/14 checks pass) | `scripts/16_validate.py`, `outputs/reports/16_validation_report.md/.json`, `data/processed/manual_counts.json`, `outputs/visualizations/views/manual/` |
| T16 final report (phase 16) | COMPLETED | `scripts/15_generate_report.py`, `lidartg/report.py`, `outputs/reports/FINAL_REPORT.md/.html` |

Config: `configs/report_viz.yaml` (all view, validation and manual-interval settings). Tests: `tests/test_report.py` (9 tests; full suite passes).

## What was implemented
* **view_frames.py**: Open3D `VisualizerWithKeyCallback` viewer (N/P or arrows step, SPACE play/pause, 1 raw, 2 ground-removed,
  3 detections, 4 tracks + trails, 5 moving points, C height/intensity colour, [ ] step size). Labels (timestamp, track ID,
  category, direction, speed, gaps) go to the console. `--render` uses the same `build_scene()` code path offscreen and adds a
  matplotlib side panel with the labels (tested; e.g. `views/view_frames_741.png`).
* **report_viz.py**: level transform (ground_calibration.json; provisional/sensor fallback is labelled), missing-tolerant
  `Outputs` loader, BEV rendering with boxes / IDs / category / direction / speed / road axis / lanes / counting line /
  leader–follower gaps (A6 gaps when given per frame, else visual-only gaps between consecutive motor vehicles), GIF/MP4
  animation, per-pixel temporal-median background model ("moving points"), occupancy heatmap, contact sheets, time-space
  projection. `python -m lidartg.report_viz --views --animation` renders spec views 1–9 (raw, preprocessed*, ground-removed*,
  detections, tracking, counting, size, direction, tailgating) as BEV + Open3D PNGs. *Views 2/3 are visualization
  re-implementations (voxel/SOR; height threshold) — pipeline preprocessing/segmentation are A2's.
* **16_validate.py**: decoded-point plausibility, A2 ground calibration summary, ground removal vs moving points inside
  detection boxes (A2's `segment_ground` applied to 80 sampled frames), box-vs-point residuals, detection consistency,
  ID stability / fragmentation candidates, road axis vs trajectories, direction sanity, duplicate counting, size plausibility,
  headway reference-point consistency, manual-vs-automatic comparison. Every section degrades to "not available" + reason.
* **15_generate_report.py**: assembles FINAL_REPORT.md/.html (images base64-embedded) purely from output files: summary,
  site section (Gate No. 5 config, entry/exit status from `road_model.json`, site photo flagged as context only), dataset,
  sensor, data quality, methodology excerpts from upstream reports, counts by road-user group × direction (motor_vehicle /
  non_motorized / unknown kept separate) with entry/exit status, category tables, traffic analytics, queue analysis,
  tailgating (preliminary), validation incl. manual verification, figures, limitations, recommendations, reproduction
  commands, task table and all agent completion reports (appendix).

## Validation results (16_validation_report)
* 14/14 checks pass: usable frames 2999/3001; 10 Hz timestamps; ground removal labels 0.4 % of moving points inside detection
  boxes as ground; median 100 % of non-ground footprint points inside boxes (length residual median 0.10 m, p90 0.28 m);
  det-to-track residual median 0.09 m; road axis vs trajectories median 1.5° (165 tracks); direction vs displacement 1.000;
  no track counted twice; crossing speed p95 8.5 m/s; 0 % implausible sizes; headway reference points consistent
  (gap = front-to-front − leader length; time gap = gap / follower speed); in-line pairs never overlap (negative gaps occur
  only for staggered pairs, 5.3 % of all samples).
* ID stability: 33 fragmentation candidates (track ends and another starts ≤ 1.5 s / ≤ 4 m + v·dt later) — reported, not a check.

## Manual verification (counting line s0 = −6.5 m, 4 × 30 s, intervals fixed before automated counts existed)
Method: time-space diagrams (time vs s) of background-subtracted moving points per direction lane band, no automated boxes;
ambiguous cases checked on zoomed BEV contact sheets and a connected-component size check. Group from streak speed/size
(≥ 5 m/s or car-sized → motor; < 3 m/s → non-motorized; 3–5 m/s → unknown). Read blind to `crossing_events.csv`
(only the whole-capture cumulative plot had been seen).

| interval | dir | manual | auto | matched (±1.5 s) | manual crossings missed by auto (s) |
|---|---|---|---|---|---|
| I1 20–50 s | A / B | 2 / 13 | 2 / 13 | 2 / 13 | – |
| I2 95–125 s | A / B | 2 / 8 | 2 / 7 | 2 / 7 | B 125.0 (window edge; auto at 125.08) |
| I3 170–200 s | A / B | 5 / 17 | 2 / 14 | 2 / 14 | A 178.2, 189.1 (car), 190.2; B 174.7 (pair merged), 185.4 (car), 187.0 |
| I4 245–275 s | A / B | 4 / 10 | 2 / 9 | 2 / 9 | A 245.2 (edge; auto 244.0), 256.9; B 253.8 (pair; uncertain) |

Totals (verified intervals only): manual 61 (5 uncertain → range 56–61), automatic 51, matched 51, **0 automatic crossings
without a manual counterpart**; count accuracy 83.6 % (1 − |auto − manual| / manual); 2 of the 10 misses are window-edge
effects. By group (manual / auto): motor 45/37, non-motorized 5/5, unknown 11/9. Typical misses: two road users travelling
side by side merged into one track, and 2 cars not counted. No dataset-wide precision/recall is claimed.

## Limitations
* Single annotator reading point-cloud images (no video); group labels are speed/size judgments; side-by-side pairs could
  occasionally be one occluded vehicle (flagged uncertain).
* Entry/exit mapping is still **unconfirmed** in `road_model.json` (gate side not identified in the data), so the report shows
  Direction A/B with "mapping unconfirmed".
* view_frames interactive mode could not be tested here (no display); the shared offscreen path is tested.
* Visual-only gaps in BEV plots (when A6 gaps are not per frame) are centre-to-centre minus half lengths, labelled "[viz]".

## Next improvements
* Re-run `python scripts/16_validate.py --prepare-manual` and re-read counts if A5 moves the counting line (the script flags a
  line mismatch as a failed check).
* More intervals / a second annotator; synchronized video for true ground truth.
