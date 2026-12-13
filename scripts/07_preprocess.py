"""Phase 6: point-cloud preprocessing (invalid removal, level-frame ROI, outlier removal,
voxel downsampling) on every usable frame, with per-stage point counts.

* Pipeline: lidartg.preprocess.preprocess_frame (parameters: configs/preprocessing.yaml
  section ``preprocess``). Runs over all usable frames in resumable batches
  (data/processed/preprocess_counts/batch_<f0>_<f1>.csv + manifest.json), merged into
  data/processed/preprocess_counts.csv.
* Vehicle-geometry preservation is measured on every frame: object points
  (foreground vs the per-pixel background, > 0.3 m above ground, inside the ROI)
  retained by the outlier filters, and cluster dimensions before/after the full
  pipeline on the representative frames.
* Processed clouds are saved ONLY for the representative frames (06 report):
  data/processed/preprocessed_pcd/f<frame>.pcd (level frame; fields intensity,
  height_above_ground) + manifest.json.

Usage: python scripts/07_preprocess.py [--redo]
"""
import _bootstrap  # noqa: F401
import argparse
import json
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from lidartg import geometry, paths, status, viz
from lidartg import ground as G
from lidartg import preprocess as PP
from lidartg.common import load_config, load_json, save_json, setup_logging
from lidartg.frames import FrameStore

SCRIPT = "07_preprocess.py"
BATCHDIR = "data/processed/preprocess_counts"
COUNTS = "data/processed/preprocess_counts.csv"
PCDDIR = "data/processed/preprocessed_pcd"
REPJ = "outputs/reports/07_preprocessing.json"
REPM = "outputs/reports/07_preprocessing.md"
VIS = "outputs/visualizations/07_preprocess"
REP06 = "outputs/reports/06_representative_frames.json"
BGNPY = "data/processed/background_range_median.npy"
STAGES = ["raw", "valid", "roi", "sor", "ror", "voxel"]


