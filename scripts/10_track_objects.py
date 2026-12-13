"""Phase 9: 3D multi-object tracking in the level frame (AB3DMOT-style), owner A4.

Input : outputs/detections/detections.csv (contract in docs/INTERFACES.md, section 2)
Output: outputs/tracking/track_states.csv, tracks_summary.csv, checkpoints/,
        outputs/visualizations/10_*.png, outputs/reports/10_tracking_report.{md,json}

Method: lidartg/track.py (constant-velocity Kalman filter on a size-compensated
reference point, per-detection timestamps for dt, Mahalanobis + max-speed gating,
Hungarian assignment, N-of-M confirmation, coasting up to K frames).

Resumability: the tracker state is pickled every `output.checkpoint_every` frames to
outputs/tracking/checkpoints/; a re-run resumes from the newest checkpoint whose config
hash and detections-file signature match (use --fresh to ignore checkpoints). A full run
takes well under a minute, so a fresh re-run is also acceptable.

Usage: python scripts/10_track_objects.py [--fresh] [--detections PATH]
"""
import _bootstrap  # noqa: F401
import argparse
import hashlib
import json
import pickle
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.patches import Polygon  # noqa: E402
from scipy import ndimage  # noqa: E402

from lidartg import paths, status  # noqa: E402
from lidartg import track as T  # noqa: E402
from lidartg.common import load_config, save_json, setup_logging  # noqa: E402

SCRIPT = "10_track_objects.py"
PHASE = 9
OUT = paths.TRK
CKPT = OUT / "checkpoints"
DET_COLS = ["frame", "t", "wall_ts", "det_id", "cx", "cy", "cz", "l", "w", "h", "yaw", "n_points",
            "score", "cls", "cls_source", "min_range_m", "truncated"]


# ----------------------------------------------------------------- inputs
def load_detections(path, cfg, log):
    det = pd.read_csv(path)
    missing = [c for c in DET_COLS if c not in det.columns]
    if missing:
        raise ValueError(f"detections.csv lacks contract columns: {missing}")
    n0 = len(det)
    ic = cfg.get("input", {})
    keep = np.ones(len(det), bool)
    if ic.get("min_points", 0):
        keep &= det.n_points.to_numpy() >= ic["min_points"]
    if ic.get("min_score", 0):
        keep &= det.score.to_numpy() >= ic["min_score"]
    if ic.get("exclude_classes"):
        keep &= ~det.cls.isin(ic["exclude_classes"]).to_numpy()
    num = det[["t", "cx", "cy", "cz", "l", "w", "h", "yaw"]]
    bad = ~np.isfinite(num.to_numpy(float)).all(1)
    keep &= ~bad
    det = det[keep].reset_index(drop=True)
    log.info("detections: %d rows, %d kept after filters (%d non-finite dropped)", n0, len(det), bad.sum())
    return det, n0, int(bad.sum())


def frame_times(det, cfg):
    """{frame: sensor_ts + mid-readout offset} from the frame store meta (coasting time)."""
    try:
        meta = pd.read_csv(paths.EXTRACTED / "frames" / "frame_meta.csv")
    except FileNotFoundError:
        return {}, None
    off = cfg.get("input", {}).get("frame_mid_offset_s", 0.048)
    usable = meta.frame[meta.usable.astype(bool)].to_numpy()
    return dict(zip(meta.frame.to_numpy(), meta.sensor_ts.to_numpy() + off)), usable


def rel(p):
    return str(p.relative_to(paths.PROJECT_ROOT)) if paths.inside_project(p) else str(p)


def signature(p):
    st = p.stat()
    return f"{st.st_size}-{int(st.st_mtime)}"


def cfg_hash(cfg):
    return hashlib.sha1(json.dumps(cfg, sort_keys=True, default=str).encode()).hexdigest()[:12]


def load_checkpoint(h, sig, log):
    best = None
    for p in sorted(CKPT.glob("ckpt_*.pkl")):
        try:
            with open(p, "rb") as f:
                c = pickle.load(f)
        except Exception as e:  # corrupt checkpoint: ignore
            log.warning("ignoring checkpoint %s: %s", p.name, e)
            continue
        if c.get("cfg_hash") == h and c.get("det_sig") == sig:
            if best is None or c["tracker"].last_frame > best["tracker"].last_frame:
                best = c
    return best


