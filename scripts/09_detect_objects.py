"""Phase 8: classical 3D object detection on every usable frame (owner: A3).

Static flash-LiDAR pipeline (see lidartg/detect.py and docs/INTERFACES.md §2):
per-pixel background range model -> foreground pixels -> level frame (A2's
ground calibration) -> pixel-grid + XY connected components -> oriented boxes ->
heuristic size classes. Pretrained KITTI/nuScenes detectors were assessed in
outputs/reports/09_detector_survey.md and are not used (see that report).

Outputs: outputs/detections/{detections.csv, frame_stats.csv, batches/, manifest.json},
data/processed/background_{range,spread,validfrac}.npy, outputs/visualizations/09_*,
outputs/reports/09_detection_report.{md,json}.

Usage: python scripts/09_detect_objects.py [--rebuild-bg] [--max-frames N] [--viz-only]
"""
import _bootstrap  # noqa: F401
import argparse
import hashlib
import json
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from lidartg import background, detect, detect_viz, geometry, paths, rse1, status  # noqa: E402
from lidartg.common import load_config, save_json, setup_logging  # noqa: E402
from lidartg.frames import FrameStore  # noqa: E402

SCRIPT = "09_detect_objects.py"
DET = paths.DET
BATCH_DIR = DET / "batches"
VIS = paths.VIS
COLS = ["frame", "t", "wall_ts", "det_id", "cx", "cy", "cz", "l", "w", "h", "yaw", "n_points",
        "score", "cls", "cls_source", "min_range_m", "truncated"]
BG_FILES = {"bg_range": "background_range.npy", "bg_spread": "background_spread.npy",
            "valid_frac": "background_validfrac.npy"}