def run_frame(S, i, calib, grid, bg, cfg, keep=False):
    f = S.frame(int(i))
    t0 = time.perf_counter()
    cf = dict(cfg, voxel_m=0.0)
    o = PP.preprocess_frame(f.xyz, f.intensity, calib, grid, cf)
    t1 = time.perf_counter()
    Pd, attrs, _ = PP.voxel_downsample(o["P"], cfg["voxel_m"], np.c_[o["intensity"], o["h"]])
    t2 = time.perf_counter()
    counts = dict(o["counts"], voxel=int(len(Pd)))
    # vehicle-preservation metric: object points in ROI before vs after outlier filters
    fg = PP.foreground_mask(S.range_m(int(i)), bg, cfg["fg_margin_m"], cfg["fg_margin_rel"])
    P_all = f.xyz.astype(np.float64) @ calib["R"].T + calib["t"]
    h_all = G.height_above_ground(P_all, grid)
    roi = cfg["roi"]
    in_roi = PP.roi_mask(P_all, roi["x_range"], roi["y_range"], roi["h_range"], h_all) & \
        PP.valid_mask(f.xyz, cfg["min_range_m"], cfg["max_range_m"])
    obj = fg[f.pixel] & (h_all > cfg["fg_min_height_m"]) & in_roi
    kept = np.zeros(len(f.xyz), bool)
    kept[o["idx"]] = True
    rec = dict(frame=int(i), **{f"n_{k}": v for k, v in counts.items()},
               n_obj_roi=int(obj.sum()), n_obj_kept=int((obj & kept).sum()),
               n_static_roi=int((in_roi & ~obj).sum()), n_static_kept=int((in_roi & ~obj & kept).sum()),
               t_filters_ms=1e3 * (t1 - t0), t_voxel_ms=1e3 * (t2 - t1))
    if keep:
        return rec, dict(f=f, P_all=P_all, h_all=h_all, kept=kept, obj=obj, in_roi=in_roi, o=o, Pd=Pd, attrs=attrs)
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--redo", action="store_true", help="ignore finished batches")
    args = ap.parse_args()
    log = setup_logging(SCRIPT)
    cfg = load_config("preprocessing")["preprocess"]
    S = FrameStore()
    U = S.usable()
    with status.task(SCRIPT, phase=6, activity="Point-cloud preprocessing (all usable frames)",
                     inputs=["data/extracted/frames/", "data/processed/ground_calibration.json", REP06],
                     outputs=[COUNTS, PCDDIR + "/", REPJ, REPM]) as t:
        calib = geometry.load_calibration()
        grid = G.GroundGrid.load()
        bg = np.load(paths.resolve(BGNPY))
        rep06 = load_json(REP06)
        reps = rep06["frame_ids"]
        man_p = paths.out_path(f"{BATCHDIR}/manifest.json")
        man = json.loads(man_p.read_text()) if man_p.exists() and not args.redo else {"processed": [], "params": cfg}
        if man.get("params") != cfg:
            log.info("parameters changed -> recomputing all batches")
            man = {"processed": [], "params": cfg}
        B = cfg["batch_frames"]
        done = {tuple(x) for x in man["processed"]}
        n_done = 0
        for b0 in range(0, len(U), B):
            ids = U[b0:b0 + B]
            key = (int(ids[0]), int(ids[-1]))
            bp = paths.out_path(f"{BATCHDIR}/batch_{key[0]:04d}_{key[1]:04d}.csv")
            if key in done and bp.exists():
                n_done += len(ids)
                continue
            rows = []
            for i in ids:
                rows.append(run_frame(S, i, calib, grid, bg, cfg))
                n_done += 1
                t.progress(n_done, len(U), f"preprocessed {n_done}/{len(U)} frames")
            pd.DataFrame(rows).to_csv(bp, index=False)
            man["processed"].append(list(key))
            man_p.write_text(json.dumps(man, indent=1))
            log.info("batch %s done", key)
        df = pd.concat([pd.read_csv(paths.resolve(f"{BATCHDIR}/batch_{a:04d}_{b:04d}.csv"))
                        for a, b in sorted(map(tuple, man["processed"]))]).sort_values("frame")
        df.to_csv(paths.out_path(COUNTS), index=False)
        t.stat("frames_processed", int(len(df)))
        t.check("all usable frames preprocessed", len(df) == len(U) and set(df.frame) == set(map(int, U)),
                f"{len(df)}/{len(U)}")
        mono = all((df[f"n_{a}"] >= df[f"n_{b}"]).all() for a, b in zip(STAGES[:-1], STAGES[1:]))
        t.check("stage counts monotonically non-increasing", mono, "raw>=valid>=roi>=sor>=ror>=voxel")
        obj_ret = df.n_obj_kept.sum() / max(df.n_obj_roi.sum(), 1)
        stat_ret = df.n_static_kept.sum() / max(df.n_static_roi.sum(), 1)
        t.check("object (vehicle) points retained by outlier filters >= 97 %", obj_ret >= 0.97,
                f"{obj_ret:.4f} of {df.n_obj_roi.sum()} foreground object points kept (static: {stat_ret:.4f})")

        # ---- representative frames: save processed PCDs, dimensions before/after, visuals
        pman, dims, vis = [], [], []
        acfg = load_config("preprocessing")["analysis"]
        for k, i in enumerate(reps):
            rec, d = run_frame(S, i, calib, grid, bg, cfg, keep=True)
            p = paths.out_path(f"{PCDDIR}/f{i:04d}.pcd")
            PP.write_pcd(p, d["Pd"], {"intensity": d["attrs"][:, 0].astype(np.float32),
                                      "height_above_ground": d["attrs"][:, 1].astype(np.float32)})
            cat = next(s["category"] for s in rep06["representative_frames"] if s["frame"] == i)
            pman.append(dict(frame=int(i), category=cat, file=str(p.relative_to(paths.PROJECT_ROOT)),
                             n_points=int(len(d["Pd"])), t_rel_s=float(S.meta.t_rel_s[i]),
                             wall_ts=float(S.meta.wall_ts[i]), counts={s: rec[f"n_{s}"] for s in STAGES}))
            dims += dim_compare(i, d, acfg)
            if cat in ("multiple_vehicles", "large_vehicle", "empty") and \
                    sum(v["category"] == cat for v in pman) == 1:
                vis += before_after(i, cat, d)
        save_json({"frame": "level (lidartg.geometry.to_level)", "fields": ["x", "y", "z", "intensity",
                                                                           "height_above_ground"],
                   "params": cfg, "frames": pman}, f"{PCDDIR}/manifest.json")
        t.check("processed PCDs saved for representative frames", len(pman) == len(reps), f"{len(pman)} files")
        dd = pd.DataFrame(dims)
        if len(dd):
            for c in ["length", "width", "h95"]:
                dd[f"d_{c}"] = dd[f"{c}_after"] - dd[f"{c}_before"]
            err = dd[["d_length", "d_width", "d_h95"]].abs().quantile(0.9)
            t.check("vehicle cluster dimensions preserved (p90 |change| <= 0.15 m)", (err <= 0.15).all(),
                    f"p90 |dL|={err.d_length:.3f}, |dW|={err.d_width:.3f}, |dH95|={err.d_h95:.3f} m over {len(dd)} clusters")
        vis += stage_plots(df)
        rep = dict(params=cfg, frames=int(len(df)),
                   stage_counts={s: dict(mean=float(df[f"n_{s}"].mean()), median=float(df[f"n_{s}"].median()),
                                         min=int(df[f"n_{s}"].min()), max=int(df[f"n_{s}"].max())) for s in STAGES},
                   object_point_retention=float(obj_ret), static_point_retention=float(stat_ret),
                   timing_ms=dict(filters_median=float(df.t_filters_ms.median()), voxel_median=float(df.t_voxel_ms.median())),
                   dimension_check=dd.to_dict("records"),
                   dimension_change_summary={c: dict(median=float(dd[f"d_{c}"].median()), p90_abs=float(dd[f"d_{c}"].abs().quantile(.9)))
                                             for c in ["length", "width", "h95"]} if len(dd) else {},
                   representative_pcds=pman, visualisations=vis, checks=t.checks)
        save_json(rep, REPJ)
        write_md(rep)
        for o in [COUNTS, f"{PCDDIR}/manifest.json", REPJ, REPM]:
            t.output(o)


