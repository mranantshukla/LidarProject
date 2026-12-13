"""Phase 15: validation & QC of the whole pipeline (agent A7).

    python scripts/16_validate.py --prepare-manual   # render manual-verification image sequences only
    python scripts/16_validate.py                    # full QC + manual-vs-automatic comparison

Every section degrades gracefully: a missing upstream output is reported as "not available"
with the reason, and the phase is left IN_PROGRESS (partial run) instead of COMPLETED.

Manual verification: for fixed 30 s intervals (configs/report_viz.yaml: validation.manual_intervals,
chosen before looking at automated counts) the script renders time-space diagrams of moving
(background-subtracted) points along the road axis plus BEV contact sheets (1 panel / s) WITHOUT any
automated boxes. A human/agent counts the vehicles crossing the counting line per direction from those
images and records them in data/processed/manual_counts.json; this script then compares them with
outputs/traffic_analytics/crossing_events.csv. Counting accuracy is reported ONLY for those intervals.

Outputs: outputs/reports/16_validation_report.md / .json, outputs/visualizations/views/manual/*.png
"""
import _bootstrap  # noqa: F401
import argparse
import math
import warnings

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from lidartg import paths, status  # noqa: E402
from lidartg import report as rp  # noqa: E402
from lidartg import report_viz as rv  # noqa: E402
from lidartg.common import save_json, setup_logging  # noqa: E402
from lidartg.frames import FrameStore  # noqa: E402

warnings.filterwarnings("ignore", category=RuntimeWarning)
SCRIPT = "16_validate.py"
PHASE = 15
MANUAL_JSON = "data/processed/manual_counts.json"
MANUAL_DIR = "outputs/visualizations/views/manual"
OUT_JSON = "outputs/reports/16_validation_report.json"
OUT_MD = "outputs/reports/16_validation_report.md"


def na(reason):
    return {"status": "not available", "reason": reason}


def wrap(d):
    return d if np.isfinite(d) else None


def q(x, p):
    x = pd.to_numeric(pd.Series(np.asarray(x).ravel()), errors="coerce").to_numpy(float)
    x = x[np.isfinite(x)]
    return float(np.percentile(x, p)) if len(x) else None


def road_frame(rm):
    ax = np.asarray(rm["axis"], float)
    lat = np.asarray(rm.get("lateral", [-ax[1], ax[0]]), float)
    org = np.asarray(rm.get("origin", [0, 0]), float)
    return ax, lat, org


# ================================================================ sections
def sec_decoded(S, checks):
    m = S.meta
    us = m[m.usable]
    dt = np.diff(m.sensor_ts.to_numpy())
    res = {"status": "ok", "frames": len(m), "usable_frames": int(m.usable.sum()),
           "valid_points_per_frame": {"median": float(us.valid_points.median()), "p1": q(us.valid_points, 1),
                                      "min": int(us.valid_points.min()), "max": int(us.valid_points.max())},
           "frame_interval_s": {"median": float(np.median(dt)), "min": float(dt.min()), "max": float(dt.max())},
           "temperature_c": [int(m.temperature_c.min()), int(m.temperature_c.max())],
           "duration_s": float(m.sensor_ts.iloc[-1] - m.sensor_ts.iloc[0])}
    dec = rp.load("outputs/reports/04_decode_summary.json")
    if dec:
        res["packets_missing"] = dec.get("packets_missing")
        res["direction_mismatch_packets"] = dec.get("direction_mismatch_packets")
    val = rp.load("outputs/reports/04_decode_validation.json")
    if val:
        res["range_percentiles_m"] = val.get("range_percentiles_m")
    checks.append(("decoded: >= 99% of frames usable", res["usable_frames"] >= 0.99 * res["frames"],
                   f"{res['usable_frames']}/{res['frames']}"))
    checks.append(("decoded: sensor timestamps strictly increasing at ~10 Hz",
                   bool(dt.min() > 0 and abs(np.median(dt) - 0.1) < 0.002), f"median dt {np.median(dt):.4f} s, min {dt.min():.4f}"))
    checks.append(("decoded: usable frames have >= 15k valid points (p1)", res["valid_points_per_frame"]["p1"] >= 15000,
                   f"p1 = {res['valid_points_per_frame']['p1']:.0f}"))
    return res


def sec_ground(checks):
    g = rp.load("outputs/reports/08_ground_segmentation.json")
    if not g:
        return na(str(g))
    cal = g.get("calibration", {})
    res = {"status": "ok", "height_m": cal.get("height_m"), "pitch_deg": cal.get("pitch_deg"),
           "roll_deg": cal.get("roll_deg"), "inlier_rmse_m": cal.get("inlier_rmse_m"),
           "imu_pitch_diff_deg": g.get("imu_pitch_diff_deg"),
           "segmentation_params": rp.get(g, "segmentation", "params"),
           "bg_ground_recall": rp.get(g, "segmentation", "bg_ground_recall"),
           "foreground_px_labelled_ground_median": rp.get(g, "segmentation", "foreground_px_labelled_ground_median"),
           }
    uc = [c_ for c_ in g.get("checks", []) if isinstance(c_, dict)]
    res["upstream_checks_passed"] = f"{sum(bool(c_.get('ok')) for c_ in uc)}/{len(uc)}"
    failed = [c_.get("name") for c_ in uc if not c_.get("ok")]
    if failed:
        res["upstream_checks_failed"] = failed
    return res