# ----------------------------------------------------------------- stability
def stability_analysis(det, states, summ, cfg):
    sc = cfg.get("stability", {})
    cell = sc.get("occupancy_cell_m", 1.0)
    margin = sc.get("interior_margin_m", 4.0)
    xy = det[["cx", "cy"]].to_numpy()
    x0, y0 = xy.min(0) - 2 * cell
    nx, ny = (np.ceil((xy.max(0) + 2 * cell - [x0, y0]) / cell).astype(int) + 1)
    ix = ((xy[:, 0] - x0) / cell).astype(int)
    iy = ((xy[:, 1] - y0) / cell).astype(int)
    occ = np.zeros((nx, ny), int)
    np.add.at(occ, (ix, iy), 1)
    region = ndimage.binary_closing(occ >= 3, iterations=2)
    region = ndimage.binary_fill_holes(region)
    dist = ndimage.distance_transform_edt(region) * cell

    def dist_at(x, y):
        i = np.clip(((x - x0) / cell).astype(int), 0, nx - 1)
        j = np.clip(((y - y0) / cell).astype(int), 0, ny - 1)
        return dist[i, j]

    c = summ[summ.confirmed].copy()
    c["start_depth_m"] = dist_at(c.x_first.to_numpy(), c.y_first.to_numpy())
    c["end_depth_m"] = dist_at(c.x_last.to_numpy(), c.y_last.to_numpy())
    mid_start = c[c.start_depth_m > margin]
    mid_end = c[c.end_depth_m > margin]

    # fragment pairs: A ends, B starts soon after near A's extrapolated position
    last = states[states.det_id >= 0].sort_values("frame").groupby("track_id").tail(1).set_index("track_id")
    gap_max, dmax = sc.get("frag_max_gap_s", 1.5), sc.get("frag_max_dist_m", 4.0)
    cand = []
    starts = c.set_index("track_id")
    for a, ra in c.iterrows():
        la = last.loc[ra.track_id]
        for b, rb in starts.iterrows():
            if b == ra.track_id:
                continue
            gap = rb.t_first - la.t
            if not (0 < gap <= gap_max):
                continue
            px, py = la.x + la.vx * gap, la.y + la.vy * gap
            d = float(np.hypot(rb.x_first - px, rb.y_first - py))
            if d <= dmax:
                cand.append((d, int(ra.track_id), int(b), float(gap)))
    cand.sort()
    used_a, used_b, pairs = set(), set(), []
    for d, a, b, gap in cand:
        if a in used_a or b in used_b:
            continue
        used_a.add(a); used_b.add(b)
        pairs.append({"track_end": a, "track_start": b, "gap_s": round(gap, 3), "dist_m": round(d, 2)})

    # duplicates: two confirmed tracks within 1.5 m for >= 5 common frames
    cs = states[states.track_id.isin(c.track_id)]
    dup = {}
    for f, g in cs.groupby("frame"):
        if len(g) < 2:
            continue
        p = g[["x", "y"]].to_numpy()
        ids = g.track_id.to_numpy()
        dd = np.hypot(p[:, None, 0] - p[None, :, 0], p[:, None, 1] - p[None, :, 1])
        ii, jj = np.nonzero(np.triu(dd < 1.5, 1))
        for i, j in zip(ii, jj):
            k = (int(min(ids[i], ids[j])), int(max(ids[i], ids[j])))
            dup[k] = dup.get(k, 0) + 1
    dup_pairs = [{"a": a, "b": b, "frames": n} for (a, b), n in dup.items() if n >= 5]
    return {
        "region_cells": int(region.sum()), "interior_margin_m": margin,
        "confirmed": int(len(c)),
        "mid_fov_starts": int(len(mid_start)), "mid_fov_ends": int(len(mid_end)),
        "frac_mid_fov_starts": float(len(mid_start) / max(len(c), 1)),
        "frac_mid_fov_ends": float(len(mid_end) / max(len(c), 1)),
        "fragment_pairs": len(pairs), "fragment_pair_examples": pairs[:20],
        "duplicate_track_pairs": len(dup_pairs), "duplicate_examples": dup_pairs[:20],
        "_region": (region, x0, y0, cell), "_depth": c[["track_id", "start_depth_m", "end_depth_m"]],
    }


# ----------------------------------------------------------------- plots
def color_of(tid):
    return plt.get_cmap("tab20")(int(tid) % 20)