def dim_compare(i, d, acfg):
    """Cluster dimensions of the main object clusters, raw (all ROI object points) vs after pipeline."""
    out = []
    P, h = d["P_all"][d["obj"]], d["h_all"][d["obj"]]
    lab = PP.bev_components(P, acfg["bev_cell_m"], acfg["bev_x_range"], acfg["bev_y_range"], 100)
    cl = PP.cluster_summary(P, h, lab)
    Pd, hd = d["Pd"], d["attrs"][:, 1]
    for c in cl:
        if c["h95"] < acfg["cluster_min_height_m"] or c["length"] < acfg["cluster_min_length_m"]:
            continue
        m0 = lab == c["cluster"]
        lo, hi = P[m0].min(0) - 0.05, P[m0].max(0) + 0.05
        m1 = np.all((Pd >= lo) & (Pd <= hi), axis=1) & (hd > 0.3)
        if m1.sum() < 5:
            continue
        a = PP.cluster_summary(Pd[m1], hd[m1], np.zeros(m1.sum(), int))[0]
        out.append(dict(frame=int(i), cx=c["cx"], cy=c["cy"], n_before=c["n"], n_after=a["n"],
                        length_before=c["length"], length_after=a["length"], width_before=c["width"],
                        width_after=a["width"], h95_before=c["h95"], h95_after=a["h95"]))
    return out


def before_after(i, cat, d):
    out = []
    P, kept, in_roi = d["P_all"], d["kept"], d["in_roi"]
    fig, ax = plt.subplots(1, 2, figsize=(18, 8))
    ax[0].scatter(P[:, 1], P[:, 0], s=0.4, c=viz.colormap(np.clip(P[:, 2], -0.5, 4), -0.5, 4))
    ax[0].set_title(f"frame {i} ({cat}) BEFORE: {len(P)} valid points (colour = height)")
    Pd, hd = d["Pd"], d["attrs"][:, 1]
    ax[1].scatter(Pd[:, 1], Pd[:, 0], s=0.6, c=viz.colormap(np.clip(hd, -0.2, 4), -0.2, 4))
    rem = in_roi & ~kept
    ax[1].scatter(P[rem, 1], P[rem, 0], s=6, c="r", marker="x", label=f"outliers removed ({rem.sum()})")
    ax[1].set_title(f"AFTER: ROI + SOR + ROR + voxel -> {len(Pd)} points")
    ax[1].legend(loc="upper right")
    for a in ax:
        a.set_xlim(25, -50)
        a.set_ylim(-3, 50)
        a.set_aspect("equal")
        a.set_xlabel("y (m)")
        a.set_ylabel("x (m)")
    p = paths.out_path(f"{VIS}_before_after_bev_{cat}_f{i:04d}.png")
    fig.tight_layout()
    fig.savefig(p, dpi=80)
    plt.close(fig)
    out.append(str(p.relative_to(paths.PROJECT_ROOT)))
    for tag, pts, col in [("before", P, viz.colormap(np.clip(P[:, 2], -0.5, 4), -0.5, 4)),
                          ("after", Pd, viz.colormap(np.clip(hd, -0.2, 4), -0.2, 4))]:
        p = paths.out_path(f"{VIS}_o3d_{tag}_{cat}_f{i:04d}.png")
        try:
            viz.render_o3d([viz.make_pcd(pts, col)], p, front=[-0.8, 0.15, 0.6], lookat=[10, -4, 0],
                           up=[0, 0, 1], zoom=0.25, size=(1200, 800), point_size=2.0)
            out.append(str(p.relative_to(paths.PROJECT_ROOT)))
        except Exception:
            pass
    return out


