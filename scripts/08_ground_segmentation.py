"""Phase 7: ground-plane calibration (level frame) + per-frame ground segmentation.

Stage 1 (calibration, written as soon as validated):
  1. per-pixel temporal background (median range over ~300 frames spread over the
     capture) -> static scene without passing vehicles;
  2. RANSAC plane on background points near the IMU prior (gated by IMU pitch);
  3. area-balanced refinement: plane fitted (RANSAC + LSQ) to per-cell (1 m) median
     heights so the dense near field does not dominate the far road surface;
  4. per-frame consistency: the same balanced fit on 40 single frames spread over
     the capture (+ plain single-frame RANSAC for comparison);
  5. checks (IMU pitch, RMSE, inlier fraction, spread) -> ground_calibration.json.
Stage 2 (ground model + segmentation):
  6. residuals vs range; single-plane adequacy decision; 0.5 m ground-height grid
     (data/processed/ground_height_grid.npz, lookup in lidartg.ground.GroundGrid);
  7. range-dependent ground threshold derived from the residual distribution;
  8. segmentation of every usable frame (per-frame counts CSV) + visualisations.

Usage: python scripts/08_ground_segmentation.py [--calib-only]
"""
import _bootstrap  # noqa: F401
import argparse
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from lidartg import geometry, paths, status, viz
from lidartg import ground as G
from lidartg.common import load_config, save_json, setup_logging
from lidartg.frames import FrameStore

SCRIPT = "08_ground_segmentation.py"
CALIB = "data/processed/ground_calibration.json"
GRID = "data/processed/ground_height_grid.npz"
SEGCSV = "data/processed/ground_seg_per_frame.csv"
REPJ = "outputs/reports/08_ground_segmentation.json"
REPM = "outputs/reports/08_ground_segmentation.md"
VIS = "outputs/visualizations/08_ground"


def prior_plane(cfg):
    p = np.radians(cfg["imu_pitch_deg"])
    return np.array([-np.sin(p), 0.0, np.cos(p)]), float(cfg["prior_height_m"])


