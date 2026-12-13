"""Phase 5: data-quality analysis + evidence-based representative frame selection.

* Iterates every usable frame (chunked reads from the memory-mapped store):
  points/frame, valid fraction, range / intensity statistics, per-pixel no-return
  and foreground rates, consecutive-frame range change (temporal consistency).
* Foreground = pixel closer than the per-pixel temporal background (median range,
  same model as the ground fit) by max(0.5 m, 3 %); object points = foreground
  and 0.3-5 m above the local ground (lidartg.ground grid). Object points are
  clustered by BEV connected components (0.4 m cells); clusters that are
  >= 30 pts, >= 0.8 m high and >= 1.5 m long are "vehicle-like" (HEURISTIC).
* Representative frames (6 categories x 4, spread over the capture): empty road,
  single vehicle, multiple vehicles, large vehicle, entering/leaving the FOV
  (cluster at the first/last pixel columns), near-field vehicle (< 6 m, strong
  occlusion). Rendered with Open3D + matplotlib BEV (level frame).
* Preliminary road geometry from the object-occupancy map and frame-to-frame
  cluster centroid motion (level frame) - input for agent A5.

Usage: python scripts/06_analyze_frames.py
"""
import _bootstrap  # noqa: F401
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon
import numpy as np
import pandas as pd

from lidartg import geometry, paths, status, viz
from lidartg import ground as G
from lidartg import preprocess as PP
from lidartg.common import load_config, save_json, setup_logging
from lidartg.frames import FrameStore, GRID_COLS, GRID_ROWS

SCRIPT = "06_analyze_frames.py"
REPJ = "outputs/reports/06_representative_frames.json"
REPM = "outputs/reports/06_representative_frames.md"
VISD = "outputs/visualizations/06_representative"
VISQ = "outputs/visualizations/06_quality"
FRAMECSV = "data/processed/frame_analysis.csv"
CLUSTCSV = "data/processed/frame_clusters.csv"
BGNPY = "data/processed/background_range_median.npy"
BGRATE = "data/processed/background_valid_rate.npy"


def frame_objects(r, inten, S, bg, calib, grid, cfg):
    """Object points + clusters for one frame given its range image."""
    fg = PP.foreground_mask(r, bg, cfg["fg_margin_m"], cfg["fg_margin_rel"])
    pix = np.flatnonzero(fg)
    xyz = S.dirs[pix] * r[pix, None]
    P = xyz @ calib["R"].T + calib["t"]
    h = G.height_above_ground(P, grid)
    k = (h >= cfg["fg_min_height_m"]) & (h <= cfg["fg_max_height_m"])
    pix, P, h = pix[k], P[k], h[k]
    lab = PP.bev_components(P, cfg["bev_cell_m"], cfg["bev_x_range"], cfg["bev_y_range"],
                            cfg["cluster_min_points"])
    cl = PP.cluster_summary(P, h, lab, pix % GRID_COLS, cfg["edge_cols"], GRID_COLS)
    for c in cl:
        c["vehicle_like"] = bool(c["h95"] >= cfg["cluster_min_height_m"] and c["length"] >= cfg["cluster_min_length_m"])
        c["large"] = bool(c["vehicle_like"] and c["n"] >= cfg["large_min_points"] and (c["length"] >= cfg["large_length_m"] or c["h95"] >= cfg["large_height_m"]))
    return fg, pix, P, h, lab, cl