def plot_trajectories(states, summ, stab, cfg, path):
    vc = cfg.get("viz", {})
    conf = summ[summ.confirmed]
    fig, ax = plt.subplots(figsize=(11, 11))
    region, x0, y0, cell = stab["_region"]
    ext = [y0, y0 + region.shape[1] * cell, x0, x0 + region.shape[0] * cell]
    ax.imshow(region, origin="lower", extent=ext, cmap="Greys", alpha=0.15, aspect="equal")
    # BEV with x forward plotted upward and y (left) plotted to the left: plot (-y, x)
    ax.cla()
    ax.contour(-np.linspace(ext[0], ext[1], region.shape[1]), np.linspace(ext[2], ext[3], region.shape[0]),
               region.astype(float), levels=[0.5], colors="0.6", linewidths=0.8)
    cs = states[states.track_id.isin(conf.track_id)]
    for tid, g in cs.groupby("track_id"):
        g = g.sort_values("frame")
        col = color_of(tid)
        ax.plot(-g.y, g.x, "-", color=col, lw=1.0, alpha=0.85)
        ax.plot(-g.y.iloc[0], g.x.iloc[0], "o", color=col, ms=4, mfc="none")
        ax.plot(-g.y.iloc[-1], g.x.iloc[-1], "x", color=col, ms=5)
    ax.plot(0, 0, "k^", ms=10, label="sensor")
    ax.plot([], [], "ko", mfc="none", label="track start")
    ax.plot([], [], "kx", label="track end")
    ax.plot([], [], "-", color="0.6", label="detection coverage")
    ax.set_xlabel("-y (m)  [right of sensor →]")
    ax.set_ylabel("x (m)  [forward]")
    ax.set_aspect("equal")
    yl = vc.get("bev_ylim", [-35, 25]); xl = vc.get("bev_xlim", [-5, 45])
    ax.set_xlim(-yl[1], -yl[0]); ax.set_ylim(*xl)
    ax.grid(alpha=0.3)
    ax.legend(loc="upper right")
    ax.set_title(f"Confirmed track trajectories, level-frame BEV ({len(conf)} tracks, colour = track ID)")
    fig.tight_layout(); fig.savefig(path, dpi=130); plt.close(fig)


def plot_stats(summ, states, path):
    c = summ[summ.confirmed]
    fig, axs = plt.subplots(2, 2, figsize=(13, 9))
    axs[0, 0].hist(c.n_hits, bins=np.arange(0, max(c.n_hits.max(), 10) + 5, 5), color="tab:blue")
    axs[0, 0].set_xlabel("hits per confirmed track (frames with a detection)"); axs[0, 0].set_ylabel("tracks")
    axs[0, 1].hist(c.duration_s, bins=40, color="tab:green")
    axs[0, 1].set_xlabel("duration (s)"); axs[0, 1].set_ylabel("tracks")
    mv = c[c.disp_m > 5]
    axs[1, 0].hist(mv.median_speed * 3.6, bins=40, color="tab:orange")
    axs[1, 0].set_xlabel(f"median speed of moving confirmed tracks (km/h), n={len(mv)} (disp > 5 m)")
    axs[1, 0].set_ylabel("tracks")
    cr = states[states.track_id.isin(c.track_id) & (states.n_hits >= 3)]
    axs[1, 1].hist(cr.speed * 3.6, bins=60, color="tab:red", log=True)
    axs[1, 1].set_xlabel("per-frame filtered speed (km/h), confirmed tracks"); axs[1, 1].set_ylabel("rows (log)")
    for a in axs.flat:
        a.grid(alpha=0.3)
    fig.suptitle(f"Tracking statistics: {len(summ)} tracks, {len(c)} confirmed")
    fig.tight_layout(); fig.savefig(path, dpi=120); plt.close(fig)


def box_poly(x, y, l, w, yaw):
    c, s = np.cos(yaw), np.sin(yaw)
    pts = np.array([[l / 2, w / 2], [l / 2, -w / 2], [-l / 2, -w / 2], [-l / 2, w / 2]])
    R = np.array([[c, -s], [s, c]])
    p = pts @ R.T + [x, y]
    return np.stack([-p[:, 1], p[:, 0]], 1)   # plot coords (-y, x)