def calibrate(t, log, S, cfg):
    U = S.usable()
    bg_frames = U[::cfg["background_frame_step"]]
    t.progress(0, 5, f"background median over {len(bg_frames)} frames", force=True)
    bg, rate = G.background_range(S, bg_frames, "median", cfg["background_min_valid"])
    ok = bg > 0
    pts = (S.dirs[ok] * bg[ok, None]).astype(np.float64)
    t.event(f"Background model: {len(bg_frames)} frames, {ok.sum()} pixels with stable returns")

    n0, h0 = prior_plane(cfg)
    cand = pts[np.abs(pts @ n0 + h0) < cfg["candidate_band_m"]]
    n1, d1, inl1 = G.ransac_plane(cand, cfg["ransac_thresh_m"], cfg["ransac_iters"], seed=0,
                                  prior_n=n0, max_tilt_deg=cfg["max_tilt_deg"])
    p1, r1 = G.plane_angles(n1)
    log.info("RANSAC (background): n=%s d=%.3f pitch=%.2f roll=%.2f inliers=%d/%d",
             n1.round(4), d1, p1, r1, inl1.sum(), len(cand))
    t.progress(1, 5, "area-balanced plane refinement", force=True)
    n, d, binfo = G.fit_plane_balanced(pts, n1, d1, cfg["balance_cell_m"], cfg["balance_min_pts"],
                                       cfg["balance_band_m"], cfg["balance_ransac_thresh_m"],
                                       cfg["balance_iters"], cfg["ransac_iters"])
    pitch, roll = G.plane_angles(n)
    log.info("Balanced plane: n=%s d=%.3f pitch=%.2f roll=%.2f %s", n.round(4), d, pitch, roll, binfo)

    # point-level residuals of background ground-band points
    P, R, tt = G.to_plane_frame(pts, n, d)
    band = np.abs(P[:, 2]) < cfg["balance_band_m"]
    res = P[band, 2]
    inl = np.abs(res) < 2 * cfg["ransac_thresh_m"]
    rmse = float(np.sqrt(np.mean(res[inl] ** 2)))
    inl_frac = float(inl.mean())

    # per-frame consistency
    t.progress(2, 5, "per-frame consistency fits", force=True)
    chk = U[np.linspace(0, len(U) - 1, cfg["n_check_frames"]).astype(int)]
    rows = []
    for k, i in enumerate(chk):
        f = S.frame(int(i))
        q = f.xyz.astype(np.float64)
        q = q[np.abs(q @ n + d) < cfg["candidate_band_m"]]
        nb, db, inf = G.fit_plane_balanced(q, n, d, cfg["balance_cell_m"], cfg["balance_min_pts"],
                                           cfg["balance_band_m"], cfg["balance_ransac_thresh_m"],
                                           2, 300, seed=int(i))
        nr, dr, ir = G.ransac_plane(q, cfg["ransac_thresh_m"], 300, seed=int(i), prior_n=n,
                                    max_tilt_deg=cfg["max_tilt_deg"])
        pb, rb = G.plane_angles(nb)
        pr, rr = G.plane_angles(nr)
        rows.append(dict(frame=int(i), t_rel_s=float(S.meta.t_rel_s[i]), bal_pitch=pb, bal_roll=rb,
                         bal_height=db, bal_cells=inf["n_cells"], bal_cell_rmse=inf["cell_rmse_m"],
                         ransac_pitch=pr, ransac_roll=rr, ransac_height=dr, ransac_inliers=int(ir.sum())))
        t.progress(k + 1, len(chk), f"per-frame fit {k + 1}/{len(chk)}")
    pf = pd.DataFrame(rows)
    spread = {c: {"mean": float(pf[c].mean()), "std": float(pf[c].std()),
                  "min": float(pf[c].min()), "max": float(pf[c].max())}
              for c in ["bal_pitch", "bal_roll", "bal_height", "ransac_pitch", "ransac_roll", "ransac_height"]}
    log.info("per-frame spread: %s", spread)

    imu_dev = abs(pitch - cfg["imu_pitch_deg"])
    t.check("IMU pitch agreement", imu_dev <= cfg["check_imu_pitch_tol_deg"],
            f"plane pitch {pitch:.2f} deg vs DIFOP IMU {cfg['imu_pitch_deg']} deg (|diff| {imu_dev:.2f})")
    t.check("ground inlier RMSE", rmse <= cfg["check_max_rmse_m"], f"{rmse * 100:.1f} cm (|res|<0.1 m)")
    t.check("ground inlier fraction", inl_frac >= cfg["check_min_inlier_frac"],
            f"{inl_frac:.3f} of ground-band points within 0.1 m; cells {binfo['cell_inlier_frac']:.3f}")
    t.check("per-frame pitch stability", spread["bal_pitch"]["std"] <= cfg["check_max_pitch_std_deg"],
            f"std {spread['bal_pitch']['std']:.3f} deg over {len(chk)} frames")
    t.check("per-frame height stability", spread["bal_height"]["std"] <= cfg["check_max_height_std_m"],
            f"std {spread['bal_height']['std'] * 100:.2f} cm over {len(chk)} frames")

    R, tvec = geometry.level_from_plane(n, d)
    calib = {
        "R": R.tolist(), "t": tvec.tolist(), "height_m": float(d), "pitch_deg": pitch, "roll_deg": roll,
        "normal_sensor": n.tolist(), "d_sensor": float(d), "inlier_rmse_m": rmse,
        "frames_used": [int(x) for x in bg_frames],
        "method": ("per-pixel temporal median range over every %d-th usable frame (%d frames) -> static "
                   "background cloud; IMU-gated RANSAC plane; area-balanced refinement (RANSAC+LSQ plane "
                   "on %.1f m cell median heights, %d iterations). inlier_rmse_m = RMSE of background "
                   "ground-band points with |residual| < 0.1 m." % (cfg["background_frame_step"],
                                                                    len(bg_frames), cfg["balance_cell_m"],
                                                                    cfg["balance_iters"])),
        "inlier_fraction": inl_frac,
        "cell_fit": binfo,
        "imu_pitch_deg": cfg["imu_pitch_deg"],
        "per_frame_spread": {"frames": [int(x) for x in chk], **spread},
        "ransac_background_plane": {"normal": n1.tolist(), "d": float(d1), "pitch_deg": p1, "roll_deg": r1},
        "ground_height_grid": GRID,
        "created_by": SCRIPT,
    }
    if all(c["ok"] for c in t.checks):
        p = save_json(calib, CALIB)
        geometry.load_calibration.cache_clear()
        t.event(f"Ground calibration written: h={d:.3f} m pitch={pitch:.2f} roll={roll:.2f} "
                f"rmse={rmse * 100:.1f} cm")
        t.output(CALIB)
        log.info("wrote %s", p)
    else:
        log.error("calibration checks failed; NOT writing %s", CALIB)
    return dict(bg=bg, rate=rate, bg_frames=bg_frames, pts=pts, calib=calib, pf=pf, n=n, d=d,
                ransac=(n1, d1), rmse=rmse, inl_frac=inl_frac)