def main():
    log = setup_logging(SCRIPT)
    cfg = load_config("preprocessing")["analysis"]
    S = FrameStore()
    U = S.usable()
    with status.task(SCRIPT, phase=5, activity="Data-quality analysis + representative frame selection",
                     inputs=["data/extracted/frames/", "data/processed/ground_calibration.json"],
                     outputs=[REPJ, REPM, VISD + "/", FRAMECSV, CLUSTCSV]) as t:
        calib = geometry.load_calibration()
        grid = G.GroundGrid.load()
        bg_frames = U[::cfg["background_frame_step"]]
        bg, rate = G.background_range(S, bg_frames, "median", 0.5)
        np.save(paths.out_path(BGNPY), bg)
        np.save(paths.out_path(BGRATE), rate)
        t.event(f"Background model from {len(bg_frames)} frames saved ({(bg > 0).sum()} stable pixels)")

        # static-pixel range noise (temporal consistency of the static scene)
        Rb = np.stack([S.range_m(int(i)) for i in bg_frames])
        Rb[Rb == 0] = np.nan
        dev = np.abs(Rb - bg[None])
        with np.errstate(invalid="ignore"):
            static_pix = (bg > 0) & (np.nanmean(dev > 0.5, 0) < 0.02)
        mad = np.nanmedian(dev[:, static_pix], 0) * 1.4826
        noise = dict(static_pixels=int(static_pix.sum()), range_sigma_median_m=float(np.nanmedian(mad)),
                     range_sigma_p90_m=float(np.nanpercentile(mad, 90)))
        bgr = bg[static_pix]
        for lo, hi in [(0, 10), (10, 20), (20, 40), (40, 80)]:
            mm = (bgr >= lo) & (bgr < hi)
            noise[f"range_sigma_median_{lo}_{hi}m"] = float(np.nanmedian(mad[mm])) if mm.any() else None
        del Rb, dev
        log.info("static range noise: %s", noise)

        n_pix = GRID_COLS * GRID_ROWS
        noret = np.zeros(n_pix, np.int64)
        fgcnt = np.zeros(n_pix, np.int64)
        r_hist = np.zeros(141, np.int64)        # 0.5 m bins 0..70 m
        i_hist = np.zeros(256, np.int64)
        ocfg = cfg["occupancy_cell_m"]
        ox = np.arange(cfg["bev_x_range"][0], cfg["bev_x_range"][1] + ocfg, ocfg)
        oy = np.arange(cfg["bev_y_range"][0], cfg["bev_y_range"][1] + ocfg, ocfg)
        occ = np.zeros((len(ox) - 1, len(oy) - 1), np.int64)
        rows, crow = [], []
        prev_r, prev_i = None, None
        t0 = time.time()
        ch = cfg["chunk_frames"]
        for c0 in range(0, len(U), ch):
            ids = U[c0:c0 + ch]
            for i in ids:
                i = int(i)
                r = S.range_m(i)
                inten = np.asarray(S.inten[i])
                v = r > 0
                noret += ~v
                rv = r[v]
                r_hist += np.bincount(np.minimum((rv / 0.5).astype(int), 140), minlength=141)
                i_hist += np.bincount(inten[v], minlength=256)
                fg, pix, P, h, lab, cl = frame_objects(r, inten, S, bg, calib, grid, cfg)
                fgcnt += fg
                if len(P):
                    occ += np.histogram2d(P[:, 0], P[:, 1], [ox, oy])[0].astype(np.int64)
                if prev_i is not None and prev_i == i - 1:
                    both = v & (prev_r > 0)
                    dr = float(np.median(np.abs(r[both] - prev_r[both])))
                    flip = float(np.mean(v != (prev_r > 0)))
                else:
                    dr, flip = np.nan, np.nan
                prev_r, prev_i = r, i
                veh = [c for c in cl if c["vehicle_like"]]
                rows.append(dict(
                    frame=i, t_rel_s=float(S.meta.t_rel_s[i]), wall_ts=float(S.meta.wall_ts[i]),
                    n_points=int(v.sum()), valid_frac=float(v.mean()),
                    range_median=float(np.median(rv)), range_p95=float(np.percentile(rv, 95)),
                    range_max=float(rv.max()), intensity_mean=float(inten[v].mean()),
                    intensity_median=float(np.median(inten[v])),
                    n_fg_px=int(fg.sum()), n_obj_pts=int(len(P)), n_clusters=len(cl),
                    n_vehicle_like=len(veh), n_large=sum(c["large"] for c in veh),
                    n_edge=sum(c["touches_edge"] for c in veh),
                    max_len=max([c["length"] for c in veh], default=0.0),
                    max_h=max([c["h95"] for c in veh], default=0.0),
                    min_veh_range=min([c["min_range"] for c in veh], default=np.nan),
                    veh_pts=sum(c["n"] for c in veh),
                    med_abs_dr_prev=dr, validity_flip_prev=flip))
                for c in veh:
                    crow.append(dict(frame=i, t_rel_s=float(S.meta.t_rel_s[i]), **c))
            t.progress(min(c0 + ch, len(U)), len(U), f"analysed {min(c0 + ch, len(U))}/{len(U)} frames")
        log.info("analysed %d frames in %.1f s", len(rows), time.time() - t0)
        df = pd.DataFrame(rows)
        cdf = pd.DataFrame(crow)
        df.to_csv(paths.out_path(FRAMECSV), index=False)
        cdf.to_csv(paths.out_path(CLUSTCSV), index=False)
        t.stat("frames_processed", int(len(df)))
        t.check("all usable frames analysed", len(df) == len(U), f"{len(df)}/{len(U)}")
        t.check("points per frame consistent with decode (~23.5k)",
                20000 <= df.n_points.median() <= 27648, f"median {df.n_points.median():.0f}")

        # ---- road geometry (preliminary)
        road = road_geometry(cdf, cfg, log)
        road.update(occupancy_extent(occ, ox, oy, road))
        np.savez_compressed(paths.out_path("data/processed/object_occupancy_bev.npz"), occ=occ, x_edges=ox, y_edges=oy)
        t.event(f"Preliminary road axis {road['axis_angle_deg']:.1f} deg from +x (level frame), "
                f"{road['n_motion_vectors']} motion vectors")
        t.check("road direction evidence", road["n_motion_vectors"] >= 200,
                f"{road['n_motion_vectors']} frame-to-frame centroid displacements")

        # ---- selection
        sel = select_frames(df, cfg)
        t.check("15-30 representative frames selected", 15 <= len(sel) <= 30, f"{len(sel)} frames")
        t.check("all categories represented",
                all(any(s["category"] == c for s in sel) for c in CATS), str(sorted({s['category'] for s in sel})))

        # ---- quality plots + renders
        vis = quality_plots(df, noret / len(U), fgcnt / len(U), r_hist, i_hist, occ, ox, oy, road, cdf)
        for k_, s in enumerate(sel):
            s["renders"] = render_frame(S, s, bg, calib, grid, cfg)
            t.progress(k_ + 1, len(sel), f"rendered {k_ + 1}/{len(sel)} representative frames")
        vis.append(overview(S, sel, bg, calib, grid, cfg))

        noret_rate = noret / len(U)
        road.pop("_V", None)
        quality = dict(
            frames=int(len(df)), points_per_frame=desc(df.n_points), valid_frac=desc(df.valid_frac),
            range_median=desc(df.range_median), range_p95=desc(df.range_p95), range_max=desc(df.range_max),
            intensity_mean=desc(df.intensity_mean), intensity_median=desc(df.intensity_median),
            range_hist_0p5m=r_hist.tolist(), intensity_hist=i_hist.tolist(),
            pixel_noreturn=dict(mean=float(noret_rate.mean()), never_return=int((noret_rate == 1).sum()),
                                always_return=int((noret_rate == 0).sum()),
                                gt_50pct=int((noret_rate > 0.5).sum()),
                                by_row_band={f"rows_{a}_{a + 23}": float(noret_rate.reshape(GRID_ROWS, GRID_COLS)[a:a + 24].mean())
                                             for a in range(0, GRID_ROWS, 24)}),
            temporal=dict(consecutive_median_abs_dr_m=desc(df.med_abs_dr_prev.dropna()),
                          consecutive_validity_flip=desc(df.validity_flip_prev.dropna()),
                          static_scene_noise=noise),
            objects=dict(obj_pts=desc(df.n_obj_pts), vehicle_like_per_frame=desc(df.n_vehicle_like),
                         frames_empty=int(((df.n_clusters == 0) & (df.n_obj_pts <= cfg["empty_max_object_points"])).sum()),
                         frames_with_vehicle=int((df.n_vehicle_like > 0).sum()),
                         frames_multi=int((df.n_vehicle_like >= 2).sum()),
                         frames_large=int((df.n_large > 0).sum())))
        t.stat("points_per_frame_median", float(df.n_points.median()))
        rep = dict(method=__doc__, params=cfg, quality=quality, road_geometry_preliminary=road,
                   representative_frames=sel, frame_ids=[s["frame"] for s in sel],
                   outputs=dict(frame_csv=FRAMECSV, clusters_csv=CLUSTCSV, background=BGNPY, valid_rate=BGRATE),
                   visualisations=vis, checks=t.checks)
        save_json(rep, REPJ)
        write_md(rep)
        for o in [REPJ, REPM, FRAMECSV, CLUSTCSV, BGNPY]:
            t.output(o)


