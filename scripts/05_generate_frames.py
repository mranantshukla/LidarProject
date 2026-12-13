"""Phase 4: export decoded frames as PCD / PLY / KITTI .bin point clouds.

Exported sets (default):
  (a) the representative frames selected by 06_analyze_frames.py;
  (b) one contiguous 30 s window (300 frames), chosen as the window with the most
      vehicle-like clusters (data/processed/frame_analysis.csv), override with
      --window-start <t_rel_s>.
  --all exports every usable frame instead (about 1.3 MB/frame x 2999 frames,
  ~4 GB for the three formats - only do this if really needed).

All formats are in the LEVEL frame (lidartg.geometry.to_level: z = height above the
ground plane, origin on the ground below the sensor):
  pcd/f<frame>.pcd       binary PCD v0.7, fields x y z intensity(uint8) t_offset(float32 s,
                         per-point time - frame sensor_ts) pixel(uint32)
  ply/f<frame>.ply       binary little-endian PLY with the same properties
  kitti_bin/f<frame>.bin float32 x, y, z, intensity/255 (KITTI velodyne layout)
Written in batches of 50 frames with data/pointclouds/manifest.json (resumable) and
data/pointclouds/frame_metadata.csv; README.md documents the layout.

Usage: python scripts/05_generate_frames.py [--all] [--window-start S] [--formats pcd ply kitti_bin]
"""
import _bootstrap  # noqa: F401
import argparse
import json

import numpy as np
import open3d as o3d
import pandas as pd

from lidartg import geometry, paths, status, viz
from lidartg import preprocess as PP
from lidartg.common import load_json, save_json, setup_logging
from lidartg.frames import FrameStore

SCRIPT = "05_generate_frames.py"
OUT = "data/pointclouds"
MAN = f"{OUT}/manifest.json"
META = f"{OUT}/frame_metadata.csv"
README = f"{OUT}/README.md"
REP06 = "outputs/reports/06_representative_frames.json"
FA = "data/processed/frame_analysis.csv"
BATCH = 50
EXT = {"pcd": "pcd", "ply": "ply", "kitti_bin": "bin"}


def choose_window(fa, start=None, length_s=30.0):
    if start is None:
        v = fa.set_index("frame").n_vehicle_like
        n = int(round(length_s * 10))
        roll = v.rolling(n).sum()
        end = int(roll.idxmax())
        f0 = end - n + 1
        start = float(fa.set_index("frame").t_rel_s.get(f0, fa.t_rel_s.iloc[0]))
        reason = f"max vehicle-like clusters in any {length_s:.0f} s window ({roll.max():.0f})"
    else:
        reason = "user-specified --window-start"
    m = (fa.t_rel_s >= start) & (fa.t_rel_s < start + length_s)
    return fa.frame[m].astype(int).tolist(), float(start), reason


def export_frame(S, i, calib, formats):
    f = S.frame(int(i))
    P = geometry.to_level(f.xyz, calib)
    toff = (f.t - f.sensor_ts).astype(np.float32)
    fields = {"intensity": f.intensity.astype(np.uint8), "t_offset": toff, "pixel": f.pixel.astype(np.uint32)}
    files = {}
    for fmt in formats:
        p = paths.out_path(f"{OUT}/{fmt}/f{int(i):04d}.{EXT[fmt]}")
        if fmt == "pcd":
            PP.write_pcd(p, P, fields)
        elif fmt == "ply":
            PP.write_ply(p, P, fields)
        else:
            PP.write_kitti_bin(p, P, f.intensity / 255.0)
        files[fmt] = str(p.relative_to(paths.PROJECT_ROOT)).replace("\\", "/")
    return dict(frame=int(i), sensor_ts=f.sensor_ts, wall_ts=f.wall_ts, n_points=int(len(P)), files=files)