def sample_det_frames(det, n):
    fr = np.sort(det.frame.unique())
    if len(fr) <= n:
        return fr
    return fr[np.linspace(0, len(fr) - 1, n).astype(int)]


def sec_points_vs_boxes(S, out, c, checks):
    """Ground-removal preservation + box-vs-point fit residuals on sampled frames."""
    det = out.detections
    if det is None:
        return na("outputs/detections/detections.csv missing"), na("outputs/detections/detections.csv missing")
    try:
        from lidartg import ground as gmod
        grid = gmod.GroundGrid.load()
        gp = rp.get(rp.load("outputs/reports/08_ground_segmentation.json"), "segmentation", "params") or {}
    except Exception as e:  # noqa: BLE001
        grid, gp = None, {}
        gmod = None
        warn = f"A2 ground segmentation unavailable ({e}); using height threshold"
    else:
        warn = None
    R, t, lbl = rv.level_transform()
    fgc = rv.cfg().get("foreground", {})
    fg = rv.Foreground(S, fgc.get("n_background_frames", 300), fgc.get("min_range_drop_m", 0.6))
    near = c.get("near_ground_z_m", 0.15)
    mg = c.get("box_margin_m", 0.3)
    rows = []
    for f in sample_det_frames(det, c.get("sample_frames", 80)):
        fr = S.frame(int(f))
        P = rv.apply(R, t, fr.xyz)
        if gmod is not None:
            isg = gmod.segment_ground(P, grid, **{k: gp[k] for k in ("base", "slope", "max_thr", "below") if k in gp})
            hag = gmod.height_above_ground(P, grid)
        else:
            hag = P[:, 2]
            isg = hag <= 0.25
        mov = fg.mask(fr)
        for d in det[det.frame == f].itertuples(index=False):
            cy_, sy_ = math.cos(d.yaw), math.sin(d.yaw)
            dx, dy = P[:, 0] - d.cx, P[:, 1] - d.cy
            u, v = dx * cy_ + dy * sy_, -dx * sy_ + dy * cy_
            top = d.cz + d.h / 2
            foot = (np.abs(u) <= d.l / 2 + mg) & (np.abs(v) <= d.w / 2 + mg) & (P[:, 2] <= top + 0.3)
            if foot.sum() < 3:
                continue
            ng = foot & ~isg
            inside = foot & (np.abs(u) <= d.l / 2 + 0.1) & (np.abs(v) <= d.w / 2 + 0.1) & (P[:, 2] >= d.cz - d.h / 2 - 0.1)
            mv = foot & mov & (hag > -0.3)
            row = dict(frame=int(f), det_id=int(d.det_id), n_foot=int(foot.sum()),
                       frac_foot_ground=float(isg[foot].mean()),
                       frac_near_ground=float((hag[foot] < near).mean()),
                       moving_pts=int(mv.sum()),
                       moving_labelled_ground=float(isg[mv].mean()) if mv.sum() else np.nan,
                       truncated=bool(getattr(d, "truncated", False)))
            if ng.sum() >= 5:
                uu, vv = u[ng], v[ng]
                row.update(l_res=d.l - (np.percentile(uu, 98) - np.percentile(uu, 2)),
                           w_res=d.w - (np.percentile(vv, 98) - np.percentile(vv, 2)),
                           h_res=top - np.percentile(P[ng, 2], 98),
                           inside_frac=float(inside[ng].mean()))
            rows.append(row)
    df = pd.DataFrame(rows)
    if df.empty:
        return na("no detection had >= 3 points in its footprint in the sampled frames"), na("no points")
    gr = {"status": "ok", "frame_label": lbl, "n_detections_sampled": len(df), "n_frames_sampled": int(df.frame.nunique()),
          "moving_points_in_boxes_labelled_ground": {"median": q(df.moving_labelled_ground, 50),
                                                     "p90": q(df.moving_labelled_ground, 90),
                                                     "mean_weighted": float(np.nansum(df.moving_labelled_ground * df.moving_pts) /
                                                                            max(df.moving_pts.sum(), 1))},
          "footprint_points_near_ground_frac": {"median": q(df.frac_near_ground, 50), "p90": q(df.frac_near_ground, 90)},
          "detections_mostly_ground_frac": float((df.frac_foot_ground > 0.5).mean()),
          "note": warn or "A2 ground segmentation (lidartg.ground.segment_ground with 08 params) applied to sampled frames; "
                          "moving points = background-subtracted pixels (range < median background - drop)"}
    w = gr["moving_points_in_boxes_labelled_ground"]["mean_weighted"]
    checks.append(("ground removal keeps vehicle points: <= 10% of moving points inside detection boxes labelled ground",
                   w <= 0.10, f"{100 * w:.1f}%"))
    fit = df.dropna(subset=["l_res"]) if "l_res" in df else pd.DataFrame()
    if fit.empty:
        bx = na("no detections with >= 5 non-ground points")
    else:
        bx = {"status": "ok", "n": len(fit),
              "length_residual_m": {"median": q(fit.l_res, 50), "p10": q(fit.l_res, 10), "p90": q(fit.l_res, 90)},
              "width_residual_m": {"median": q(fit.w_res, 50), "p10": q(fit.w_res, 10), "p90": q(fit.w_res, 90)},
              "height_residual_m": {"median": q(fit.h_res, 50), "p10": q(fit.h_res, 10), "p90": q(fit.h_res, 90)},
              "non_ground_points_inside_box_frac": {"median": q(fit.inside_frac, 50), "p10": q(fit.inside_frac, 10)},
              "definition": "residual = box extent - (p98 - p2) extent of non-ground points in the box footprint "
                            f"(+{mg} m margin) along the box axes; positive = box larger than points"}
        checks.append(("boxes enclose their points: median fraction of footprint non-ground points inside the box >= 0.8",
                       bx["non_ground_points_inside_box_frac"]["median"] >= 0.8,
                       f"{bx['non_ground_points_inside_box_frac']['median']:.2f}"))
    save_json(df.to_dict("records"), "outputs/reports/16_validation_box_samples.json")
    return gr, bx