# Written after looking at the renders of the current run (update if the selection changes).
OBSERVATIONS = [
    "Static scene is very stable: median per-pixel range noise 0.7 cm (1.5 cm at 10-20 m, ~4-6 cm beyond 20 m); "
    "~23.5k points/frame with < 1 % variation; 2,982 pixels never return (lens-circle corners of the 144x192 "
    "grid and open sky at the top rows).",
    "Ground is observed only to ~15-20 m; a hedge/tree line (2-5 m high) runs diagonally from about (x=8, y=12) to "
    "(x=24, y=-20) (level frame) and its canopy overhangs the far lane around (x~8.5, y~0): sparse vegetation "
    "points there merge with vehicle clusters (we use p95 height, not max).",
    "The traffic is in two lanes close to the sensor (centroids mostly at x = 1-15 m). Object occupancy forms two "
    "parallel streaks at about -69.5 deg from +x; the far-lane streak continues to ~40 m along the axis "
    "(towards -y), where vehicles are too sparse (< 30 points) to form 'vehicle-like' clusters - detection "
    "thresholds must be range-adaptive (A3).",
    "Opposite motion per lane: near-lane (d ~ 3.3 m) clusters move along -axis (towards +y / sensor-left), far-lane "
    "(d ~ 7.1 m) clusters along +axis. Most displacement vectors are near-lane (-axis) movers.",
    "Typical car clusters look 1.7-4 m long, 0.5-1.7 m wide and ~1.4-1.6 m high: the sensor sees mainly the "
    "near side/roof, and near-lane vehicles occlude far-lane vehicles (visible as shadows in the BEVs) - box "
    "dimensions from single frames are partial; use per-track robust statistics (A3/A4/A5).",
    "Only one large vehicle (about 6.7 x 2.4 x 2.6 m, bus/truck-like) passes in the near field, at t ~ 143-148 s "
    "(frames ~1431-1475); frames 1445/1475 show it fully visible and leaving the FOV.",
    "Near-field vehicles (< 3 m) occlude large parts of the scene (f95, f1296, f1864) and the two static near-field "
    "objects at ~1-3 m cast permanent shadows; frames are otherwise complete (2999/3001 usable).",
]