def verify(S, rec, calib):
    """Re-read exported files and compare with the source frame."""
    f = S.frame(rec["frame"])
    P = geometry.to_level(f.xyz, calib)
    errs = {}
    if "pcd" in rec["files"]:
        d = PP.read_pcd(paths.resolve(rec["files"]["pcd"]))
        errs["pcd"] = float(np.abs(np.c_[d["x"], d["y"], d["z"]] - P).max()) if len(d["x"]) == len(P) else np.inf
        errs["pcd_intensity_equal"] = bool(np.array_equal(d["intensity"], f.intensity))
        pc = o3d.io.read_point_cloud(str(paths.resolve(rec["files"]["pcd"])))
        errs["pcd_open3d_npts"] = int(len(pc.points))
    if "ply" in rec["files"]:
        pc = o3d.io.read_point_cloud(str(paths.resolve(rec["files"]["ply"])))
        q = np.asarray(pc.points)
        errs["ply"] = float(np.abs(q - P).max()) if len(q) == len(P) else np.inf
    if "kitti_bin" in rec["files"]:
        a = PP.read_kitti_bin(paths.resolve(rec["files"]["kitti_bin"]))
        errs["kitti_bin"] = float(np.abs(a[:, :3] - P).max()) if len(a) == len(P) else np.inf
        errs["kitti_refl_range_ok"] = bool(a[:, 3].min() >= 0 and a[:, 3].max() <= 1)
    return errs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="export every usable frame (~4 GB)")
    ap.add_argument("--window-start", type=float, default=None, help="start of the 30 s window (t_rel_s)")
    ap.add_argument("--formats", nargs="+", default=["pcd", "ply", "kitti_bin"], choices=list(EXT))
    args = ap.parse_args()
    log = setup_logging(SCRIPT)
    S = FrameStore()
    U = S.usable()
    with status.task(SCRIPT, phase=4, activity="Exporting frames to PCD/PLY/KITTI-bin (level frame)",
                     inputs=["data/extracted/frames/", "data/processed/ground_calibration.json", REP06, FA],
                     outputs=[f"{OUT}/pcd/", f"{OUT}/ply/", f"{OUT}/kitti_bin/", MAN, META, README]) as t:
        calib = geometry.load_calibration()
        rep06 = load_json(REP06)
        reps = [int(x) for x in rep06["frame_ids"]]
        fa = pd.read_csv(paths.resolve(FA))
        win, wstart, wreason = choose_window(fa, args.window_start)
        sets = {"representative": reps, "window_30s": win}
        if args.all:
            sets["all"] = [int(x) for x in U]
        frames = sorted(set().union(*sets.values()))
        t.event(f"Export: {len(reps)} representative + {len(win)} window frames (t={wstart:.1f}-{wstart + 30:.1f} s, "
                f"{wreason}){' + ALL' if args.all else ''} -> {len(frames)} unique frames")
        man_p = paths.out_path(MAN)
        man = json.loads(man_p.read_text()) if man_p.exists() else {}
        if man.get("formats") != args.formats or man.get("calib_d") != calib["d_sensor"]:
            man = {"frames": {}}
        man.update(formats=args.formats, calib_d=calib["d_sensor"], coordinate_frame="level",
                   sets=sets, window={"start_t_rel_s": wstart, "length_s": 30.0, "reason": wreason})
        todo = [i for i in frames if str(i) not in man["frames"] or
                not all(paths.resolve(p).exists() for p in man["frames"][str(i)]["files"].values())]
        log.info("%d frames to export (%d already done)", len(todo), len(frames) - len(todo))
        for b0 in range(0, len(todo), BATCH):
            for i in todo[b0:b0 + BATCH]:
                man["frames"][str(i)] = export_frame(S, i, calib, args.formats)
            man_p.write_text(json.dumps(man, indent=1))  # checkpoint per batch
            t.progress(min(b0 + BATCH, len(todo)), len(todo), f"exported {min(b0 + BATCH, len(todo))}/{len(todo)}")
        # metadata CSV
        meta = S.meta.loc[frames, ["frame", "sensor_ts", "wall_ts", "wall_time", "t_rel_s", "n_packets", "valid_points"]].copy()
        for k, v in sets.items():
            meta[f"in_{k}"] = meta.frame.isin(v)
        cat = {s["frame"]: s["category"] for s in rep06["representative_frames"]}
        meta["rep_category"] = meta.frame.map(cat).fillna("")
        for fmt in args.formats:
            meta[f"file_{fmt}"] = meta.frame.map(lambda i: man["frames"][str(i)]["files"][fmt])
        meta.to_csv(paths.out_path(META), index=False)
        # verification on a sample
        rng = np.random.default_rng(0)
        sample = sorted(set(rng.choice(frames, min(12, len(frames)), replace=False).tolist()) | {reps[0], win[0]})
        errs = [dict(frame=i, **verify(S, man["frames"][str(i)], calib)) for i in sample]
        ev = pd.DataFrame(errs)
        maxerr = float(ev[[c for c in ["pcd", "ply", "kitti_bin"] if c in ev]].max().max())
        t.check("all selected frames exported", all(str(i) in man["frames"] for i in frames), f"{len(frames)} frames")
        t.check("re-read exports match source (max |dxyz| < 1e-4 m)", maxerr < 1e-4, f"max {maxerr:.2e} m over {len(sample)} frames")
        if "pcd" in ev:
            t.check("PCD intensity preserved and readable by Open3D",
                    bool(ev.pcd_intensity_equal.all()) and
                    all(e["pcd_open3d_npts"] == man["frames"][str(e["frame"])]["n_points"] for e in errs),
                    "intensity arrays equal; Open3D point counts equal")
        if "kitti_bin" in ev:
            t.check("KITTI reflectance in [0,1]", bool(ev.kitti_refl_range_ok.all()), "")
        t.check("30 s window is contiguous", len(win) >= 295 and np.all(np.diff(win) <= 2), f"{len(win)} frames")
        sizes = {fmt: sum(paths.resolve(f"{OUT}/{fmt}").joinpath(f"f{i:04d}.{EXT[fmt]}").stat().st_size
                          for i in frames) / 1e6 for fmt in args.formats}
        # render one re-read PCD
        i0 = next((s["frame"] for s in rep06["representative_frames"] if s["category"] == "multiple_vehicles"), reps[0])
        d = PP.read_pcd(paths.resolve(man["frames"][str(i0)]["files"]["pcd"])) if "pcd" in args.formats else None
        vis = []
        if d is not None:
            P = np.c_[d["x"], d["y"], d["z"]]
            p = paths.out_path(f"outputs/visualizations/05_export_check_pcd_f{i0:04d}.png")
            try:
                viz.render_o3d([viz.make_pcd(P, viz.colormap(np.clip(d["intensity"], 0, 60), 0, 60))], p,
                               front=[-0.8, 0.15, 0.6], lookat=[10, -4, 0], up=[0, 0, 1], zoom=0.25, size=(1200, 800))
                vis.append(str(p.relative_to(paths.PROJECT_ROOT)))
            except Exception as e:
                log.warning("render failed: %s", e)
        write_readme(sets, wstart, wreason, args.formats, sizes, len(frames))
        save_json(dict(sets={k: len(v) for k, v in sets.items()}, unique_frames=len(frames), window_start_t_rel_s=wstart,
                       window_reason=wreason, sizes_mb=sizes, verification=errs, visualisations=vis, checks=t.checks),
                  "outputs/reports/05_generate_frames.json")
        t.stat("exported_frames", len(frames))
        for o in [MAN, META, README, "outputs/reports/05_generate_frames.json"] + vis:
            t.output(o)