def sec_detection_consistency(S, out, c, checks):
    det = out.detections
    if det is None:
        return na("outputs/detections/detections.csv missing")
    per = det.groupby("frame").size().reindex(S.usable(), fill_value=0)
    res = {"status": "ok", "detections_total": len(det), "frames_with_detections": int((per > 0).sum()),
           "per_frame": {"mean": float(per.mean()), "median": float(per.median()), "max": int(per.max())},
           "frame_to_frame_abs_change": {"median": float(per.diff().abs().median()),
                                         "p95": float(per.diff().abs().quantile(0.95))},
           "class_counts": det["cls"].value_counts().to_dict() if "cls" in det else None,
           "truncated_frac": float(det["truncated"].mean()) if "truncated" in det else None}
    ts = out.track_states
    if ts is not None and "det_id" in ts:
        m = ts[ts.det_id >= 0].merge(det[["det_id", "cx", "cy", "l", "w", "h"]], on="det_id", suffixes=("", "_det"))
        if len(m):
            r = np.hypot(m.x - m.cx, m.y - m.cy)
            res["detection_vs_track_filtered_residual_m"] = {"median": q(r, 50), "p90": q(r, 90), "n": len(m)}
            g = m.groupby("track_id")
            cv = (g.l_det.std() / g.l_det.median()).dropna()
            res["per_track_length_cv"] = {"median": q(cv, 50), "p90": q(cv, 90), "tracks": len(cv)}
            checks.append(("detections consistent with tracks: median det-to-filtered residual <= "
                           f"{c.get('max_ok_det_jitter_m', 1.5)} m", q(r, 50) <= c.get("max_ok_det_jitter_m", 1.5),
                           f"{q(r, 50):.2f} m"))
    return res


def sec_id_stability(out, c, checks):
    s = out.tracks_summary
    if s is None:
        return na("outputs/tracking/tracks_summary.csv missing")
    conf = s[s.confirmed.astype(bool)] if "confirmed" in s else s
    res = {"status": "ok", "tracks_total": len(s), "tracks_confirmed": len(conf),
           "confirmed_duration_s": {"median": q(conf.duration_s, 50), "p10": q(conf.duration_s, 10), "p90": q(conf.duration_s, 90)},
           "confirmed_shorter_than_1s_frac": float((conf.duration_s < 1.0).mean()) if len(conf) else None,
           "confirmed_disp_m": {"median": q(conf.disp_m, 50), "p90": q(conf.disp_m, 90)}}
    # fragmentation candidates: a confirmed track ends and another starts soon after, nearby
    mg, md = c.get("frag_max_gap_s", 1.5), c.get("frag_max_dist_m", 4.0)
    cand = []
    st = conf.sort_values("t_first")
    starts = st[["track_id", "t_first", "x_first", "y_first"]].to_numpy()
    for r in conf.itertuples(index=False):
        dt = starts[:, 1] - r.t_last
        sel = (dt > 0) & (dt <= mg)
        if not sel.any():
            continue
        spd = r.median_speed if np.isfinite(r.median_speed) else 0.0
        dist = np.hypot(starts[sel, 2] - r.x_last, starts[sel, 3] - r.y_last)
        ok = dist <= md + spd * dt[sel]
        for k in np.flatnonzero(ok):
            cand.append((int(r.track_id), int(starts[sel][k, 0]), float(dt[sel][k]), float(dist[k])))
    res["fragmentation_candidates"] = len(cand)
    res["fragmentation_candidate_rate"] = len(cand) / max(len(conf), 1)
    res["fragmentation_examples"] = cand[:15]
    res["definition"] = (f"candidate = confirmed track ending and another confirmed track starting within {mg} s and "
                         f"within {md} m + speed*gap of its last position (possible ID switch/fragmentation; "
                         "A5's linking step may merge these before counting)")
    td = out.track_direction
    if td is not None:
        lk = [k for k in td.columns if "link" in k or "merged" in k or "group" in k]
        res["linking_columns_in_track_direction"] = lk
    return res