CATS = ["empty", "single_vehicle", "multiple_vehicles", "large_vehicle", "entering_leaving_fov", "near_field_vehicle"]


def desc(s):
    s = pd.Series(s).astype(float)
    return dict(mean=float(s.mean()), std=float(s.std()), min=float(s.min()), p5=float(s.quantile(.05)),
                median=float(s.median()), p95=float(s.quantile(.95)), max=float(s.max()))


def select_frames(df, cfg):
    n = cfg["n_per_category"]
    cand = {
        "empty": ((df.n_clusters == 0) & (df.n_obj_pts <= cfg["empty_max_object_points"]), -df.n_obj_pts),
        "single_vehicle": ((df.n_vehicle_like == 1) & (df.n_large == 0) & (df.n_edge == 0)
                           & (df.min_veh_range > 6), df.veh_pts),
        "multiple_vehicles": (df.n_vehicle_like >= 2, df.n_vehicle_like * 1000 + df.veh_pts.clip(upper=999)),
        "large_vehicle": (df.n_large > 0, df.max_len),
        "entering_leaving_fov": ((df.n_edge > 0) & (df.n_vehicle_like <= 2), df.veh_pts),
        "near_field_vehicle": (df.min_veh_range < 6, df.veh_pts),
    }
    chosen, out = [], []
    T = df.t_rel_s.to_numpy()
    for cat in CATS:
        m, score = cand[cat]
        sub = df[m].assign(score=score[m])
        if sub.empty:
            continue
        edges = np.linspace(T.min(), T.max() + 1e-6, n + 1)
        for a, b in zip(edges[:-1], edges[1:]):
            s2 = sub[(sub.t_rel_s >= a) & (sub.t_rel_s < b)].sort_values("score", ascending=False)
            for _, r in s2.iterrows():
                if all(abs(r.t_rel_s - c) >= cfg["min_separation_s"] for c in chosen):
                    chosen.append(r.t_rel_s)
                    out.append(dict(frame=int(r.frame), category=cat, t_rel_s=float(r.t_rel_s),
                                    wall_ts=float(r.wall_ts), n_points=int(r.n_points), n_obj_pts=int(r.n_obj_pts),
                                    n_vehicle_like=int(r.n_vehicle_like), n_large=int(r.n_large),
                                    max_len=float(r.max_len), max_h=float(r.max_h),
                                    min_veh_range=None if np.isnan(r.min_veh_range) else float(r.min_veh_range),
                                    n_edge=int(r.n_edge)))
                    break
        # fill up (e.g. a category that occurs in a single event) by score, respecting the separation
        n_have = sum(o["category"] == cat for o in out)
        for _, r in sub.sort_values("score", ascending=False).iterrows():
            if n_have >= n:
                break
            if all(abs(r.t_rel_s - c) >= cfg["min_separation_s"] for c in chosen):
                chosen.append(r.t_rel_s)
                n_have += 1
                out.append(dict(frame=int(r.frame), category=cat, t_rel_s=float(r.t_rel_s),
                                wall_ts=float(r.wall_ts), n_points=int(r.n_points), n_obj_pts=int(r.n_obj_pts),
                                n_vehicle_like=int(r.n_vehicle_like), n_large=int(r.n_large),
                                max_len=float(r.max_len), max_h=float(r.max_h),
                                min_veh_range=None if np.isnan(r.min_veh_range) else float(r.min_veh_range),
                                n_edge=int(r.n_edge)))
    return out