def residual_table(P_band_xy_r, z, bin_m, rmax=30):
    rows = []
    for lo in np.arange(0, rmax, bin_m):
        m = (P_band_xy_r >= lo) & (P_band_xy_r < lo + bin_m)
        if m.sum() < 20:
            continue
        zz = z[m]
        rows.append(dict(r_lo=float(lo), r_hi=float(lo + bin_m), n=int(m.sum()),
                         p05=float(np.percentile(zz, 5)), median=float(np.median(zz)),
                         p95=float(np.percentile(zz, 95)), robust_sigma=G.robust_sigma(zz)))
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--calib-only", action="store_true")
    args = ap.parse_args()
    log = setup_logging(SCRIPT)
    cfg = load_config("preprocessing")["ground"]
    S = FrameStore()
    with status.task(SCRIPT, phase=7, activity="Ground-plane calibration + ground segmentation",
                     inputs=["data/extracted/frames/"],
                     outputs=[CALIB, GRID, SEGCSV, REPJ, REPM, VIS + "*"]) as t:
        c = calibrate(t, log, S, cfg)
        if not all(ch["ok"] for ch in t.checks) or args.calib_only:
            if args.calib_only:
                t.incomplete("calibration only (--calib-only); segmentation not run")
            return
        calib = geometry.load_calibration()
        Rm, tv = calib["R"], calib["t"]
        t.progress(3, 5, "ground model analysis + height grid", force=True)

        # ---- residuals vs range: plane vs grid
        P = c["pts"] @ Rm.T + tv
        rxy = np.hypot(P[:, 0], P[:, 1])
        gb = np.abs(P[:, 2]) <= cfg["grid_band_m"]
        grid = G.GroundGrid.build(P[gb], cfg["grid_cell_m"], cfg["grid_min_pts"], cfg["grid_extrap_max_m"])
        h_grid = P[:, 2] - grid.lookup(P[:, 0], P[:, 1])
        plane_tab = residual_table(rxy[gb], P[gb, 2], cfg["range_bin_m"])
        grid_tab = residual_table(rxy[gb], h_grid[gb], cfg["range_bin_m"])
        max_bias = float(plane_tab["median"].abs().max())
        plane_adequate = max_bias <= cfg["plane_adequate_max_bias_m"]
        grid_obs = np.isfinite(grid.z)
        gz = grid.z[grid_obs]
        rms_plane = float(np.sqrt(np.mean(P[gb, 2] ** 2)))
        rms_grid = float(np.sqrt(np.mean(h_grid[gb] ** 2)))
        log.info("plane residual max |bin median| %.3f m -> adequate=%s; grid cells %d, z range %.3f..%.3f",
                 max_bias, plane_adequate, grid_obs.sum(), gz.min(), gz.max())
        grid.save(GRID, cell=cfg["grid_cell_m"], source=SCRIPT)
        t.output(GRID)
        t.event(f"Ground height grid saved ({grid_obs.sum()} observed 0.5 m cells, "
                f"z {np.percentile(gz, 1):.2f}..{np.percentile(gz, 99):.2f} m wrt plane); "
                f"single plane adequate={plane_adequate} (max bin bias {max_bias * 100:.1f} cm)")

        # ---- threshold from residual distribution wrt grid
        gt = grid_tab[grid_tab.n >= 50]
        b, a = np.polyfit(0.5 * (gt.r_lo + gt.r_hi), gt.robust_sigma, 1, w=np.sqrt(gt.n))
        a, b = max(a, 0.0), max(b, 0.0)
        k = cfg["seg_k_sigma"]
        seg = dict(base=float(np.clip(k * a, cfg["seg_min_thr_m"], cfg["seg_max_thr_m"])), slope=float(k * b),
                   max_thr=float(cfg["seg_max_thr_m"]), below=float(cfg["seg_below_m"]))
        log.info("residual sigma(r) = %.4f + %.5f r -> threshold %s", a, b, seg)
        # recall on background ground points (|h_grid| small by construction is circular; use plane band)
        bg_ground = gb
        lab_bg = G.segment_ground(P, grid, **seg)
        recall = float(lab_bg[bg_ground].mean())
        t.check("background ground recall", recall >= cfg["check_min_bg_ground_recall"],
                f"{recall:.4f} of background points within +-{cfg['grid_band_m']} m of the plane labelled ground")
        # static structure (wall/hedge) above 0.5 m must be non-ground
        tall = P[:, 2] > 0.5
        fp_tall = float(lab_bg[tall].mean()) if tall.any() else 0.0
        t.check("static structures above 0.5 m labelled non-ground", fp_tall <= 0.02,
                f"{fp_tall:.4f} of {tall.sum()} background points with z>0.5 m labelled ground")

        # ---- per-frame segmentation of all usable frames
        U = S.usable()
        bgr = c["bg"]
        rows = []
        tt0 = time.time()
        for k_, i in enumerate(U):
            r = S.range_m(int(i))
            v = r > 0
            fg = v & ((bgr == 0) | (r < bgr - 0.5))
            xyz = S.dirs[v] * r[v, None]
            Pl = xyz @ Rm.T + tv
            g = G.segment_ground(Pl, grid, **seg)
            h = Pl[:, 2] - grid.lookup(Pl[:, 0], Pl[:, 1])
            fgv = fg[v]
            rows.append(dict(frame=int(i), t_rel_s=float(S.meta.t_rel_s[i]), n_points=int(v.sum()),
                             n_ground=int(g.sum()), n_nonground=int((~g).sum()),
                             ground_frac=float(g.mean()), n_foreground_px=int(fg.sum()),
                             n_fg_nonground=int((fgv & ~g).sum()),
                             fg_ground_frac=float(g[fgv].mean()) if fgv.any() else np.nan,
                             n_below=int((h < seg["below"]).sum())))
            t.progress(k_ + 1, len(U), f"segmenting frame {k_ + 1}/{len(U)}")
        df = pd.DataFrame(rows)
        df.to_csv(paths.out_path(SEGCSV), index=False)
        t.output(SEGCSV)
        log.info("segmented %d frames in %.1f s", len(df), time.time() - tt0)
        t.stat("frames_processed", int(len(df)))
        t.check("all usable frames segmented", len(df) == len(U), f"{len(df)}/{len(U)}")
        gf = df.ground_frac
        t.check("ground fraction plausible", 0.2 < gf.median() < 0.9,
                f"median ground fraction {gf.median():.3f} (p5 {gf.quantile(.05):.3f}, p95 {gf.quantile(.95):.3f})")

        t.progress(4, 5, "visualisations", force=True)
        vis = make_vis(S, c, calib, grid, seg, df, plane_tab, grid_tab, log)
        for v_ in vis:
            t.output(v_)

        rep = dict(
            calibration={k_: calib[k_] for k_ in ["height_m", "pitch_deg", "roll_deg", "inlier_rmse_m",
                                                   "inlier_fraction", "normal_sensor", "d_sensor"]},
            imu_pitch_deg=cfg["imu_pitch_deg"], imu_pitch_diff_deg=calib["pitch_deg"] - cfg["imu_pitch_deg"],
            ransac_background_plane=calib["ransac_background_plane"],
            per_frame=c["pf"].to_dict("records"), per_frame_spread=calib["per_frame_spread"],
            single_plane=dict(adequate=plane_adequate, max_abs_bin_median_m=max_bias,
                              rms_plane_m=rms_plane, rms_grid_m=rms_grid,
                              residual_vs_range_plane=plane_tab.to_dict("records"),
                              residual_vs_range_grid=grid_tab.to_dict("records")),
            grid=dict(path=GRID, cell_m=grid.cell, observed_cells=int(grid_obs.sum()),
                      z_p1=float(np.percentile(gz, 1)), z_p50=float(np.median(gz)), z_p99=float(np.percentile(gz, 99)),
                      x_range=[float(grid.x0), float(grid.x0 + grid.cell * grid.z.shape[0])],
                      y_range=[float(grid.y0), float(grid.y0 + grid.cell * grid.z.shape[1])],
                      extrap_max_m=grid.extrap_max_m),
            segmentation=dict(params=seg, sigma_fit=dict(a=a, b=b, k=k), bg_ground_recall=recall,
                              tall_static_fp=fp_tall,
                              frames=int(len(df)), ground_frac=dict(median=float(gf.median()), p5=float(gf.quantile(.05)),
                                                                    p95=float(gf.quantile(.95))),
                              points_per_frame_median=float(df.n_points.median()),
                              nonground_per_frame_median=float(df.n_nonground.median()),
                              foreground_px_labelled_ground_median=float(df.fg_ground_frac.median())),
            checks=t.checks, visualisations=vis)
        save_json(rep, REPJ)
        write_md(rep, calib)
        t.output(REPJ)
        t.output(REPM)
        t.stat("ground_height_m", round(calib["height_m"], 3))
        t.stat("ground_pitch_deg", round(calib["pitch_deg"], 2))