def sec_road(out, c, checks):
    rm, s = out.road_model, out.tracks_summary
    if not rm:
        return na("outputs/traffic_analytics/road_model.json missing")
    if s is None:
        return na("tracks_summary.csv missing")
    ax, lat, org = road_frame(rm)
    conf = s[(s.confirmed.astype(bool)) & (s.disp_m > 8)]
    v = np.c_[conf.x_last - conf.x_first, conf.y_last - conf.y_first]
    n = np.linalg.norm(v, axis=1)
    ang = np.degrees(np.arccos(np.clip(np.abs(v @ ax) / np.maximum(n, 1e-9), 0, 1)))
    res = {"status": "ok", "axis": rm["axis"], "axis_angle_deg_level_xy": math.degrees(math.atan2(ax[1], ax[0])),
           "n_tracks_disp_gt_8m": len(conf),
           "track_vs_axis_angle_deg": {"median": q(ang, 50), "p90": q(ang, 90),
                                       "within_20deg_frac": float((ang <= 20).mean()) if len(ang) else None},
           "counting_line_s": rm.get("counting_line_s"), "lanes": rm.get("lanes"),
           "direction_labels": rm.get("direction_labels"),
           "entry_exit_status": (rm.get("entry_exit") or {}).get("status", "unconfirmed (no entry_exit in road_model)")}
    if len(ang):
        checks.append((f"road axis agrees with trajectories: median angle <= {c.get('max_ok_road_angle_deg', 12)} deg",
                       q(ang, 50) <= c.get("max_ok_road_angle_deg", 12), f"{q(ang, 50):.1f} deg over {len(ang)} tracks"))
    return res


def sec_direction(out, c, checks):
    td, s, rm = out.track_direction, out.tracks_summary, out.road_model
    if td is None or s is None or not rm:
        return na("track_direction.csv / tracks_summary.csv / road_model.json missing")
    ax, lat, org = road_frame(rm)
    m = td.merge(s, on="track_id", how="left")
    res = {"status": "ok", "direction_counts_tracks": td.direction.astype(str).value_counts().to_dict()}
    ab = m[m.direction.astype(str).isin(["A", "B"])].dropna(subset=["x_first"])
    if len(ab):
        ds = np.c_[ab.x_last - ab.x_first, ab.y_last - ab.y_first] @ ax
        ok = np.where(ab.direction.astype(str) == "A", ds > 0, ds < 0)
        res["displacement_sign_consistency"] = float(ok.mean())
        res["n_moving_classified"] = len(ab)
        checks.append((f"direction labels agree with displacement along the axis (>= {c.get('min_direction_consistency', 0.95)})",
                       ok.mean() >= c.get("min_direction_consistency", 0.95), f"{ok.mean():.3f} of {len(ab)}"))
        lanes = rm.get("lanes") or []
        if lanes:
            mid = np.c_[(ab.x_first + ab.x_last) / 2, (ab.y_first + ab.y_last) / 2] - org
            d = mid @ lat
            lane_dir = []
            for di in d:
                hit = [ln.get("direction") for ln in lanes if ln.get("d_min", -1e9) <= di <= ln.get("d_max", 1e9)]
                lane_dir.append(hit[0] if hit else None)
            lane_dir = np.array(lane_dir, dtype=object)
            has = lane_dir != None  # noqa: E711
            if has.any():
                res["lane_side_consistency"] = float((lane_dir[has] == ab.direction.astype(str).to_numpy()[has]).mean())
                res["lane_side_note"] = "fraction of A/B tracks whose mid-trajectory lateral offset lies in a lane of the same direction"
    return res


def sec_counting(out, c, checks):
    ce = out.crossing_events
    if ce is None:
        return na("outputs/traffic_analytics/crossing_events.csv missing")
    res = {"status": "ok", "crossings_total": len(ce), "by_direction": ce.direction.astype(str).value_counts().to_dict()}
    gcol = next((c_ for c_ in ("road_user_group", "group") if c_ in ce), None)
    if gcol:
        res["by_direction_group"] = pd.crosstab(ce.direction.astype(str), ce[gcol].astype(str)).to_dict("index")
    if "category" in ce:
        res["by_direction_category"] = pd.crosstab(ce.direction.astype(str), ce.category.astype(str)).to_dict("index")
    dup = ce.track_id.value_counts()
    res["tracks_counted_more_than_once"] = int((dup > 1).sum())
    checks.append(("no track counted more than once at the counting line", (dup > 1).sum() == 0,
                   f"{int((dup > 1).sum())} tracks with >1 crossing"))
    tc = rv.first_col(ce, "t_cross", "t")
    near = 0
    for d, g in ce.groupby("direction"):
        g = g.sort_values(tc)
        dt = np.diff(g[tc].to_numpy(float))
        same_lane = (g["lane"].to_numpy()[1:] == g["lane"].to_numpy()[:-1]) if "lane" in g else np.ones(len(dt), bool)
        near += int(((dt < 0.5) & same_lane).sum())
    res["near_simultaneous_same_lane_pairs_lt_0_5s"] = near
    res["near_simultaneous_note"] = ("pairs of crossings in the same direction+lane < 0.5 s apart: physically implausible "
                                     "for distinct vehicles -> likely duplicates (reported, not removed)")
    if "speed_mps" in ce:
        sp = ce.speed_mps.astype(float)
        res["crossing_speed_mps"] = {"median": q(sp, 50), "p5": q(sp, 5), "p95": q(sp, 95),
                                     "over_limit_frac": float((sp > c.get("max_ok_speed_mps", 45)).mean())}
        checks.append((f"crossing speeds plausible (< {c.get('max_ok_speed_mps', 45)} m/s for >= 99%)",
                       (sp > c.get("max_ok_speed_mps", 45)).mean() <= 0.01, f"p95 {q(sp, 95):.1f} m/s"))
    cj = out.counts
    if cj:
        res["counts_json"] = cj
    return res