def road_geometry(cdf, cfg, log):
    """Road axis from frame-to-frame centroid motion; extents from vehicle-like centroids."""
    res = dict(method="frame-to-frame nearest-centroid displacements of vehicle-like foreground clusters "
                      "(heuristic, preliminary); axis = doubled-angle mean of displacement directions")
    vec = []
    g = {f: d for f, d in cdf.groupby("frame")}
    for f, d in g.items():
        d2 = g.get(f + 1)
        if d2 is None:
            continue
        A = d[["cx", "cy"]].to_numpy()
        B = d2[["cx", "cy"]].to_numpy()
        D = np.linalg.norm(A[:, None] - B[None], axis=2)
        for a in range(len(A)):
            b = int(np.argmin(D[a]))
            if cfg["motion_min_m"] <= D[a, b] <= cfg["motion_max_m"] and np.argmin(D[:, b]) == a:
                vec.append((*A[a], *(B[b] - A[a])))
    V = np.array(vec)
    res["n_motion_vectors"] = int(len(V))
    if len(V) < 10:
        res["axis_angle_deg"] = float("nan")
        return res
    ang = np.arctan2(V[:, 3], V[:, 2])
    w = np.linalg.norm(V[:, 2:], axis=1)
    c2, s2 = np.average(np.cos(2 * ang), weights=w), np.average(np.sin(2 * ang), weights=w)
    axis_ang = 0.5 * np.arctan2(s2, c2)
    u = np.array([np.cos(axis_ang), np.sin(axis_ang)])
    if u[0] < 0:  # orient the axis towards +x for a stable convention
        u = -u
    lat = np.array([-u[1], u[0]])
    concentration = float(np.hypot(c2, s2))
    along = V[:, 2:] @ u
    C = cdf[["cx", "cy"]].to_numpy()
    s_c, d_c = C @ u, C @ lat
    sv, dv = V[:, :2] @ u, V[:, :2] @ lat
    pos, neg = along > 0, along < 0
    hist, edges = np.histogram(dv, bins=np.arange(np.floor(dv.min()), np.ceil(dv.max()) + 0.5, 0.5))
    res.update(
        axis_unit=u.tolist(), lateral_unit=lat.tolist(), axis_angle_deg=float(np.degrees(np.arctan2(u[1], u[0]))),
        direction_concentration=concentration,
        speed_mps_median=float(np.median(w) * 10.0),
        frac_moving_plus_axis=float(pos.mean()),
        lateral_offset_plus_movers=dict(median=float(np.median(dv[pos])) if pos.any() else None,
                                        p10=float(np.percentile(dv[pos], 10)) if pos.any() else None,
                                        p90=float(np.percentile(dv[pos], 90)) if pos.any() else None),
        lateral_offset_minus_movers=dict(median=float(np.median(dv[neg])) if neg.any() else None,
                                         p10=float(np.percentile(dv[neg], 10)) if neg.any() else None,
                                         p90=float(np.percentile(dv[neg], 90)) if neg.any() else None),
        longitudinal_extent_m=[float(np.percentile(s_c, 2)), float(np.percentile(s_c, 98))],
        lateral_extent_m=[float(np.percentile(d_c, 2)), float(np.percentile(d_c, 98))],
        moving_longitudinal_extent_m=[float(np.percentile(sv, 2)), float(np.percentile(sv, 98))],
        moving_lateral_extent_m=[float(np.percentile(dv, 5)), float(np.percentile(dv, 95))],
        lateral_hist_moving=dict(edges=edges.tolist(), counts=hist.tolist()),
        note="lateral offset d = p . lateral_unit (level frame, origin below sensor); s = p . axis_unit")
    res["_V"] = V
    log.info("road: %s", {k: v for k, v in res.items() if k not in ("_V", "lateral_hist_moving")})
    return res


def occupancy_extent(occ, ox, oy, road):
    """Along-axis extent of the object-occupancy streaks inside the moving-vehicle lateral band,
    per lane (split at the midpoint between +axis and -axis mover offsets)."""
    if "axis_unit" not in road:
        return {}
    u, lat = np.array(road["axis_unit"]), np.array(road["lateral_unit"])
    cx = 0.5 * (ox[:-1] + ox[1:])
    cy = 0.5 * (oy[:-1] + oy[1:])
    X, Y = np.meshgrid(cx, cy, indexing="ij")
    s_ = X * u[0] + Y * u[1]
    d_ = X * lat[0] + Y * lat[1]
    d0, d1 = road["moving_lateral_extent_m"]
    dp = road["lateral_offset_plus_movers"]["median"]
    dm = road["lateral_offset_minus_movers"]["median"]
    split = 0.5 * (dp + dm)
    out = {"occupancy_note": "object points accumulated over 300 s in 0.5 m cells; extent = s-range of 1 m bins "
                             "holding >= 0.5 % of the peak bin (includes distant vehicles too sparse to form "
                             "vehicle-like clusters)", "lane_split_d_m": float(split)}
    lanes = {"all": (d_ >= d0 - 1) & (d_ <= d1 + 1),
             "lane_minus_movers": (d_ >= d0 - 1) & (d_ < split) if dm < split else (d_ >= split) & (d_ <= d1 + 1),
             "lane_plus_movers": (d_ >= split) & (d_ <= d1 + 1) if dp >= split else (d_ >= d0 - 1) & (d_ < split)}
    sb = np.arange(np.floor(s_.min()), np.ceil(s_.max()) + 1, 1.0)
    for name, m in lanes.items():
        prof, _ = np.histogram(s_[m], sb, weights=occ[m])
        ok = np.flatnonzero(prof >= 0.005 * prof.max())
        out[f"occupancy_s_extent_{name}_m"] = [float(sb[ok.min()]), float(sb[ok.max() + 1])] if len(ok) else None
    return out