def plot_frames(states, det, summ, cfg, path, log):
    conf_ids = set(summ.track_id[summ.confirmed])
    cs = states[states.track_id.isin(conf_ids)]
    if cs.empty:
        return []
    cnt = cs.groupby("frame").track_id.nunique()
    n = cfg.get("viz", {}).get("render_frames", 3)
    # pick the busiest frames, spread over the recording
    cands = cnt.sort_values(ascending=False)
    picks = []
    for f in cands.index:
        if all(abs(f - p) > 150 for p in picks):
            picks.append(int(f))
        if len(picks) == n:
            break
    picks.sort()
    pts_fn = None
    try:
        from lidartg import geometry
        from lidartg.frames import FrameStore
        geometry.load_calibration()
        S = FrameStore()

        def pts_fn(f):
            fr = S.frame(f)
            return geometry.to_level(fr.xyz)
    except Exception as e:  # calibration or frame store unavailable: boxes only
        log.warning("frame render without points (%s)", e)
    detby = det.set_index("det_id")
    fig, axs = plt.subplots(1, len(picks), figsize=(7 * len(picks), 8))
    axs = np.atleast_1d(axs)
    vc = cfg.get("viz", {})
    for ax, f in zip(axs, picks):
        if pts_fn is not None:
            p = pts_fn(f)
            m = (p[:, 2] > 0.3) & (p[:, 2] < 4.5)
            ax.scatter(-p[m, 1], p[m, 0], s=0.3, c=p[m, 2], cmap="viridis", vmin=0, vmax=4, alpha=0.6)
            ax.scatter(-p[~m, 1], p[~m, 0], s=0.15, c="0.75", alpha=0.3)
        for _, d in det[det.frame == f].iterrows():
            ax.add_patch(Polygon(box_poly(d.cx, d.cy, d.l, d.w, d.yaw), closed=True, fill=False,
                                 ec="0.3", ls="--", lw=0.8))
        g = cs[cs.frame == f]
        for _, r in g.iterrows():
            col = color_of(r.track_id)
            if r.det_id >= 0 and r.det_id in detby.index:
                yaw = detby.loc[r.det_id, "yaw"]
            else:
                yaw = r.heading
            if r.speed > 1.0:   # orient along motion when moving
                yaw = r.heading
            ax.add_patch(Polygon(box_poly(r.x, r.y, r.l, r.w, yaw), closed=True, fill=False, ec=col, lw=2))
            ax.arrow(-r.y, r.x, -r.vy * 0.5, r.vx * 0.5, color=col, width=0.08, length_includes_head=True)
            ax.text(-r.y + 0.8, r.x + 0.8, f"#{r.track_id}\n{r.speed * 3.6:.0f} km/h"
                    + (" (coast)" if r.state == "coasted" else ""), color=col, fontsize=8, weight="bold")
        ax.plot(0, 0, "k^", ms=8)
        yl = vc.get("bev_ylim", [-35, 25]); xl = vc.get("bev_xlim", [-5, 45])
        ax.set_xlim(-yl[1], -yl[0]); ax.set_ylim(*xl)
        ax.set_aspect("equal"); ax.grid(alpha=0.3)
        ax.set_title(f"frame {f}: {len(g)} confirmed tracks (dashed = raw detections)")
        ax.set_xlabel("-y (m)"); ax.set_ylabel("x (m)")
    fig.suptitle("Tracked objects with IDs (solid = track box at filtered, size-compensated centre with "
                 "track p90 size; arrow = 0.5 s of velocity)")
    fig.tight_layout(); fig.savefig(path, dpi=110); plt.close(fig)
    return picks


def plot_id_timeline(states, summ, stab, path):
    c = summ[summ.confirmed].sort_values("t_first")
    fig, ax = plt.subplots(figsize=(14, 7))
    t0 = states.t.min()
    for k, (_, r) in enumerate(c.iterrows()):
        ax.plot([r.t_first - t0, r.t_last - t0], [k, k], "-", color=color_of(r.track_id), lw=2)
    for p in stab["fragment_pair_examples"]:
        a = c.index[c.track_id == p["track_end"]]
        b = c.index[c.track_id == p["track_start"]]
        if len(a) and len(b):
            ka, kb = c.index.get_loc(a[0]), c.index.get_loc(b[0])
            ax.plot([c.loc[a[0], "t_last"] - t0, c.loc[b[0], "t_first"] - t0], [ka, kb], "r:", lw=1)
    ax.set_xlabel("time since first detection (s)"); ax.set_ylabel("confirmed track (sorted by start)")
    ax.set_title("Confirmed track lifetimes (red dotted = heuristic fragment link: end -> new start)")
    ax.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(path, dpi=110); plt.close(fig)