def params_hash(obj) -> str:
    return hashlib.sha1(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()[:12]


# ----------------------------------------------------------------- background
def get_background(t, log, S, U, bcfg, rebuild):
    meta_p = paths.PROCESSED / "background_meta.json"
    files = {k: paths.PROCESSED / v for k, v in BG_FILES.items()}
    want = {"frames": int(len(U)), "frame_stride": bcfg["frame_stride"], "percentile": bcfg["percentile"],
            "spread_dq": bcfg["spread_dq"], "min_valid_frac": bcfg["min_valid_frac"]}
    if not rebuild and all(p.exists() for p in files.values()) and meta_p.exists():
        if json.loads(meta_p.read_text()) == want:
            bg = {k: np.load(p) for k, p in files.items()}
            bg["fov_mask"] = bg["valid_frac"] >= background.NO_RETURN_FOV_FRAC
            t.event("Loaded cached per-pixel background model")
            return bg
    t0 = time.time()
    fr = U[::int(bcfg["frame_stride"])]
    bg = background.build_background(
        S, fr, q=bcfg["percentile"], spread_dq=bcfg["spread_dq"], min_valid_frac=bcfg["min_valid_frac"],
        chunk=int(bcfg["chunk_pixels"]),
        progress=lambda d, n: t.progress(d, n, f"background model: pixels {d}/{n}"))
    for k, p in files.items():
        np.save(paths.out_path(p), bg[k])
    meta_p.write_text(json.dumps(want, indent=1))
    log.info("background from %d frames in %.1f s", len(fr), time.time() - t0)
    t.event(f"Built per-pixel background model from {len(fr)} frames ({time.time() - t0:.1f} s)")
    return bg


# ----------------------------------------------------------------- detection loop
def run_detection(t, log, S, U, bg, cfg, calib, max_frames=None):
    BATCH_DIR.mkdir(parents=True, exist_ok=True)
    man_p = DET / "manifest.json"
    ph = params_hash({"cfg": {k: v for k, v in cfg.items() if k != "run"},
                      "R": calib["R"].tolist(), "t": calib["t"].tolist(),
                      "bg": json.loads((paths.PROCESSED / "background_meta.json").read_text())})
    man = {"processed": [], "params": {"hash": ph}}
    if man_p.exists():
        old = json.loads(man_p.read_text())
        if old.get("params", {}).get("hash") == ph:
            man = old
        else:
            t.event("Detection parameters changed -> discarding old batches", "warning")
            for f in BATCH_DIR.glob("*.csv"):
                f.unlink()
    man["params"].update({"config": cfg, "calibration": {"method": calib.get("method"),
                                                          "height_m": calib.get("height_m"),
                                                          "pitch_deg": calib.get("pitch_deg")}})
    done = {tuple(x) for x in man["processed"]}
    frames = U if max_frames is None else U[:max_frames]
    B = int(cfg["run"]["batch_frames"])
    batches = [frames[k:k + B] for k in range(0, len(frames), B)]
    calc = lambda x: geometry.to_level(x, calib)  # noqa: E731
    meta = S.meta
    t_start = time.time()
    n_done = 0
    for bi, fb in enumerate(batches):
        f0, f1 = int(fb[0]), int(fb[-1])
        if (f0, f1) in done and (BATCH_DIR / f"det_{f0:05d}_{f1:05d}.csv").exists():
            n_done += len(fb)
            continue
        rows, srows = [], []
        for i in fb:
            i = int(i)
            r = S.range_m(i)
            have = np.repeat(np.asarray(S.pkt_mask[i]), rse1.BLOCKS_PER_PKT)
            dets, diag = detect.detect_frame(r, have, S.dirs, lambda p: S.point_time(i, p), bg, calc, cfg)
            sts, wts = float(meta.sensor_ts.iat[i]), float(meta.wall_ts.iat[i])
            for k, d in enumerate(dets):
                row = {c: d[c] for c in COLS if c in d}
                row.update(frame=i, wall_ts=wts + (d["t"] - sts), det_id=i * 1000 + k)
                rows.append(row)
            srows.append({"frame": i, "t_frame": sts, **diag, "n_dets": len(dets)})
            n_done += 1
            t.progress(n_done, len(frames), f"frame {i} ({n_done}/{len(frames)}), {len(dets)} dets")
        pd.DataFrame(rows, columns=COLS).to_csv(BATCH_DIR / f"det_{f0:05d}_{f1:05d}.csv", index=False,
                                                float_format="%.4f")
        pd.DataFrame(srows).to_csv(BATCH_DIR / f"stats_{f0:05d}_{f1:05d}.csv", index=False)
        man["processed"].append([f0, f1])
        man["processed"] = sorted({tuple(x) for x in man["processed"]})
        (man_p).write_text(json.dumps(man, indent=1, default=str))
    log.info("detection loop: %d frames in %.1f s", len(frames), time.time() - t_start)
    want = {(int(b[0]), int(b[-1])) for b in batches}
    det = pd.concat([pd.read_csv(BATCH_DIR / f"det_{a:05d}_{b:05d}.csv") for a, b in sorted(want)],
                    ignore_index=True)
    st = pd.concat([pd.read_csv(BATCH_DIR / f"stats_{a:05d}_{b:05d}.csv") for a, b in sorted(want)],
                   ignore_index=True)
    det["t"] = det["t"].round(6)
    det["wall_ts"] = det["wall_ts"].round(6)
    det.to_csv(paths.out_path(DET / "detections.csv"), index=False, float_format="%.6f")
    st.to_csv(paths.out_path(DET / "frame_stats.csv"), index=False)
    return det, st, frames


# ----------------------------------------------------------------- checks / report
def hotspot_fraction(det, n_frames, cell, frac):
    if det.empty:
        return 0.0, []
    ij = np.floor(det[["cx", "cy"]].to_numpy() / cell).astype(int)
    key = pd.Series(list(map(tuple, ij)))
    occ = pd.DataFrame({"k": key, "f": det["frame"].to_numpy()}).drop_duplicates().groupby("k").size()
    hot = occ[occ > frac * n_frames]
    in_hot = key.isin(set(hot.index)).mean()
    return float(in_hot), [(list(k), int(v)) for k, v in hot.items()]


def validate(t, det, st, frames, cfg, calib, bg):
    res = {}
    nf = len(frames)
    t.check("all usable frames processed", st["frame"].nunique() == nf, f"{st['frame'].nunique()}/{nf}")
    num = ["t", "wall_ts", "cx", "cy", "cz", "l", "w", "h", "yaw", "score", "min_range_m"]
    nan = int(det[num].isna().sum().sum()) if len(det) else 0
    t.check("no NaN/inf in detection numeric columns",
            nan == 0 and bool(np.isfinite(det[num].to_numpy(float)).all()), f"NaN count {nan}")
    t.check("det_id globally unique", det["det_id"].is_unique, f"{len(det)} rows")
    t.check("l >= w for all boxes", bool((det["l"] >= det["w"] - 1e-6).all()), "")
    t.check("yaw wrapped to (-pi/2, pi/2]",
            bool(((det["yaw"] > -np.pi / 2 - 1e-6) & (det["yaw"] <= np.pi / 2 + 1e-4)).all()), "")
    ft = st.set_index("frame")["t_frame"]
    dt = det["t"].to_numpy() - ft.loc[det["frame"]].to_numpy()
    t.check("object time within its frame's readout window (-5..+110 ms)",
            bool(((dt > -0.005) & (dt < 0.11)).all()) if len(det) else True,
            f"dt range {dt.min() * 1e3:.1f}..{dt.max() * 1e3:.1f} ms" if len(det) else "no dets")
    sub = st[st["n_fg_points"] >= cfg["run"]["substantial_fg_points"]]
    rate = float((sub["n_dets"] > 0).mean()) if len(sub) else float("nan")
    res["frames_with_substantial_fg"] = int(len(sub))
    res["det_rate_in_substantial_fg_frames"] = rate
    t.check("frames with substantial foreground (>=100 pts) have >=1 detection in >=90 % of cases",
            len(sub) > 0 and rate >= 0.9, f"{rate:.3f} over {len(sub)} frames")
    hf, hot = hotspot_fraction(det, nf, cfg["run"]["hotspot_cell_m"], cfg["run"]["hotspot_frac"])
    res["static_hotspot_fraction"] = hf
    res["static_hotspots"] = hot
    t.check("no persistent static false-positive hotspots (dets in cells occupied >20% of frames < 5%)",
            hf < 0.05, f"{hf:.3%} of detections, {len(hot)} hot cells")
    fov = bg["fov_mask"]
    have_bg = np.isfinite(bg["bg_range"])[fov].mean()
    res["bg_pixels_with_background_range_frac"] = float(have_bg)
    t.check("background model defined for >= 80 % of in-FOV pixels", have_bg >= 0.8, f"{have_bg:.3f}")
    cars = det[(det["cls"] == "car") & (~det["truncated"])]
    if len(cars) >= 20:
        ml, mw, mh = cars["l"].median(), cars["w"].median(), cars["h"].median()
        ok = 3.0 <= ml <= 5.5 and 1.4 <= mw <= 2.1 and 1.2 <= mh <= 2.0
        t.check("median untruncated car dims plausible (l 3-5.5, w 1.4-2.1, h 1.2-2.0 m)", ok,
                f"l={ml:.2f} w={mw:.2f} h={mh:.2f} (n={len(cars)})")
    tw = det[(det["cls"] == "two_wheeler") & (~det["truncated"])]
    if len(tw) >= 20:
        mh = tw["h"].median()
        t.check("median untruncated two-wheeler height plausible (1.1-1.9 m)", 1.1 <= mh <= 1.9,
                f"h={mh:.2f} (n={len(tw)})")
    t.check("ground calibration is A2's (08_ground_segmentation.py)",
            calib.get("created_by") == "08_ground_segmentation.py", str(calib.get("created_by")))
    return res


def dims_table(det):
    g = det.groupby("cls")
    out = {}
    for c, e in g:
        out[c] = {"n": int(len(e)), "truncated_frac": float(e["truncated"].mean()),
                  **{f"{k}_{q}": float(e[k].quantile(qq)) for k in ("l", "w", "h", "n_points", "min_range_m")
                     for q, qq in (("p10", .1), ("p50", .5), ("p90", .9))}}
    return out


# ----------------------------------------------------------------- visualisation
def pick_viz_frames(det, st, cfg):
    if cfg["run"].get("viz_frames"):
        return [int(x) for x in cfg["run"]["viz_frames"]]
    pf = det.groupby("frame")
    picks = []

    def add(f):
        if f is not None and all(abs(f - p) > 30 for p in picks):
            picks.append(int(f))
    for c in ("large_vehicle", "car"):
        e = det[(det["cls"] == c)].sort_values("n_points")
        if len(e):
            add(e.iloc[len(e) // 2]["frame"]) if c == "car" else add(e.iloc[-1]["frame"])
    add(pf.size().idxmax())
    e = det[det["cls"] == "two_wheeler"].groupby("frame").size()
    if len(e):
        add(e.sort_values().index[-1])
    e = det[det["cls"] == "pedestrian"].groupby("frame").size()
    if len(e):
        add(e.sort_values().index[len(e) // 2])
    rng = np.random.default_rng(0)
    cand = st.loc[st["n_dets"] > 0, "frame"].to_numpy()
    while len(picks) < 6 and len(cand):
        add(int(rng.choice(cand)))
    return sorted(picks[:6])


def frame_geometry(S, i, bg, cfg, calib):
    r = S.range_m(i)
    have = np.repeat(np.asarray(S.pkt_mask[i]), rse1.BLOCKS_PER_PKT)
    calc = lambda x: geometry.to_level(x, calib)  # noqa: E731
    dets, _ = detect.detect_frame(r, have, S.dirs, lambda p: S.point_time(i, p), bg, calc, cfg)
    v = np.flatnonzero(r > 0)
    xa = calc(S.dirs[v] * r[v, None])
    fgpix = np.concatenate([d["_pix"] for d in dets]) if dets else np.zeros(0, int)
    lab = np.concatenate([np.full(len(d["_pix"]), k) for k, d in enumerate(dets)]) if dets else None
    xf = calc(S.dirs[fgpix] * r[fgpix, None])
    fgmask = np.isin(v, fgpix)
    return r, dets, xa, xf, lab, fgmask


def make_visuals(t, log, S, det, st, frames, bg, cfg, calib):
    outs = []
    picks = pick_viz_frames(det, st, cfg)
    t.event(f"Rendering visualisations for frames {picks}")
    fig, axs = plt.subplots(2, 3, figsize=(24, 15))
    for ax, i in zip(axs.ravel(), picks):
        r, dets, xa, xf, lab, fgm = frame_geometry(S, i, bg, cfg, calib)
        detect_viz.bev_panel(ax, xa, xf, dets, f"frame {i}: {len(dets)} detections "
                             f"(dashed = truncated)", xlim=(-25, 12), ylim=(0, 24), fg_lab=lab)
        p = paths.out_path(VIS / f"09_frame_{i:05d}_o3d.png")
        try:
            detect_viz.o3d_frame(xa, fgm, dets, p)
            outs.append(p)
        except Exception as e:  # rendering must not kill the phase
            log.warning("open3d render failed for frame %d: %s", i, e)
    fig.suptitle("Phase 8 detections, level-frame BEV (heuristic classes; boxes = visible extent)")
    plt.tight_layout()
    p = paths.out_path(VIS / "09_bev_representative.png")
    fig.savefig(p, dpi=70)
    plt.close(fig)
    outs.append(p)

    # BEV montage over time
    sel = frames[np.linspace(0, len(frames) - 1, 16).astype(int)]
    fig, axs = plt.subplots(4, 4, figsize=(24, 22))
    for ax, i in zip(axs.ravel(), sel):
        r, dets, xa, xf, lab, _ = frame_geometry(S, int(i), bg, cfg, calib)
        detect_viz.bev_panel(ax, xa[::3], xf, dets, f"frame {int(i)}  t={i / 10:.0f}s  n={len(dets)}",
                             xlim=(-25, 12), ylim=(0, 24), fg_lab=lab)
    plt.tight_layout()
    p = paths.out_path(VIS / "09_bev_montage.png")
    fig.savefig(p, dpi=55)
    plt.close(fig)
    outs.append(p)

    # sanity analysis
    fig, axs = plt.subplots(2, 3, figsize=(20, 11))
    a = axs[0, 0]
    per = st.set_index("frame")["n_dets"]
    a.plot(per.index / 10.0, per.to_numpy(), lw=0.5, color="0.6", label="per frame")
    a.plot(per.index / 10.0, per.rolling(50, center=True, min_periods=1).mean().to_numpy(), "r",
           label="5 s mean")
    a.set_xlabel("time since start [s] (frame/10)")
    a.set_ylabel("detections")
    a.legend()
    a.set_title("detections per frame")
    a = axs[0, 1]
    for c, e in det.groupby("cls"):
        a.scatter(e["cy"], e["cx"], s=1, label=f"{c} ({len(e)})",
                  color=detect_viz.CLS_COLORS.get(c, "k"))
    a.set_xlim(12, -30)
    a.set_ylim(0, 30)
    a.set_aspect("equal")
    a.set_facecolor("0.1")
    a.legend(markerscale=6, fontsize=7)
    a.set_title("all detection centres (level BEV)")
    a = axs[0, 2]
    det["cls"].value_counts().plot.bar(ax=a)
    a.set_title("detections per heuristic class")
    for a, k, rng_ in zip(axs[1], ("l", "w", "h"), ((0, 10), (0, 3.5), (0, 4))):
        for c, e in det.groupby("cls"):
            a.hist(e[k].clip(*rng_), bins=60, range=rng_, histtype="step", lw=1.3, label=c,
                   color=detect_viz.CLS_COLORS.get(c, "k"))
        a.set_title(f"{k} [m] (visible extent = lower bound)")
        a.legend(fontsize=7)
    plt.tight_layout()
    p = paths.out_path(VIS / "09_detection_sanity.png")
    fig.savefig(p, dpi=70)
    plt.close(fig)
    outs.append(p)
    return outs, picks


def write_report(res, det, st, frames, cfg, calib, picks, runtime):
    dims = dims_table(det)
    pf = st["n_dets"]
    rep = {"frames_processed": int(st["frame"].nunique()), "detections_total": int(len(det)),
           "frames_with_detections": int((pf > 0).sum()),
           "detections_per_frame": {"mean": float(pf.mean()), "median": float(pf.median()),
                                    "max": int(pf.max())},
           "by_class": det["cls"].value_counts().to_dict(),
           "truncated_frac": float(det["truncated"].mean()) if len(det) else None,
           "score_median": float(det["score"].median()) if len(det) else None,
           "dims_by_class": dims, "validation": res, "viz_frames": picks,
           "runtime_s": runtime, "detector": "classical background-subtraction + pixel-grid clustering",
           "cls_source": "heuristic_size",
           "calibration": {k: calib.get(k) for k in ("height_m", "pitch_deg", "roll_deg", "created_by")},
           "config": cfg}
    save_json(rep, paths.REP / "09_detection_report.json")
    lines = ["# Phase 8 — 3D object detection report", "",
             "Detector: classical static-sensor pipeline (per-pixel background range model → foreground → "
             "level frame via A2's ground calibration → pixel-grid + XY connected components → min-area "
             "oriented boxes → heuristic size classes). Why not a pretrained network: see "
             "`09_detector_survey.md`.", "",
             "**All classes are heuristic** (`cls_source=heuristic_size`) and computed from the *visible* "
             "extent of each object; dimensions are lower bounds. No ground truth exists, so no accuracy "
             "is claimed.", "",
             "## Numbers", "",
             f"* frames processed: {rep['frames_processed']} (all usable frames)",
             f"* detections: {rep['detections_total']}; frames with ≥1 detection: "
             f"{rep['frames_with_detections']} ({rep['frames_with_detections'] / max(1, len(st)):.1%})",
             f"* detections/frame: mean {rep['detections_per_frame']['mean']:.2f}, median "
             f"{rep['detections_per_frame']['median']:.0f}, max {rep['detections_per_frame']['max']}",
             f"* truncated fraction: {rep['truncated_frac']:.1%}",
             f"* frames with ≥{cfg['run']['substantial_fg_points']} foreground points: "
             f"{res['frames_with_substantial_fg']}, of which {res['det_rate_in_substantial_fg_frames']:.1%} "
             "have a detection",
             f"* static-hotspot fraction (detections in 1 m cells occupied in >20 % of frames): "
             f"{res['static_hotspot_fraction']:.2%}",
             f"* runtime: {runtime:.0f} s", "", "## By heuristic class (visible dimensions, p10 / p50 / p90)", "",
             "| class | n | truncated | l [m] | w [m] | h [m] | points | min range [m] |",
             "|---|---|---|---|---|---|---|---|"]
    for c, d in sorted(dims.items(), key=lambda x: -x[1]["n"]):
        f3 = lambda k: f"{d[k + '_p10']:.2f} / {d[k + '_p50']:.2f} / {d[k + '_p90']:.2f}"  # noqa: E731
        lines.append(f"| {c} | {d['n']} | {d['truncated_frac']:.0%} | {f3('l')} | {f3('w')} | {f3('h')} | "
                     f"{d['n_points_p10']:.0f} / {d['n_points_p50']:.0f} / {d['n_points_p90']:.0f} | "
                     f"{f3('min_range_m')} |")
    lines += ["", "## Visualisations", "",
              "* `outputs/visualizations/09_bev_representative.png` — 6 representative frames (BEV, labels)",
              "* `outputs/visualizations/09_frame_<frame>_o3d.png` — Open3D renders with 3D boxes "
              "(blue = foreground points; red car, orange large vehicle, cyan two-wheeler, green pedestrian, "
              "grey unknown)",
              "* `outputs/visualizations/09_bev_montage.png` — 16 frames spread over the 300 s",
              "* `outputs/visualizations/09_detection_sanity.png` — detections/frame, positions, dims", "",
              "## Known failure modes", "",
              "* Dimensions are visible-extent lower bounds (only near sides seen); `truncated` marks objects at "
              "the grid/FOV edge or behind a nearer above-ground surface.",
              "* Objects closer than ~0.5 m to each other (riders side by side, pedestrian beside a bike) merge "
              "into one cluster; a vehicle can split when large parts return nothing (glass, dark paint).",
              "* Vehicles stationary for more than ~30 % of the sequence would be absorbed into the background "
              "(p70 background); the static-hotspot check above found no 1 m cell occupied in >20 % of frames, "
              "but long queues / parked vehicles would break this.",
              "* Heuristic classes overlap: a walking pedestrian seen at an angle may be labelled two_wheeler and "
              "vice versa; car vs. large_vehicle uses visible length/height only.",
              "* Few points beyond ~25 m (ground visible only to ~15 m, hedge/wall behind the road), so far "
              "objects are small fragments with low scores.",
              "* Per-point timestamps: an object's points span a few ms of the 95.7 ms readout; `t` is their mean.",
              "", "## Validation checks", "", "See the phase-8 checks in project_status.json (all listed in the "
              "script `validate()`)."]
    p = paths.out_path(paths.REP / "09_detection_report.md")
    p.write_text("\n".join(lines), encoding="utf-8")
    return rep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rebuild-bg", action="store_true")
    ap.add_argument("--max-frames", type=int, default=None)
    ap.add_argument("--no-viz", action="store_true")
    a = ap.parse_args()
    log = setup_logging(SCRIPT)
    cfg = detect.merge_cfg(load_config("detection"))
    with status.task(SCRIPT, phase=8, activity="Classical 3D object detection (background subtraction)",
                     inputs=["data/extracted/frames/", "data/processed/ground_calibration.json",
                             "configs/detection.yaml"],
                     outputs=["outputs/detections/", "outputs/visualizations/09_*",
                              "outputs/reports/09_detection_report.md"]) as t:
        t0 = time.time()
        if not geometry.CALIB_PATH.exists():
            raise FileNotFoundError("data/processed/ground_calibration.json missing — run 08 (A2) first")
        calib = geometry.load_calibration()
        t.event(f"Ground calibration: h={calib['height_m']:.3f} m pitch={calib.get('pitch_deg', 0):.2f} deg "
                f"({calib.get('created_by')})")
        S = FrameStore()
        U = S.usable()
        bg = get_background(t, log, S, U, cfg["background"], a.rebuild_bg)
        det, st, frames = run_detection(t, log, S, U, bg, cfg, calib, a.max_frames)
        t.event(f"Detection done: {len(det)} detections in {st['frame'].nunique()} frames")
        t.stat("frames_processed", int(st["frame"].nunique()))
        t.stat("detections_total", int(len(det)))
        t.stat("detections_by_class", {k: int(v) for k, v in det["cls"].value_counts().items()})
        res = validate(t, det, st, frames, cfg, calib, bg)
        picks = []
        if not a.no_viz:
            outs, picks = make_visuals(t, log, S, det, st, frames, bg, cfg, calib)
            for o in outs:
                t.output(o)
        rep = write_report(res, det, st, frames, cfg, calib, picks, time.time() - t0)
        log.info("report: %s", json.dumps({k: rep[k] for k in ("frames_processed", "detections_total",
                                                                 "frames_with_detections", "by_class")}))
        if a.max_frames is not None:
            t.incomplete(f"partial run: first {a.max_frames} usable frames only")


if __name__ == "__main__":
    main()