# ------------------------------------------------------------------ plotting
def quality_plots(df, noret, fgrate, r_hist, i_hist, occ, ox, oy, road, cdf):
    out = []

    def save(fig, name):
        p = paths.out_path(f"{VISQ}_{name}.png")
        fig.tight_layout()
        fig.savefig(p, dpi=85)
        plt.close(fig)
        out.append(str(p.relative_to(paths.PROJECT_ROOT)))

    fig, ax = plt.subplots(4, 1, figsize=(13, 10), sharex=True)
    ax[0].plot(df.t_rel_s, df.n_points, lw=0.6)
    ax[0].set_ylabel("valid points")
    ax[1].plot(df.t_rel_s, df.range_median, lw=0.6, label="median")
    ax[1].plot(df.t_rel_s, df.intensity_mean, lw=0.6, label="mean intensity")
    ax[1].legend()
    ax[2].plot(df.t_rel_s, df.n_obj_pts, lw=0.6)
    ax[2].set_ylabel("object points")
    ax[3].plot(df.t_rel_s, df.n_vehicle_like, lw=0.6)
    ax[3].set_ylabel("vehicle-like clusters\n(heuristic)")
    ax[3].set_xlabel("time (s)")
    save(fig, "timeseries")

    fig, ax = plt.subplots(1, 2, figsize=(15, 5))
    im = ax[0].imshow(noret.reshape(GRID_ROWS, GRID_COLS), origin="lower", cmap="magma", aspect="auto")
    plt.colorbar(im, ax=ax[0])
    ax[0].set_title("per-pixel no-return rate (row 0 = lowest elevation)")
    im = ax[1].imshow(fgrate.reshape(GRID_ROWS, GRID_COLS), origin="lower", cmap="viridis", aspect="auto",
                      vmax=max(np.percentile(fgrate, 99.5), 1e-3))
    plt.colorbar(im, ax=ax[1])
    ax[1].set_title("per-pixel foreground rate (closer than background)")
    for a in ax:
        a.set_xlabel("column")
        a.set_ylabel("row")
    save(fig, "pixel_rates")

    fig, ax = plt.subplots(1, 2, figsize=(14, 4.5))
    ax[0].bar(np.arange(141) * 0.5, r_hist, width=0.5)
    ax[0].set_yscale("log")
    ax[0].set_xlabel("range (m)")
    ax[0].set_title("range histogram (all usable frames)")
    ax[1].bar(np.arange(256), i_hist, width=1)
    ax[1].set_yscale("log")
    ax[1].set_xlabel("intensity")
    ax[1].set_title("intensity histogram")
    save(fig, "range_intensity_hist")

    fig, ax = plt.subplots(1, 2, figsize=(18, 8))
    im = ax[0].imshow(np.log10(occ + 1), origin="lower", extent=[oy[0], oy[-1], ox[0], ox[-1]], cmap="inferno",
                      aspect="equal")
    plt.colorbar(im, ax=ax[0], label="log10(object points + 1)")
    ax[0].set_title("Object-point occupancy over 300 s (level frame)")
    V = road.get("_V")
    if V is not None and len(V):
        sub = V[:: max(1, len(V) // 1500)]
        col = np.where(sub[:, 2:] @ np.array(road["axis_unit"]) > 0, "tab:red", "tab:blue")
        ax[1].quiver(sub[:, 1], sub[:, 0], sub[:, 3], sub[:, 2], color=col, angles="xy", scale_units="xy",
                     scale=0.5, width=0.002)
        u = np.array(road["axis_unit"])
        lat = np.array(road["lateral_unit"])
        s0, s1 = road["moving_longitudinal_extent_m"]
        d0, d1 = road["moving_lateral_extent_m"]
        corners = np.array([s0 * u + d0 * lat, s1 * u + d0 * lat, s1 * u + d1 * lat, s0 * u + d1 * lat])
        for a in ax:
            a.add_patch(Polygon(corners[:, ::-1], fill=False, ec="lime", lw=1.5, ls="--"))
        ax[1].set_title(f"centroid motion vectors x2 (red: +axis, blue: -axis); axis {road['axis_angle_deg']:.1f} deg "
                        "from +x\ngreen: p5-p95 moving-vehicle band (preliminary)")
    for a in ax:
        a.set_xlim(35, -45)
        a.set_ylim(-2, 50)
        a.set_aspect("equal")
        a.plot(0, 0, "c^", ms=10)
        a.set_xlabel("y (m, left)")
        a.set_ylabel("x (m, forward)")
    save(fig, "occupancy_road")
    return out


def frame_scene(S, i, bg, calib, grid, cfg):
    r = S.range_m(i)
    v = np.flatnonzero(r > 0)
    P = S.dirs[v] * r[v, None] @ calib["R"].T + calib["t"]
    h = G.height_above_ground(P, grid)
    fg, pix, Po, ho, lab, cl = frame_objects(r, np.asarray(S.inten[i]), S, bg, calib, grid, cfg)
    return P, h, Po, lab, cl


def draw_bev(ax, P, h, Po, lab, cl, title, lim=((25, -40), (-1, 50))):
    gm = h < 0.15
    ax.scatter(P[gm, 1], P[gm, 0], s=0.3, c="0.8")
    ax.scatter(P[~gm, 1], P[~gm, 0], s=0.3, c="0.45")
    if len(Po):
        cols = plt.get_cmap("tab10")(np.mod(np.maximum(lab, 0), 10))
        cols[lab < 0] = (0.9, 0.6, 0.6, 1)
        ax.scatter(Po[:, 1], Po[:, 0], s=1.5, c=cols)
    for c in cl:
        u = np.array([np.cos(c["yaw"]), np.sin(c["yaw"])])
        lt = np.array([-u[1], u[0]])
        m = lab == c["cluster"]
        xy = Po[m, :2] - [c["cx"], c["cy"]]
        s, d = xy @ u, xy @ lt
        cc = np.array([c["cx"], c["cy"]]) + np.array([[s.min(), d.min()], [s.max(), d.min()],
                                                       [s.max(), d.max()], [s.min(), d.max()]]) @ np.stack([u, lt])
        ax.add_patch(Polygon(cc[:, ::-1], fill=False, ec="r" if c["vehicle_like"] else "orange", lw=1))
        if c["vehicle_like"]:
            ax.text(c["cy"], c["cx"] + 1.0, f"{c['length']:.1f}x{c['width']:.1f}x{c['h95']:.1f}",
                    fontsize=7, color="r", ha="center")
    ax.plot(0, 0, "c^", ms=8)
    ax.set_xlim(*lim[0])
    ax.set_ylim(*lim[1])
    ax.set_aspect("equal")
    ax.set_title(title, fontsize=9)


def render_frame(S, s, bg, calib, grid, cfg):
    i = s["frame"]
    P, h, Po, lab, cl = frame_scene(S, i, bg, calib, grid, cfg)
    out = []
    fig, ax = plt.subplots(figsize=(11, 8))
    draw_bev(ax, P, h, Po, lab, cl, f"frame {i} - {s['category']} - t={s['t_rel_s']:.1f} s; light grey: ground, "
                                    "dark: static; colour: object clusters; box: L x W x H95 (m)")
    ax.set_xlabel("y (m, left)")
    ax.set_ylabel("x (m, forward)")
    p = paths.out_path(f"{VISD}/f{i:04d}_{s['category']}_bev.png")
    fig.tight_layout()
    fig.savefig(p, dpi=80)
    plt.close(fig)
    out.append(str(p.relative_to(paths.PROJECT_ROOT)))
    cols = np.where((h < 0.15)[:, None], np.array([[0.4, 0.4, 0.4]]), viz.colormap(h, 0, 4, "viridis"))
    geoms = [viz.make_pcd(P, cols)]
    if len(Po):
        geoms.append(viz.make_pcd(Po + [0, 0, 0.02], np.tile([[1.0, 0.15, 0.15]], (len(Po), 1))))
    for c in cl:
        if c["vehicle_like"]:
            geoms.append(viz.box_lineset([c["cx"], c["cy"], c["h95"] / 2], [c["length"], c["width"], c["h95"]],
                                         c["yaw"], (1, 1, 0)))
    p = paths.out_path(f"{VISD}/f{i:04d}_{s['category']}_o3d.png")
    try:
        viz.render_o3d(geoms, p, front=[-0.8, 0.15, 0.6], lookat=[10, -4, 0], up=[0, 0, 1], zoom=0.22,
                       size=(1200, 800), point_size=2.5)
        out.append(str(p.relative_to(paths.PROJECT_ROOT)))
    except Exception:
        pass
    return out


def overview(S, sel, bg, calib, grid, cfg):
    n = len(sel)
    nc = 6
    nr = int(np.ceil(n / nc))
    fig, axs = plt.subplots(nr, nc, figsize=(4 * nc, 3.6 * nr))
    for a in axs.ravel():
        a.axis("off")
    for a, s in zip(axs.ravel(), sel):
        a.axis("on")
        P, h, Po, lab, cl = frame_scene(S, s["frame"], bg, calib, grid, cfg)
        draw_bev(a, P, h, Po, lab, cl, f"f{s['frame']} {s['category']}", lim=((20, -35), (-1, 35)))
        a.tick_params(labelsize=6)
    p = paths.out_path(f"{VISD}/overview.png")
    fig.tight_layout()
    fig.savefig(p, dpi=70)
    plt.close(fig)
    return str(p.relative_to(paths.PROJECT_ROOT))


def write_md(rep):
    q = rep["quality"]
    r = rep["road_geometry_preliminary"]
    L = ["# Phase 5 - Data quality and representative frames (06_analyze_frames.py)", "",
         "## Data quality (all usable frames)", "",
         "| metric | mean | p5 | median | p95 | min | max |", "|---|---|---|---|---|---|---|"]
    for k in ["points_per_frame", "valid_frac", "range_median", "range_p95", "range_max", "intensity_mean",
              "intensity_median"]:
        d = q[k]
        L.append(f"| {k} | {d['mean']:.3f} | {d['p5']:.3f} | {d['median']:.3f} | {d['p95']:.3f} | {d['min']:.3f} | {d['max']:.3f} |")
    pn = q["pixel_noreturn"]
    tq = q["temporal"]
    L += ["", f"* frames analysed: {q['frames']}",
          f"* per-pixel no-return rate: mean {pn['mean']:.3f}; {pn['never_return']} pixels never return, "
          f"{pn['always_return']} always return, {pn['gt_50pct']} return in < 50 % of frames",
          f"* no-return rate by row band (row 0 = lowest elevation): " +
          ", ".join(f"{k}: {v:.2f}" for k, v in pn["by_row_band"].items()),
          f"* temporal consistency: consecutive-frame median |delta range| median "
          f"{tq['consecutive_median_abs_dr_m']['median'] * 100:.1f} cm; pixel validity flips between consecutive "
          f"frames: median {tq['consecutive_validity_flip']['median'] * 100:.2f} % of pixels",
          f"* static-scene range noise (robust sigma per static pixel over 300 frames): median "
          f"{tq['static_scene_noise']['range_sigma_median_m'] * 100:.1f} cm, p90 "
          f"{tq['static_scene_noise']['range_sigma_p90_m'] * 100:.1f} cm; by range: " +
          ", ".join(f"{k.replace('range_sigma_median_', '')}: {v * 100:.1f} cm"
                    for k, v in tq["static_scene_noise"].items() if k.startswith("range_sigma_median_") and v),
          f"* objects (heuristic): {q['objects']['frames_empty']} frames empty (no cluster >= 30 pts and <= 150 scattered object points), "
          f"{q['objects']['frames_with_vehicle']} with >= 1 vehicle-like cluster, {q['objects']['frames_multi']} "
          f"with >= 2, {q['objects']['frames_large']} with a large (>= 6 m long or p95 height >= 2.4 m, >= 150 pts) cluster",
          "", "## Representative frames (selected from evidence)", "",
          "Categories from per-frame foreground clusters (background subtraction + height above ground + BEV "
          "connected components; heuristic, not ground truth). 4 frames per category, spread over the capture "
          "(time quartiles), >= 3 s apart.", "",
          "| frame | category | t (s) | points | object pts | vehicle-like | large | edge | max L (m) | max H95 (m) | nearest (m) |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for s in rep["representative_frames"]:
        nr = "-" if s["min_veh_range"] is None else f"{s['min_veh_range']:.1f}"
        L.append(f"| {s['frame']} | {s['category']} | {s['t_rel_s']:.1f} | {s['n_points']} | {s['n_obj_pts']} | "
                 f"{s['n_vehicle_like']} | {s['n_large']} | {s['n_edge']} | {s['max_len']:.1f} | {s['max_h']:.1f} | {nr} |")
    L += ["", f"Frame ids: `{rep['frame_ids']}`", "",
          "## Preliminary road geometry (level frame) - input for A5", "",
          f"* method: {r['method']}",
          f"* motion vectors: {r['n_motion_vectors']}; axis unit {np.round(r.get('axis_unit', [np.nan] * 2), 3).tolist()} "
          f"= **{r['axis_angle_deg']:.1f} deg** from +x (towards +y); direction concentration "
          f"{r.get('direction_concentration', float('nan')):.2f} (1 = all parallel)",
          f"* fraction of displacements along +axis: {r.get('frac_moving_plus_axis', float('nan')):.2f}; median "
          f"apparent centroid speed {r.get('speed_mps_median', float('nan')):.1f} m/s (centroid motion includes "
          "visibility changes - preliminary)",
          f"* lateral offset d of +axis movers: {r.get('lateral_offset_plus_movers')}; of -axis movers: "
          f"{r.get('lateral_offset_minus_movers')}",
          f"* moving-vehicle band (p2-p98 along axis, p5-p95 lateral): s in {np.round(r.get('moving_longitudinal_extent_m', []), 1).tolist()} m, "
          f"d in {np.round(r.get('moving_lateral_extent_m', []), 1).tolist()} m",
          f"* object-occupancy along-axis extent (all / -axis lane / +axis lane): "
          f"{r.get('occupancy_s_extent_all_m')} / {r.get('occupancy_s_extent_lane_minus_movers_m')} / "
          f"{r.get('occupancy_s_extent_lane_plus_movers_m')} m (lane split at d = {r.get('lane_split_d_m', float('nan')):.2f} m); "
          f"{r.get('occupancy_note', '')}",
          "", "## Observations (from viewing the renders)", ""] + [f"* {o}" for o in OBSERVATIONS] + ["",
          "## Checks", ""]
    for ch in rep["checks"]:
        L.append(f"* [{'PASS' if ch['ok'] else 'FAIL'}] {ch['name']}: {ch['detail']}")
    L += ["", "## Outputs", ""] + [f"* `{v}`" for v in rep["visualisations"]] + \
         [f"* `{VISD}/f<frame>_<category>_bev.png|_o3d.png` per representative frame",
          f"* `{FRAMECSV}` per-frame statistics, `{CLUSTCSV}` vehicle-like clusters per frame, "
          f"`{BGNPY}` per-pixel background range (m, 0 = unstable)"]
    with open(paths.out_path(REPM), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