def sec_size(out, c, checks):
    vc = out.vehicle_classes
    if vc is None:
        return na("outputs/traffic_analytics/vehicle_classes.csv missing")
    lc, wc, hc = rv.first_col(vc, "l", "l_used", "length"), rv.first_col(vc, "w", "w_used", "width"), \
        rv.first_col(vc, "h", "h_used", "height")
    res = {"status": "ok", "category_counts_tracks": vc.category.astype(str).value_counts().to_dict(), "per_category": {}}
    if lc and wc and hc:
        for k, g in vc.groupby(vc.category.astype(str)):
            res["per_category"][k] = {f"{x}_median": q(g[col], 50) for x, col in (("l", lc), ("w", wc), ("h", hc))}
            res["per_category"][k].update({f"{x}_p10_p90": [q(g[col], 10), q(g[col], 90)] for x, col in (("l", lc), ("h", hc))})
        bad = (vc[lc] > c.get("max_ok_size_l_m", 22)) | (vc[wc] > 3.5) | (vc[hc] > 4.8) | (vc[lc] < 0.3) | (vc[hc] < 0.3)
        res["implausible_size_frac"] = float(bad.mean())
        res["implausible_definition"] = f"l > {c.get('max_ok_size_l_m', 22)} m or w > 3.5 m or h > 4.8 m or l/h < 0.3 m"
        checks.append((f"size plausibility: <= {100 * c.get('max_implausible_size_frac', 0.05):.0f}% implausible boxes",
                       bad.mean() <= c.get("max_implausible_size_frac", 0.05), f"{100 * bad.mean():.1f}%"))
    if "confidence" in vc:
        res["confidence_levels"] = vc.confidence.astype(str).value_counts().to_dict()
    if "road_user_group" in vc:
        res["group_counts_tracks"] = vc.road_user_group.astype(str).value_counts().to_dict()
    return res


def sec_headway(out, c, checks):
    gt, sm = out.gap_timeseries, out.tg_summary
    if gt is None and not sm:
        return na("outputs/tailgating_events/gap_timeseries.csv and summary.json missing")
    res = {"status": "ok"}
    if sm:
        res["summary_keys"] = list(sm.keys())[:40]
        for k in ("reference_point", "reference", "gap_definition", "headway_definition", "preliminary"):
            if k in sm:
                res[k] = sm[k]
    if gt is not None:
        gc = rv.first_col(gt, "gap_m", "spacing_m", "gap")
        hc = rv.first_col(gt, "time_gap_s", "headway_s", "time_headway_s", "headway")
        vc = rv.first_col(gt, "follow_v", "follow_speed", "follow_speed_mps", "v_follow", "speed_follow", "follower_speed")
        res["columns"] = list(gt.columns)
        res["n_rows"] = len(gt)
        if gc:
            res["negative_gap_frac_all"] = float((gt[gc] < -0.5).mean())
            if "configuration" in gt:
                res["configuration_counts"] = gt.configuration.astype(str).value_counts().to_dict()
                inl = gt[gt.configuration.astype(str) == "in_line"]
                fr = float((inl[gc] < -0.5).mean()) if len(inl) else 0.0
                res["negative_gap_frac_in_line"] = fr
                res["negative_gap_note"] = ("negative gaps are physically possible for staggered / side-by-side pairs "
                                            "(mixed traffic, two-wheelers) but not for in-line pairs")
                checks.append(("headway: in-line pairs never overlap (gap < -0.5 m for <= 1% of in-line samples)",
                               fr <= 0.01, f"{100 * fr:.2f}% of {len(inl)} in-line samples"))
        f2f, ll_ = rv.first_col(gt, "f2f_m"), rv.first_col(gt, "lead_len")
        if gc and f2f and ll_:
            dd = gt[gc] - (gt[f2f] - gt[ll_])
            res["gap_minus_(front_to_front_minus_lead_length)_m"] = {"median": q(dd, 50), "p99_abs": q(np.abs(dd), 99)}
            checks.append(("headway reference points: gap = front-to-front distance - leader length (rear of leader to "
                           "front of follower) within 5 cm for 99% of samples", q(np.abs(dd), 99) <= 0.05,
                           f"p99 |diff| {q(np.abs(dd), 99):.3f} m"))
        if gc and hc and vc:
            v = gt[vc].astype(float)
            ok = v > 1.0
            rel = (gt[hc][ok] - gt[gc][ok] / v[ok]) / gt[hc][ok].abs().clip(lower=0.1)
            res["headway_vs_gap_over_follower_speed"] = {"median_rel_diff": q(rel, 50), "p90_abs_rel_diff": q(np.abs(rel), 90),
                                                        "n": int(ok.sum())}
            checks.append(("headway reference points: time gap = gap / follower speed (median relative diff <= 5%)",
                           abs(q(rel, 50)) <= 0.05, f"median rel diff {q(rel, 50):.3f}, p90 |rel| {q(np.abs(rel), 90):.3f}"))
            res["reference_point_note"] = ("headway compared with gap / follower speed at the same sample: agreement means "
                                           "gap and headway use the same reference points (rear of lead / front of follower)")
        # gap vs centre spacing - half lengths (if positions present)
        cs = rv.first_col(gt, "centre_spacing_m", "center_spacing_m", "spacing_centre_m")
        ll, lf = rv.first_col(gt, "lead_l", "l_lead"), rv.first_col(gt, "follow_l", "l_follow")
        if gc and cs and ll and lf:
            d = gt[gc] - (gt[cs] - (gt[ll] + gt[lf]) / 2)
            res["gap_minus_bumper_to_bumper_m"] = {"median": q(d, 50), "p90_abs": q(np.abs(d), 90)}
    return res