def write_readme(sets, wstart, wreason, formats, sizes, n):
    L = ["# Exported point clouds (scripts/05_generate_frames.py)", "",
         "**Coordinate frame: LEVEL frame** (see docs/INTERFACES.md, `data/processed/ground_calibration.json`): "
         "x = horizontal forward, y = left, z = height above the fitted ground plane (m); origin on the ground "
         "directly below the sensor. Sensor-frame points can be recovered with `p_s = R^T (p_level - t)`.", "",
         "| folder | format | per-point content |", "|---|---|---|",
         "| `pcd/` | binary PCD v0.7 | x y z (float32), intensity (uint8, 0-255), t_offset (float32, s since the frame's "
         "sensor_ts; per-point acquisition time = sensor_ts + t_offset), pixel (uint32, row*192+col) |",
         "| `ply/` | binary little-endian PLY | same properties as PCD |",
         "| `kitti_bin/` | KITTI velodyne .bin | float32 x, y, z, reflectance = intensity/255, in the LEVEL frame "
         "(KITTI's own sensor height convention is NOT applied) |", "",
         f"Exported sets ({n} unique frames):",
         f"* `representative`: {len(sets['representative'])} frames chosen in phase 5 "
         "(`outputs/reports/06_representative_frames.md`)",
         f"* `window_30s`: {len(sets['window_30s'])} contiguous frames, t_rel = {wstart:.1f}-{wstart + 30:.1f} s ({wreason})"]
    if "all" in sets:
        L.append(f"* `all`: {len(sets['all'])} usable frames (--all)")
    L += ["", "Sizes: " + ", ".join(f"{k}: {v:.0f} MB" for k, v in sizes.items()), "",
          "`manifest.json`: per-frame files, sensor_ts, wall_ts (UTC epoch), point count, set membership; "
          "`frame_metadata.csv`: one row per exported frame (timestamps, packets, set flags, category, file paths).", "",
          "Full export: `python scripts/05_generate_frames.py --all` (~1.3 MB/frame for the three formats, about 4 GB "
          "for 2999 frames; resumable in batches of 50). Not done by default to avoid multi-GB copies of the frame "
          "store - all pipeline scripts read `data/extracted/frames/` directly via `lidartg.frames.FrameStore`.",
          "`--formats pcd` restricts the formats; `--window-start S` picks another 30 s window."]
    with open(paths.out_path(README), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