# ------------------------------------------------------------------ visuals
def make_vis(S, c, calib, grid, seg, df, plane_tab, grid_tab, log):
    out = []
    Rm, tv = calib["R"], calib["t"]
    P = c["pts"] @ Rm.T + tv

    # 1. background BEV: plane residual + grid
    fig, ax = plt.subplots(1, 2, figsize=(17, 8))
    m = np.abs(P[:, 2]) < 0.4
    sc = ax[0].scatter(P[m, 1], P[m, 0], c=P[m, 2], s=2, cmap="coolwarm", vmin=-0.25, vmax=0.25)
    ax[0].scatter(P[~m, 1], P[~m, 0], c="k", s=0.5, alpha=0.3)
    plt.colorbar(sc, ax=ax[0], label="height above plane (m)")
    ax[0].set_title("Background (median range) cloud, level frame\ncoloured: |z|<0.4 m (ground band); black: other")
    ext = [grid.y0, grid.y0 + grid.cell * grid.z.shape[1], grid.x0, grid.x0 + grid.cell * grid.z.shape[0]]
    im = ax[1].imshow(grid.z, origin="lower", extent=ext, cmap="coolwarm", vmin=-0.25, vmax=0.25, aspect="equal")
    plt.colorbar(im, ax=ax[1], label="grid ground height (m)")
    ax[1].set_title(f"Ground height grid ({grid.cell} m cells, observed only)")
    for a_ in ax:
        a_.set_xlabel("y (m, left)")
        a_.set_ylabel("x (m, forward)")
        a_.set_xlim(25, -30)
        a_.set_ylim(-1, 35)
        a_.set_aspect("equal")
        a_.plot(0, 0, "g^", ms=10)
    p = paths.out_path(VIS + "_background_bev_grid.png")
    fig.tight_layout()
    fig.savefig(p, dpi=90)
    plt.close(fig)
    out.append(str(p.relative_to(paths.PROJECT_ROOT)))

    # 2. residual vs range
    fig, ax = plt.subplots(1, 2, figsize=(15, 5))
    for tab, lab, col in [(plane_tab, "plane", "C0"), (grid_tab, "grid", "C1")]:
        x = 0.5 * (tab.r_lo + tab.r_hi)
        ax[0].plot(x, tab["median"], "-o", color=col, label=f"{lab} median")
        ax[0].fill_between(x, tab.p05, tab.p95, color=col, alpha=0.2, label=f"{lab} p5-p95")
    ax[0].axhline(0, color="k", lw=0.5)
    ax[0].set_xlabel("horizontal range (m)")
    ax[0].set_ylabel("residual (m)")
    ax[0].set_title("Background ground-band residuals vs range")
    ax[0].legend()
    zb = P[np.abs(P[:, 2]) < 0.25, 2]
    hg = (P[:, 2] - grid.lookup(P[:, 0], P[:, 1]))[np.abs(P[:, 2]) < 0.25]
    ax[1].hist(zb, 120, alpha=0.5, label="wrt plane")
    ax[1].hist(hg, 120, alpha=0.5, label="wrt grid")
    ax[1].axvline(seg["base"], color="r", ls="--", label=f"threshold at r=0 ({seg['base']:.2f} m)")
    ax[1].set_yscale("log")
    ax[1].set_xlabel("height (m)")
    ax[1].legend()
    p = paths.out_path(VIS + "_residuals_vs_range.png")
    fig.tight_layout()
    fig.savefig(p, dpi=90)
    plt.close(fig)
    out.append(str(p.relative_to(paths.PROJECT_ROOT)))

    # 3. per-frame fits
    pf = c["pf"]
    fig, ax = plt.subplots(3, 1, figsize=(11, 8), sharex=True)
    for a_, col, lab in zip(ax, ["pitch", "roll", "height"], ["pitch (deg)", "roll (deg)", "height (m)"]):
        a_.plot(pf.t_rel_s, pf["bal_" + col], "o-", label="area-balanced (single frame)")
        a_.plot(pf.t_rel_s, pf["ransac_" + col], "s-", label="plain RANSAC (single frame)")
        a_.axhline(calib[col + ("_deg" if col != "height" else "_m")], color="k", ls="--", label="final")
        if col == "pitch":
            a_.axhline(calib["imu_pitch_deg"], color="r", ls=":", label="DIFOP IMU")
        a_.set_ylabel(lab)
    ax[0].legend(fontsize=8)
    ax[-1].set_xlabel("time (s)")
    p = paths.out_path(VIS + "_perframe_fit.png")
    fig.tight_layout()
    fig.savefig(p, dpi=90)
    plt.close(fig)
    out.append(str(p.relative_to(paths.PROJECT_ROOT)))

    # 4. time series
    fig, ax = plt.subplots(2, 1, figsize=(12, 6), sharex=True)
    ax[0].plot(df.t_rel_s, df.ground_frac, lw=0.6)
    ax[0].set_ylabel("ground fraction")
    ax[1].plot(df.t_rel_s, df.n_fg_nonground, lw=0.6, label="foreground & non-ground pts")
    ax[1].set_ylabel("points")
    ax[1].legend()
    ax[1].set_xlabel("time (s)")
    p = paths.out_path(VIS + "_seg_timeseries.png")
    fig.tight_layout()
    fig.savefig(p, dpi=90)
    plt.close(fig)
    out.append(str(p.relative_to(paths.PROJECT_ROOT)))

    # 5. before/after for representative frames: quietest, busiest, median busy
    d2 = df.sort_values("n_fg_nonground")
    picks = {"empty": int(d2.frame.iloc[len(d2) // 50]),
             "busy": int(d2.frame.iloc[-1]),
             "typical_vehicle": int(d2.frame.iloc[int(len(d2) * 0.85)])}
    for tag, i in picks.items():
        f = S.frame(i)
        Pl = f.xyz @ Rm.T + tv
        g = G.segment_ground(Pl, grid, **seg)
        h = Pl[:, 2] - grid.lookup(Pl[:, 0], Pl[:, 1])
        fig, ax = plt.subplots(1, 2, figsize=(17, 7.5))
        sc = ax[0].scatter(Pl[:, 1], Pl[:, 0], c=np.clip(Pl[:, 2], -0.5, 4), s=0.6, cmap="turbo")
        plt.colorbar(sc, ax=ax[0], label="z level (m)")
        ax[0].set_title(f"frame {i} ({tag}) - before: all {len(Pl)} points, coloured by height")
        ax[1].scatter(Pl[g, 1], Pl[g, 0], c="0.75", s=0.5, label=f"ground ({g.sum()})")
        sc = ax[1].scatter(Pl[~g, 1], Pl[~g, 0], c=np.clip(h[~g], 0, 4), s=0.8, cmap="plasma",
                           label=f"non-ground ({(~g).sum()})")
        plt.colorbar(sc, ax=ax[1], label="height above ground (m)")
        ax[1].set_title("after: ground (grey) / non-ground (by height above ground)")
        ax[1].legend(loc="upper right", markerscale=8)
        for a_ in ax:
            a_.set_xlim(25, -35)
            a_.set_ylim(-1, 45)
            a_.set_aspect("equal")
            a_.set_xlabel("y (m)")
            a_.set_ylabel("x (m)")
        p = paths.out_path(f"{VIS}_seg_bev_{tag}_f{i:04d}.png")
        fig.tight_layout()
        fig.savefig(p, dpi=85)
        plt.close(fig)
        out.append(str(p.relative_to(paths.PROJECT_ROOT)))
        cols = np.where(g[:, None], np.array([[0.45, 0.45, 0.45]]), viz.colormap(h, 0, 3.5))
        try:
            p = paths.out_path(f"{VIS}_seg_o3d_{tag}_f{i:04d}.png")
            viz.render_o3d([viz.make_pcd(Pl, cols)], p, front=[-0.75, 0.25, 0.6], lookat=[12, -4, 0],
                           up=[0, 0, 1], zoom=0.35, point_size=2.0)
            out.append(str(p.relative_to(paths.PROJECT_ROOT)))
        except Exception as e:  # rendering is optional (headless issues)
            log.warning("open3d render failed: %s", e)
    return out


def write_md(rep, calib):
    c = rep["calibration"]
    sp = rep["per_frame_spread"]
    s = rep["single_plane"]
    g = rep["segmentation"]
    L = ["# Phase 7 - Ground calibration and segmentation (08_ground_segmentation.py)", "",
         "## Ground plane (primary contract: data/processed/ground_calibration.json)", "",
         f"* method: {calib['method']}",
         f"* height **{c['height_m']:.3f} m**, pitch **{c['pitch_deg']:.2f} deg** (nose-down), "
         f"roll **{c['roll_deg']:.2f} deg**",
         f"* DIFOP IMU pitch {rep['imu_pitch_deg']} deg -> difference {rep['imu_pitch_diff_deg']:+.2f} deg",
         f"* inlier RMSE {c['inlier_rmse_m'] * 100:.1f} cm, inlier fraction {c['inlier_fraction']:.3f}",
         f"* plain RANSAC on the background cloud (dominated by dense 0-7 m returns): pitch "
         f"{rep['ransac_background_plane']['pitch_deg']:.2f}, roll {rep['ransac_background_plane']['roll_deg']:.2f}, "
         f"height {rep['ransac_background_plane']['d']:.3f} m",
         "", "### Per-frame spread (40 single frames over 300 s)", "",
         "| quantity | mean | std | min | max |", "|---|---|---|---|---|"]
    for k, v in sp.items():
        if k == "frames":
            continue
        L.append(f"| {k} | {v['mean']:.3f} | {v['std']:.4f} | {v['min']:.3f} | {v['max']:.3f} |")
    L += ["", "## Is the ground a single plane?", "",
          f"* max |median residual| over {len(s['residual_vs_range_plane'])} range bins: "
          f"{s['max_abs_bin_median_m'] * 100:.1f} cm -> single plane adequate (<= 5 cm bias): **{s['adequate']}**",
          f"* RMS of ground-band residuals: plane {s['rms_plane_m'] * 100:.1f} cm, grid {s['rms_grid_m'] * 100:.1f} cm",
          f"* ground-height grid: `{rep['grid']['path']}` ({rep['grid']['observed_cells']} observed "
          f"{rep['grid']['cell_m']} m cells, z p1/p50/p99 = {rep['grid']['z_p1']:.3f}/{rep['grid']['z_p50']:.3f}/"
          f"{rep['grid']['z_p99']:.3f} m). Lookup: `lidartg.ground.GroundGrid.load().lookup(x, y)` (level frame) -> "
          "local ground height; nearest-cell extrapolation up to "
          f"{rep['grid']['extrap_max_m']} m, plane (0) beyond.", "",
          "| range bin (m) | n | plane median (m) | plane p5..p95 | grid median | grid robust sigma |",
          "|---|---|---|---|---|---|"]
    for a, b in zip(s["residual_vs_range_plane"], s["residual_vs_range_grid"]):
        L.append(f"| {a['r_lo']:.0f}-{a['r_hi']:.0f} | {a['n']} | {a['median']:+.3f} | {a['p05']:+.3f}..{a['p95']:+.3f} "
                 f"| {b['median']:+.3f} | {b['robust_sigma']:.3f} |")
    p = g["params"]
    L += ["", "## Segmentation", "",
          f"* height above local ground h = z - grid(x,y); ground if {p['below']} m <= h <= thr(r), "
          f"thr(r) = min({p['base']:.3f} + {p['slope']:.4f} r, {p['max_thr']}) m",
          f"* derived from residual sigma(r) = {g['sigma_fit']['a']:.4f} + {g['sigma_fit']['b']:.5f} r "
          f"(robust sigma of background ground points wrt grid per range bin), k = {g['sigma_fit']['k']}, "
          "clipped to the configured min/max (min keeps a margin for frame-to-frame range noise and grid "
          "interpolation; max keeps vehicle bumpers/undercarriage > 0.35 m as non-ground).",
          f"* background ground recall {g['bg_ground_recall']:.4f}; static structures > 0.5 m labelled ground: "
          f"{g['tall_static_fp']:.4f}",
          f"* {g['frames']} usable frames: median ground fraction {g['ground_frac']['median']:.3f} "
          f"(p5 {g['ground_frac']['p5']:.3f}, p95 {g['ground_frac']['p95']:.3f}); median non-ground points/frame "
          f"{g['nonground_per_frame_median']:.0f} of {g['points_per_frame_median']:.0f}",
          f"* foreground pixels (range < background - 0.5 m) labelled ground: median fraction "
          f"{g['foreground_px_labelled_ground_median']:.3f} per frame (wheels/shadows near the ground and range noise)",
          "* per-frame counts: `data/processed/ground_seg_per_frame.csv`", "",
          "## Checks", ""]
    for ch in rep["checks"]:
        L.append(f"* [{'PASS' if ch['ok'] else 'FAIL'}] {ch['name']}: {ch['detail']}")
    L += ["", "## Visualisations", ""] + [f"* `{v}`" for v in rep["visualisations"]]
    L += ["", "## Notes / limitations", "",
          "* The ground is only observed to ~20-25 m (grazing incidence); beyond the grid's extrapolation "
          "band the plane (z = 0) is used.",
          "* Single-frame plain RANSAC is biased towards the dense near field (pitch ~21.4 deg); the "
          "area-balanced fit weights every 1 m cell equally and agrees with the IMU."]
    with open(paths.out_path(REPM), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