# ======================================================== manual verification
def prepare_manual(S, out, c, log):
    rm = out.road_model
    if not rm:
        raise FileNotFoundError("road_model.json is required for manual verification images (counting line)")
    fgc = rv.cfg().get("foreground", {})
    fg = rv.Foreground(S, fgc.get("n_background_frames", 300), fgc.get("min_range_drop_m", 0.6))
    trel = S.meta.t_rel_s.to_numpy()
    us = set(S.usable().tolist())
    s0 = rm.get("counting_line_s")
    lanes = rm.get("lanes") or []
    made = []
    for k, (a, b) in enumerate(c.get("manual_intervals", []), 1):
        iid = f"I{k}"
        fr = [i for i in range(int(np.searchsorted(trel, a)), int(np.searchsorted(trel, b))) if i in us]
        T, Ss, D = rv.time_space(S, fr, fg, rm)
        # panels per direction using lane lateral ranges (if any), else one panel
        groups = {}
        for ln in lanes:
            groups.setdefault(ln.get("direction", "?"), []).append((ln.get("d_min", -1e9), ln.get("d_max", 1e9)))
        if not groups:
            groups = {"all": [(-1e9, 1e9)]}
        nsplit = int(c.get("manual_timespace_split", 2))
        edges = np.linspace(a, b, nsplit + 1)
        ylo, yhi = c.get("manual_timespace_s_range", [-10.0, 4.0])
        imgs = []
        for dname, rngs in sorted(groups.items()):
            fig, axs = plt.subplots(nsplit, 1, figsize=(20, 4.6 * nsplit), squeeze=False)
            dsel = np.zeros(len(D), bool)
            for lo, hi in rngs:
                dsel |= (D >= lo) & (D <= hi)
            for ax, ta, tb in zip(axs[:, 0], edges[:-1], edges[1:]):
                sel = dsel & (T >= ta - 0.2) & (T <= tb + 0.2) & (Ss >= ylo - 1) & (Ss <= yhi + 1)
                sc = ax.scatter(T[sel], Ss[sel], s=1.2, c=D[sel], cmap="viridis", lw=0)
                if s0 is not None:
                    ax.axhline(s0, color="magenta", lw=1.0)
                ax.set_xlim(ta, tb)
                ax.set_ylim(ylo, yhi)
                ax.set_xticks(np.arange(ta, tb + 0.01, 0.5))
                ax.tick_params(axis="x", labelsize=8, rotation=90)
                ax.grid(alpha=0.4)
                ax.set_ylabel("s (m)")
                ax.set_title(f"{iid} [{ta:.1f}-{tb:.1f} s] direction-{dname} lanes (d in {[tuple(round(v, 1) for v in r) for r in rngs]}); "
                             f"A: s increases with time, B: s decreases; magenta = counting line s0={s0}", fontsize=10)
                plt.colorbar(sc, ax=ax, label="lateral d (m)", pad=0.01)
            axs[-1, 0].set_xlabel("time since capture start (s)")
            fig.tight_layout()
            pp = f"{MANUAL_DIR}/{iid}_timespace_{dname}.png"
            fig.savefig(paths.out_path(pp), dpi=80)
            plt.close(fig)
            imgs.append(pp)
        step = int(round(c.get("manual_sheet_step_s", 1.0) * 10))
        sheet_frames = fr[::step]
        p2 = f"{MANUAL_DIR}/{iid}_sheet.png"
        rv.contact_sheet(S, sheet_frames, p2, fg, rm, ncols=6, x_lim=c.get("manual_bev_x_lim", [0, 18]),
                         y_lim=c.get("manual_bev_y_lim", [-20, 12]),
                         title=f"{iid}: {a:.0f}-{b:.0f} s, one panel per {c.get('manual_sheet_step_s', 1.0)} s (no automated boxes)")
        made.append({"id": iid, "t_start_s": a, "t_end_s": b, "frames": [fr[0], fr[-1]], "images": imgs + [p2]})
        log.info("manual images %s: %s", iid, made[-1])
    save_json({"intervals": made, "road_model_used": rm}, f"{MANUAL_DIR}/intervals.json")
    return made