# ----------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fresh", action="store_true", help="ignore checkpoints")
    ap.add_argument("--detections", default=None)
    args = ap.parse_args()
    log = setup_logging(SCRIPT)
    cfg = load_config("tracking")
    det_path = paths.resolve(args.detections or cfg["input"]["detections"])
    outs = ["outputs/tracking/track_states.csv", "outputs/tracking/tracks_summary.csv",
            "outputs/reports/10_tracking_report.md", "outputs/visualizations/10_trajectories.png"]
    with status.task(SCRIPT, phase=PHASE, activity="Multi-object tracking (CV Kalman + Hungarian, level frame)",
                     inputs=[rel(det_path)], outputs=outs) as t:
        t0 = time.time()
        det, n_raw, n_bad = load_detections(det_path, cfg, log)
        t.event(f"Loaded {len(det)} detections ({det.frame.nunique()} frames) from {det_path.name}")
        ft, usable = frame_times(det, cfg)
        f_lo, f_hi = int(det.frame.min()), int(det.frame.max())
        frames = [int(f) for f in (usable if usable is not None else range(f_lo, f_hi + 1))
                  if f_lo <= f <= f_hi]
        missing_det_frames = sorted(set(det.frame.unique()) - set(frames))
        if missing_det_frames:   # detections on frames flagged unusable: still track them
            frames = sorted(set(frames) | set(int(f) for f in missing_det_frames))
        trk_cfg = {k: cfg[k] for k in ("kalman", "reference_point", "association", "management",
                                        "class_params", "class_gate", "group_hint") if k in cfg}
        h, sig = cfg_hash(cfg), signature(det_path)
        tracker = None
        if not args.fresh:
            c = load_checkpoint(h, sig, log)
            if c is not None:
                tracker = c["tracker"]
                t.event(f"Resuming from checkpoint at frame {tracker.last_frame}")
                log.info("resuming from checkpoint at frame %d", tracker.last_frame)
        if tracker is None:
            for p in CKPT.glob("ckpt_*.pkl"):
                p.unlink()
            tracker = T.Tracker(trk_cfg)
        every = cfg.get("output", {}).get("checkpoint_every", 500)

        def on_frame(trk, f, k, n):
            t.progress(k + 1, n, f"tracking frame {f} ({k + 1}/{n}), {len(trk.tracks)} live tracks")
            if (k + 1) % every == 0:
                p = paths.out_path(CKPT / f"ckpt_{f:05d}.pkl")
                with open(p, "wb") as fh:
                    pickle.dump({"cfg_hash": h, "det_sig": sig, "tracker": trk}, fh)

        T.run_tracker(det, frames=frames, frame_times=ft, tracker=tracker, on_frame=on_frame)
        tracker.finish()
        t_track = time.time() - t0
        states = tracker.states_table()
        summ = T.summarize(states, tracker.all_tracks(), cfg.get("group_hint", {}).get("min_share", 0.6))
        p1 = paths.out_path(OUT / "track_states.csv")
        states.to_csv(p1, index=False, float_format="%.4f")
        p2 = paths.out_path(OUT / "tracks_summary.csv")
        summ.to_csv(p2, index=False, float_format="%.4f")
        t.event(f"Tracking done in {t_track:.1f} s: {len(summ)} tracks, {int(summ.confirmed.sum())} confirmed")

        # ---------------- checks
        num = states[["t", "x", "y", "z", "vx", "vy", "speed", "heading", "l", "w", "h"]]
        nan_rows = int((~np.isfinite(num.to_numpy(float))).any(1).sum())
        t.check("no NaN/inf in track states", nan_rows == 0, f"{nan_rows} bad rows of {len(states)}")
        dup_tf = int(states.duplicated(["track_id", "frame"]).sum())
        t.check("one state per (track_id, frame)", dup_tf == 0, f"{dup_tf} duplicates")
        t.check("track IDs unique in summary", summ.track_id.is_unique, f"{len(summ)} tracks")
        a_ids = states.det_id[states.det_id >= 0]
        dup_det = int(a_ids.duplicated().sum())
        t.check("each detection assigned to at most one track", dup_det == 0, f"{dup_det} reused det_ids")
        all_assigned = len(a_ids) == len(det) and set(a_ids) == set(det.det_id)
        t.check("every kept detection appears in exactly one track (incl. tentative)", all_assigned,
                f"{len(a_ids)} assigned rows vs {len(det)} detections")
        mono = all((np.diff(g.t.to_numpy()) > 0).all() for _, g in states.groupby("track_id"))
        t.check("time strictly increasing within each track", mono, "")
        conf = summ[summ.confirmed]
        vmax = cfg["output"]["max_plausible_speed"]
        bad_speed = conf[conf.median_speed > vmax]
        t.check(f"confirmed tracks have plausible median speed (< {vmax} m/s)", len(bad_speed) == 0,
                f"{len(bad_speed)} of {len(conf)} exceed; max median {conf.median_speed.max():.1f} m/s")
        crow = states[states.track_id.isin(conf.track_id) & (states.n_hits >= 3)]
        frac_fast = float((crow.speed > vmax).mean()) if len(crow) else 0.0
        t.check(f"< 1 % of confirmed-track states faster than {vmax} m/s", frac_fast < 0.01,
                f"{100 * frac_fast:.2f} % of {len(crow)} rows")
        det_conf = int(states[(states.det_id >= 0) & states.track_id.isin(conf.track_id)].shape[0])
        frac_conf = det_conf / max(len(det), 1)
        t.check("summary consistent with states", int(summ.n_hits.sum()) == len(a_ids),
                f"sum n_hits {int(summ.n_hits.sum())} vs {len(a_ids)} hit rows")
        t.event(f"{100 * frac_conf:.1f} % of detections are assigned to confirmed tracks")
        # every class present in the detections must survive into tracks (no class is dropped)
        det_cls = det.cls.astype(str).str.lower().value_counts()
        hit = states[states.det_id >= 0].merge(det[["det_id", "cls"]], on="det_id")
        conf_cls = hit[hit.track_id.isin(conf.track_id)].cls.astype(str).str.lower().value_counts()
        lost = {c: int(n) for c, n in det_cls.items() if c != "unknown" and n >= 50
                and conf_cls.get(c, 0) < 0.5 * n}
        t.check("pedestrians / two-wheelers / vehicles all tracked (>= 50 % of each class's "
                "detections in confirmed tracks)", not lost, f"under-tracked: {lost}" if lost else
                ", ".join(f"{c}: {int(conf_cls.get(c, 0))}/{int(n)}" for c, n in det_cls.items()))
        gh_ok = summ.group_hint.isin(["motor_vehicle", "non_motorized", "unknown"]).all() and \
            summ.cls_votes.map(lambda v: sum(json.loads(v).values())).eq(summ.n_hits).all()
        t.check("cls_votes sum to n_hits and group_hint valid", bool(gh_ok), "")

        # ---------------- stability, plots
        stab = stability_analysis(det, states, summ, cfg)
        vis = paths.VIS
        plot_trajectories(states, summ, stab, cfg, paths.out_path(vis / "10_trajectories.png"))
        plot_stats(summ, states, paths.out_path(vis / "10_track_stats.png"))
        picks = plot_frames(states, det, summ, cfg, paths.out_path(vis / "10_frames_with_ids.png"), log)
        plot_id_timeline(states, summ, stab, paths.out_path(vis / "10_track_timeline.png"))

        moving = conf[conf.disp_m > 5]
        stationary = conf[conf.disp_m <= 5]
        sp = moving.median_speed.dropna()
        q = lambda s, p: float(np.percentile(s, p)) if len(s) else None  # noqa: E731
        rep = {
            "input": {"detections_file": rel(det_path), "rows": n_raw,
                      "kept": int(len(det)), "non_finite_dropped": n_bad,
                      "frames_with_detections": int(det.frame.nunique()), "frames_processed": len(frames)},
            "method": {"filter": "constant-velocity Kalman (x,y,vx,vy) on reference point; z EMA; "
                                 "sizes as sample lists (median/p90)",
                       "dt": "per-detection acquisition time t (sensor clock); coasting uses frame "
                             "sensor_ts + mid-readout offset",
                       "reference_point": cfg["reference_point"]["mode"],
                       "association": "Hungarian on Mahalanobis^2 + size term; Mahalanobis chi2 gate and "
                                      "max-speed gate (gate_base + v_max*dt)",
                       "params": trk_cfg},
            "runtime_s": round(t_track, 2),
            "tracks_total": int(len(summ)), "tracks_confirmed": int(len(conf)),
            "confirmed_moving": int(len(moving)), "confirmed_stationary": int(len(stationary)),
            "detections_in_confirmed_tracks_frac": round(frac_conf, 4),
            "state_rows": int(len(states)), "coasted_rows": int((states.state == "coasted").sum()),
            "speed_moving_median_mps": {"median": q(sp, 50), "p10": q(sp, 10), "p90": q(sp, 90),
                                        "max": float(sp.max()) if len(sp) else None},
            "duration_confirmed_s": {"median": q(conf.duration_s, 50), "p90": q(conf.duration_s, 90)},
            "hits_confirmed": {"median": q(conf.n_hits, 50), "p90": q(conf.n_hits, 90)},
            "frac_confirmed_states_over_vmax": frac_fast,
            "stability": {k: v for k, v in stab.items() if not k.startswith("_")},
            "group_hint_confirmed": {k: int(v) for k, v in conf.group_hint.value_counts().items()},
            "by_group_hint": {g: {"tracks": int(len(x)),
                                  "median_speed_mps": q(x.median_speed.dropna(), 50),
                                  "p90_speed_mps": q(x.median_speed.dropna(), 90),
                                  "median_duration_s": q(x.duration_s, 50)}
                              for g, x in conf.groupby("group_hint")},
            "detections_by_class": {k: int(v) for k, v in det_cls.items()},
            "detections_by_class_in_confirmed": {k: int(v) for k, v in conf_cls.items()},
            "stationary_confirmed_rows": int(((states.speed < cfg["management"]["stationary_speed_mps"])
                                              & states.track_id.isin(conf.track_id)).sum()),
            "rendered_frames": picks,
        }
        save_json(rep, "outputs/reports/10_tracking_report.json")
        write_md(rep, paths.out_path("outputs/reports/10_tracking_report.md"))
        t.stat("tracks_total", int(len(summ)))
        t.stat("tracks_confirmed", int(len(conf)))
        for p in (p1, p2):
            t.output(p.relative_to(paths.PROJECT_ROOT))
        log.info("report: %s", json.dumps({k: rep[k] for k in ("tracks_total", "tracks_confirmed",
                                                                 "confirmed_moving", "speed_moving_median_mps",
                                                                 "detections_in_confirmed_tracks_frac")}))
        log.info("stability: %s", rep["stability"])