def stage_plots(df):
    fig, ax = plt.subplots(1, 2, figsize=(15, 5))
    med = [df[f"n_{s}"].median() for s in STAGES]
    ax[0].bar(STAGES, med, color="C0")
    for k, v in enumerate(med):
        ax[0].text(k, v, f"{v:.0f}", ha="center", va="bottom")
    ax[0].set_ylabel("points / frame (median)")
    ax[0].set_title("Per-stage point counts (all usable frames)")
    for s in STAGES[1:]:
        ax[1].plot(df.frame, df[f"n_{s}"], lw=0.5, label=s)
    ax[1].legend()
    ax[1].set_xlabel("frame")
    p = paths.out_path(f"{VIS}_stage_counts.png")
    fig.tight_layout()
    fig.savefig(p, dpi=85)
    plt.close(fig)
    return [str(p.relative_to(paths.PROJECT_ROOT))]


def write_md(rep):
    c = rep["params"]
    L = ["# Phase 6 - Point-cloud preprocessing (07_preprocess.py)", "",
         "Pipeline (`lidartg.preprocess.preprocess_frame`, config `configs/preprocessing.yaml: preprocess`):", "",
         f"1. **invalid removal**: no-return pixels, non-finite, range outside [{c['min_range_m']}, {c['max_range_m']}] m",
         f"2. **ROI (level frame)**: x {c['roi']['x_range']}, y {c['roi']['y_range']}, height above local ground "
         f"{c['roi']['h_range']} m - covers both lanes to ~45 m along the preliminary road axis (06 report) and removes the "
         "tree canopy (> 4.5 m) and below-ground returns",
         f"3. **statistical outlier removal**: k={c['statistical_outlier']['k']}, std_ratio={c['statistical_outlier']['std_ratio']}, "
         "range-adaptive (k-NN distance divided by range, because the E1R's angular spacing grows linearly with range)",
         f"4. **radius outlier removal**: >= {c['radius_outlier']['min_neighbors']} neighbours within "
         f"{c['radius_outlier']['radius_m']} + {c['radius_outlier']['range_scale']} x range m",
         f"5. **voxel downsampling**: {c['voxel_m']} m centroid voxels (intensity and height averaged)", "",
         "Why these values: the static-scene range noise is ~1 cm (<= 6 cm beyond 20 m) and the decoded data has "
         "virtually no isolated spikes, so the outlier filters are deliberately mild; they mainly remove isolated "
         "vegetation/edge returns. The voxel (8 cm) is well below the vehicle-dimension tolerance and mainly thins the "
         "very dense near field (1-2 cm spacing at < 3 m). Detection can also run on the un-downsampled output "
         "(`voxel_m: 0`).", "",
         "## Per-stage point counts (all usable frames)", "", "| stage | mean | median | min | max |", "|---|---|---|---|---|"]
    for s, v in rep["stage_counts"].items():
        L.append(f"| {s} | {v['mean']:.0f} | {v['median']:.0f} | {v['min']} | {v['max']} |")
    L += ["", f"* frames: {rep['frames']}; per-frame counts: `data/processed/preprocess_counts.csv`",
          f"* foreground object points (vehicles etc.) retained by the outlier filters: **{rep['object_point_retention'] * 100:.2f} %**; "
          f"static ROI points retained: {rep['static_point_retention'] * 100:.2f} %",
          f"* timing: filters {rep['timing_ms']['filters_median']:.0f} ms/frame, voxel {rep['timing_ms']['voxel_median']:.0f} ms/frame (median)",
          "", "## Vehicle dimensions before/after (representative frames)", ""]
    if rep["dimension_change_summary"]:
        for k, v in rep["dimension_change_summary"].items():
            L.append(f"* {k}: median change {v['median'] * 100:+.1f} cm, p90 |change| {v['p90_abs'] * 100:.1f} cm")
        L.append(f"* clusters compared: {len(rep['dimension_check'])}")
    L += ["", "## Saved processed clouds (representative frames only)", "",
          "`data/processed/preprocessed_pcd/f<frame>.pcd` (binary PCD, level frame, fields x y z intensity "
          "height_above_ground) + `manifest.json`. All other frames are processed on the fly by "
          "`preprocess_frame` (no 3000-file copy).", "", "## Checks", ""]
    for ch in rep["checks"]:
        L.append(f"* [{'PASS' if ch['ok'] else 'FAIL'}] {ch['name']}: {ch['detail']}")
    L += ["", "## Visualisations", ""] + [f"* `{v}`" for v in rep["visualisations"]]
    with open(paths.out_path(REPM), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