def sec_manual(S, out, c, checks):
    man = rp.load(MANUAL_JSON)
    if not man:
        return na(f"{MANUAL_JSON} not yet written (manual counting not done)")
    ce = out.crossing_events
    if ce is None:
        return {"status": "partial", "manual": man, "reason": "crossing_events.csv missing -> no comparison"}
    t0 = float(S.meta.sensor_ts.iloc[0])
    tc = rv.first_col(ce, "t_cross", "t")
    rows = []
    for iv in man.get("intervals", []):
        if iv.get("manual_counts") is None:
            continue
        rows.append(rp.compare_interval(iv, ce, tcol=tc, tol=c.get("manual_match_tol_s", 1.5), t0=t0))
    if not rows:
        return {"status": "partial", "reason": "no interval has manual counts"}
    summ = rp.summarize_comparison(rows)
    rm_now = out.road_model or {}
    line_note = (f"manual counts read at s0 = {man.get('counting_line_s_used')} m; current road_model counting_line_s = "
                 f"{rm_now.get('counting_line_s')} m" + ("" if man.get("counting_line_s_used") == rm_now.get("counting_line_s")
                                                         else " -> MISMATCH: manual counts must be re-read at the current line"))
    if man.get("counting_line_s_used") != rm_now.get("counting_line_s"):
        checks.append(("manual counts use the current counting line", False, line_note))
    return {"status": "ok", "counting_line_note": line_note, "method": man.get("method"), "counted_by": man.get("counted_by"),
            "intervals": rows, "summary": summ,
            "time_reference": "manual and automatic times are seconds since the first frame's sensor_ts",
            "caveat": "manual counts come from visual inspection of rendered point-cloud images by one annotator; "
                      "uncertain cases are flagged in data/processed/manual_counts.json"}


# ======================================================================= md
def to_md(R, checks):
    L = ["# Phase 15 — Validation & QC report (16_validate.py)", "",
         f"_Generated {status.now_iso()} from the pipeline outputs; sections whose inputs are missing are marked "
         "**not available** with the reason._", "", "## Validation checks", "",
         rp.md_table([{"check": n, "result": "PASS" if ok else "FAIL", "detail": d} for n, ok, d in checks],
                     ["check", "result", "detail"]) if checks else "_no checks could be evaluated_\n"]

    def block(title, d, keys=None):
        L.append(f"## {title}\n")
        if not isinstance(d, dict) or d.get("status") == "not available":
            L.append(f"**not available** — {d.get('reason') if isinstance(d, dict) else d}\n")
            return
        flat = {}
        for k, v in d.items():
            if k == "status" or (keys and k not in keys):
                continue
            if isinstance(v, dict) and all(not isinstance(x, (dict, list)) for x in v.values()):
                for kk, vv in v.items():
                    flat[f"{k}.{kk}"] = vv
            elif isinstance(v, (list, dict)):
                flat[k] = str(v)[:300]
            else:
                flat[k] = v
        L.append(rp.kv_table(flat, 3))
    for title, k in [("1. Decoded point plausibility", "decoded"), ("2. Ground calibration / segmentation (A2)", "ground"),
                     ("3. Ground removal preserves vehicle points", "ground_preservation"),
                     ("4. Boxes vs points (fit residuals)", "box_fit"), ("5. Detection consistency", "detection_consistency"),
                     ("6. Track ID stability", "id_stability"), ("7. Road orientation vs trajectories", "road"),
                     ("8. Direction classification sanity", "direction"), ("9. Counting / duplicate checks", "counting"),
                     ("10. Size plausibility", "size"), ("11. Headway reference-point consistency", "headway")]:
        block(title, R.get(k, na("not computed")))
    L.append("## 12. Manual verification of counts (verified intervals only)\n")
    m = R.get("manual", {})
    if m.get("status") != "ok":
        L.append(f"**not available** — {m.get('reason')}\n")
    else:
        L.append(f"Method: {m.get('method')}\n\nCounted by: {m.get('counted_by')}\n")
        rows = []
        for r in m["intervals"]:
            for d, v in r["per_direction"].items():
                rows.append({"interval": r["interval"], "window (s)": f"{r['t_start_s']:.0f}–{r['t_end_s']:.0f}",
                             "direction": d, "manual": v["manual"], "uncertain (manual)": v["manual_uncertain"],
                             "automatic": v["automatic"], "matched (±tol)": v["matched"],
                             "missed by auto (t)": str(v["missed_by_auto"]), "extra in auto (t)": str(v["extra_in_auto"])})
        L.append(rp.md_table(rows))
        L.append("\nBy road-user group (manual group from point-cloud size/speed impression; automatic from crossing_events):\n")
        L.append(rp.md_table([{"group": g, **v} for g, v in m["summary"].get("by_group", {}).items()]))
        s = m["summary"]
        L.append(f"\n**Totals over the verified intervals only**: manual {s['manual']}, automatic {s['automatic']}, "
                 f"matched {s['matched']}; count accuracy {rp.fmt(s.get('count_accuracy_pct'), 1)} % "
                 f"(1 − |auto − manual| / manual); manual crossings found by the automation "
                 f"{rp.fmt(s.get('event_match_rate_manual_pct'), 1)} %; automatic crossings confirmed manually "
                 f"{rp.fmt(s.get('auto_events_confirmed_pct'), 1)} %. {s.get('manual_range_note', '')}. Scope: {s['scope']}. "
                 f"{m['caveat']}. {m.get('counting_line_note', '')}. Matching tolerance ±{rv.cfg().get('validation', {}).get('manual_match_tol_s', 1.5)} s; "
                 "automatic events are selected by their own crossing time, so crossings within ~1 s of a window edge can "
                 "fall on different sides of the edge.\n")
        L.append("Images used: " + ", ".join(f"`{p}`" for r in (rp.load(MANUAL_JSON) or {}).get("intervals", [])
                                              for p in r.get("images", [])) + "\n")
    return "\n".join(L) + "\n"