def write_md(r, path):
    s = r["stability"]
    sp = r["speed_moving_median_mps"]
    f = lambda v, k=1: "n/a" if v is None else f"{v:.{k}f}"  # noqa: E731
    p = r["method"]["params"]
    txt = f"""# Phase 9 — Multi-object tracking report (A4)

## Method
* Constant-velocity Kalman filter in the **level frame** on a reference point (x, y, vx, vy);
  z smoothed by EMA; per-track size samples kept (median & p90 reported — detector dims are lower bounds).
* dt from the **per-detection acquisition time `t`** (sensor clock), not a fixed 0.1 s; coasting
  predictions use frame `sensor_ts` + {0.048} s (mid-readout).
* Reference point: **{r['method']['reference_point']}** — the observed box centre is shifted away from the
  sensor along the box long/short axes by half of (track p90 size − observed size), clipped to
  {p['reference_point']['max_shift_m']} m, after {p['reference_point']['min_hits_for_size']} size samples.
  This anchors the estimate on the visible near faces and removes most of the visible-side bias (unit test:
  car centre RMS error reduced by > 40 % on synthetic data; long vehicles improve less until their full
  length has been seen).
* Association: Hungarian (scipy `linear_sum_assignment`), cost = Mahalanobis² (S = HPHᵀ+R) +
  {p['association']['size_weight']} × size dissimilarity (height, width). Gates: Mahalanobis² ≤
  {p['association']['maha_gate']} and displacement ≤ {p['association']['gate_base_m']} m +
  {p['association']['max_speed_mps']} m/s × dt.
* Management: tentative at birth → confirmed after {p['management']['confirm_hits']} hits within
  {p['management']['confirm_window']} frames; confirmed tracks coast ≤ {p['management']['max_coast_frames']}
  frames; tentative tracks die after {p['management']['tentative_max_misses']} misses; trailing coasted rows
  trimmed at termination. Row `state` is the online state (first hits of a later-confirmed track are
  `tentative`) — **select tracks with `tracks_summary.confirmed`**.
* Output x, y = filtered (size-compensated) centre; l, w, h in `track_states.csv` = track running p90
  of observed sizes up to that frame; `tracks_summary` has median & p90 over the whole track.

## Results
| quantity | value |
|---|---|
| detections (kept / raw) | {r['input']['kept']} / {r['input']['rows']} |
| frames processed | {r['input']['frames_processed']} |
| tracks total (incl. tentative) | {r['tracks_total']} |
| confirmed tracks | {r['tracks_confirmed']} (moving, disp > 5 m: {r['confirmed_moving']}; stationary: {r['confirmed_stationary']}) |
| detections in confirmed tracks | {100 * r['detections_in_confirmed_tracks_frac']:.1f} % |
| coasted state rows | {r['coasted_rows']} of {r['state_rows']} |
| median speed of moving tracks (median / p10 / p90 / max) | {f(sp['median'])} / {f(sp['p10'])} / {f(sp['p90'])} / {f(sp['max'])} m/s |
| confirmed track duration median / p90 | {f(r['duration_confirmed_s']['median'])} / {f(r['duration_confirmed_s']['p90'])} s |
| confirmed-track states > 45 m/s | {100 * r['frac_confirmed_states_over_vmax']:.2f} % |
| runtime | {r['runtime_s']} s |

## ID stability (heuristic, no ground truth)
* Observed region = closed occupancy grid of all detection centres; a start/end deeper than
  {s['interior_margin_m']} m inside it is "mid-FOV" (vehicles should enter/leave at the region edge).
* Mid-FOV starts: **{s['mid_fov_starts']}** ({100 * s['frac_mid_fov_starts']:.1f} % of confirmed);
  mid-FOV ends: **{s['mid_fov_ends']}** ({100 * s['frac_mid_fov_ends']:.1f} %). These include genuine
  cases (parked / stopping vehicles, objects emerging from occlusion shadows) as well as fragmentation.
* Fragment pairs (track ends, another starts ≤ gap s later within the extrapolated-position radius):
  **{s['fragment_pairs']}** — an upper-bound-style estimate of ID switches/fragmentations.
* Duplicate pairs (two confirmed tracks < 1.5 m apart for ≥ 5 frames, e.g. a split detection):
  **{s['duplicate_track_pairs']}**.

Figures: `outputs/visualizations/10_trajectories.png`, `10_track_stats.png`, `10_frames_with_ids.png`,
`10_track_timeline.png`.

## Gate 5 site additions (mixed traffic)
* All size-only classes are tracked (no class filter). Detections in confirmed tracks by class:
  {', '.join(f"{k}: {r['detections_by_class_in_confirmed'].get(k, 0)}/{v}" for k, v in r['detections_by_class'].items())}.
* Class-aware gating / process noise keyed by the track's dominant size-only class (`class_params` in
  configs/tracking.yaml; speed caps kept loose because a fast "pedestrian" may be a rider).
* Pedestrian/vehicle separation: a track whose votes are clearly pedestrian never takes a non-truncated
  car/large_vehicle detection and vice versa (`class_gate`); size compensation also keeps small boxes
  away from vehicle tracks.
* Stop-and-go / queues: confirmed tracks slower than {p['management'].get('stationary_speed_mps')} m/s coast up to
  {p['management'].get('max_coast_frames_stationary')} frames (otherwise {p['management']['max_coast_frames']}).
  Confirmed-track state rows below that speed: {r['stationary_confirmed_rows']}.
* `tracks_summary.csv` has `cls_votes` (JSON, per-frame size-only class counts) and `group_hint`
  (size-only, heuristic; threshold 0.6 of votes). Confirmed tracks by hint: {r['group_hint_confirmed']}.
  Per hint: {', '.join(f"{g}: {v['tracks']} tracks, median speed {f(v['median_speed_mps'])} m/s" for g, v in r['by_group_hint'].items())}.
  **A5 assigns the final group with speed/behaviour** (slow "two_wheeler" may be a bicycle, fast
  "pedestrian" may be a rider).

## Limitations
* No ground truth: ID-switch counts are heuristic.
* Single CV model; strongly accelerating/turning vehicles rely on process noise (σa = {p['kalman']['sigma_accel']} m/s²).
* Size compensation assumes the hidden part of a vehicle lies away from the sensor along the box axes; it
  cannot fix boxes truncated at the FOV edge on the far side, and the detector's yaw (±π/2 ambiguity)
  defines the axes.
* Detector over-/under-segmentation (one vehicle split in two, or two merged) propagates into tracks.
"""
    path.write_text(txt, encoding="utf-8")


if __name__ == "__main__":
    main()