class _DryTask:
    def __getattr__(self, k):
        return lambda *a, **kw: print(f"[dry] {k}{a}") if k in ("check", "incomplete", "event") else None


@__import__("contextlib").contextmanager
def dry_task(*a, **kw):
    yield _DryTask()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prepare-manual", action="store_true", help="only render the manual-verification images")
    ap.add_argument("--zoom", type=float, nargs=3, metavar=("T0", "T1", "STEP"),
                    help="render a zoomed BEV contact sheet for [T0,T1) s every STEP s (ambiguous cases)")
    ap.add_argument("--dry", action="store_true", help="development run: do not touch project_status.json")
    a = ap.parse_args()
    log = setup_logging("16_validate")
    c = rv.cfg().get("validation", {})
    S = FrameStore()
    out = rv.Outputs()
    if a.zoom:
        t0_, t1_, st_ = a.zoom
        fgc = rv.cfg().get("foreground", {})
        fg = rv.Foreground(S, fgc.get("n_background_frames", 300), fgc.get("min_range_drop_m", 0.6))
        trel = S.meta.t_rel_s.to_numpy()
        us = set(S.usable().tolist())
        fr = [i for i in range(int(np.searchsorted(trel, t0_)), int(np.searchsorted(trel, t1_)), max(1, int(round(st_ * 10))))
              if i in us]
        p = f"{MANUAL_DIR}/zoom_{t0_:.1f}_{t1_:.1f}.png"
        rv.contact_sheet(S, fr, p, fg, out.road_model, ncols=5, x_lim=c.get("manual_bev_x_lim", [0, 18]),
                         y_lim=c.get("manual_bev_y_lim", [-20, 12]), title=f"zoom {t0_}-{t1_} s every {st_} s")
        print(p)
        return
    if a.prepare_manual:
        prepare_manual(S, out, c, log)
        return
    task = dry_task if a.dry else status.task
    with task(SCRIPT, PHASE, "Validation & QC of the whole pipeline + manual count verification",
                     inputs=list(out.FILES.values()) + list(out.JSONS.values()) + [MANUAL_JSON],
                     outputs=[OUT_MD, OUT_JSON]) as t:
        checks, R = [], {}
        steps = [("decoded", lambda: sec_decoded(S, checks)), ("ground", lambda: sec_ground(checks))]
        for k, fn in steps:
            R[k] = fn()
        t.progress(2, 12, "point-level checks on sampled frames", force=True)
        try:
            R["ground_preservation"], R["box_fit"] = sec_points_vs_boxes(S, out, c, checks)
        except Exception as e:  # noqa: BLE001
            log.exception("points vs boxes")
            R["ground_preservation"] = R["box_fit"] = na(f"error: {type(e).__name__}: {e}")
        for k, fn in [("detection_consistency", lambda: sec_detection_consistency(S, out, c, checks)),
                      ("id_stability", lambda: sec_id_stability(out, c, checks)), ("road", lambda: sec_road(out, c, checks)),
                      ("direction", lambda: sec_direction(out, c, checks)), ("counting", lambda: sec_counting(out, c, checks)),
                      ("size", lambda: sec_size(out, c, checks)), ("headway", lambda: sec_headway(out, c, checks)),
                      ("manual", lambda: sec_manual(S, out, c, checks))]:
            try:
                R[k] = fn()
            except Exception as e:  # noqa: BLE001
                log.exception(k)
                R[k] = na(f"error: {type(e).__name__}: {e}")
            t.progress(len(R), 12, f"section {k} done")
        R["checks"] = [{"name": n, "ok": bool(ok), "detail": d} for n, ok, d in checks]
        R["inputs_available"] = out.available()
        R["generated"] = status.now_iso()
        save_json(R, OUT_JSON)
        p = paths.out_path(OUT_MD)
        p.write_text(to_md(R, checks), encoding="utf-8")
        for n, ok, d in checks:
            t.check(n, ok, d)
        missing = [k for k, v in R.items() if isinstance(v, dict) and v.get("status") == "not available"]
        t.stat("validation_checks_passed", f"{sum(ok for _, ok, _ in checks)}/{len(checks)}")
        if R.get("manual", {}).get("status") == "ok":
            s = R["manual"]["summary"]
            t.stat("manual_vs_auto", {"manual": s["manual"], "automatic": s["automatic"], "matched": s["matched"]})
        if missing:
            t.incomplete("validation partial; not available: " + ", ".join(missing))
            t.event(f"validation partial (missing: {', '.join(missing)})", "warning")
        log.info("checks: %s", R["checks"])
        log.info("missing sections: %s", missing)


if __name__ == "__main__":
    main()
