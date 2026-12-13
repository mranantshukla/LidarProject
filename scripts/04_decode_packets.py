"""Phase 3: decode RoboSense E1R MSOP packets into timestamped frames.

Stage A (sample validation, always run first):
    decode the first frames, build one complete point cloud, render it with
    Open3D, and check XYZ / intensity / orientation / distribution / timing.
    If any check fails the script stops (phase FAILED) before full decoding.
Stage B (full decode):
    stream all packets into memory-mapped per-pixel arrays (see lidartg/frames.py),
    verifying on every packet that the per-pixel direction vectors and time
    offsets equal the reference table (fixed flash-LiDAR grid).

Usage:  python scripts/04_decode_packets.py [--sample-only]
"""
import _bootstrap  # noqa: F401
import argparse
import struct

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import open3d as o3d
import pandas as pd

from lidartg import frames as fs
from lidartg import paths, pcap, rse1, status, viz
from lidartg.common import Timer, load_config, save_json, setup_logging

SCRIPT = "04_decode_packets.py"
N_PIX = rse1.POINTS_PER_FRAME
PPF = rse1.PKTS_PER_FRAME
BPP = rse1.BLOCKS_PER_PKT


def iter_msop(src):
    """Yield (pcap_ts, header, blocks) for MSOP packets; DIFOP returned separately."""
    for p in pcap.iter_udp(src):
        if rse1.is_msop(p.payload):
            yield p.ts, p.payload


# ----------------------------------------------------------------- stage A
def stage_a(t, log, src, cfg):
    t.progress(None, None, "Stage A: decoding sample MSOP packets", force=True)
    # Frame split = pkt_seq rewind (rs_driver SplitStrategyBySeq). NOTE: the header
    # timestamp is per 8-packet group (advances every 2.667 ms), NOT per frame.
    frames, cur, cur_ts, cur_wall = [], {}, None, None
    cur_pts = {}
    first_pkt = None
    prev_seq = None
    for wall, pl in iter_msop(src):
        h = rse1.parse_msop_header(pl)
        if first_pkt is None:
            first_pkt = (h, pl[:32].hex())
            t.event(f"Decoded first MSOP packet: seq={h.seq}, sensor_ts={h.sensor_ts:.6f}, "
                    f"return_mode={h.return_mode}, lidar_type={h.lidar_type}, temp={h.temperature_c} C")
        if prev_seq is not None and h.seq < prev_seq - 10:
            frames.append((cur_ts, cur_wall, cur, cur_pts))
            cur, cur_pts = {}, {}
            if len(frames) >= 30:
                break
        prev_seq = h.seq
        if not cur:
            cur_ts, cur_wall = h.sensor_ts, wall
        cur[h.seq] = rse1.parse_msop_blocks(pl).copy()
        cur_pts[h.seq] = h.sensor_ts
    complete = [f for f in frames if len(f[2]) == PPF]
    log.info("sample: %d frames, %d complete", len(frames), len(complete))

    # Reference pixel tables from the first complete frame
    ref_ts, ref_wall, ref, _ = complete[0]
    raw_dirs = np.zeros((N_PIX, 3), np.int16)
    toff = np.zeros(N_PIX, np.uint16)
    for seq, b in ref.items():
        s = slice(seq * BPP, seq * BPP + BPP)
        raw_dirs[s] = np.stack([b["vx"], b["vy"], b["vz"]], -1)
        toff[s] = b["t_off"]
    # Are tables identical in every complete sample frame?
    same_dirs = same_toff = True
    for _, _, fr, _ in complete[1:]:
        for seq, b in fr.items():
            s = slice(seq * BPP, seq * BPP + BPP)
            same_dirs &= bool(np.array_equal(np.stack([b["vx"], b["vy"], b["vz"]], -1), raw_dirs[s]))
            same_toff &= bool(np.array_equal(b["t_off"], toff[s]))

    # Validation frame: a complete frame from the middle of the sample
    vts, vwall, vf, vpts = complete[len(complete) // 2]
    blocks = np.concatenate([vf[s] for s in range(PPF)])
    pkt_ts = np.array([vpts[s] for s in range(PPF)])
    grp = np.unique(pkt_ts)
    grp_dt = np.diff(grp)
    xyz_all, valid = rse1.blocks_to_xyz(blocks)
    xyz = xyz_all[valid]
    inten = blocks["inten"][valid]
    dist = blocks["dist"][valid] * rse1.DIST_RES
    norms = np.linalg.norm(np.stack([blocks["vx"], blocks["vy"], blocks["vz"]], -1) / rse1.VECTOR_BASE, axis=1)
    pt_time = (np.repeat(pkt_ts, BPP) + blocks["t_off"] * 1e-6)[valid]

    # Ground plane (for orientation check only; formal segmentation is phase 7)
    pc = viz.make_pcd(xyz)
    plane, inl = pc.segment_plane(0.08, 3, 3000)
    n = np.array(plane[:3])
    d0 = plane[3]
    if d0 < 0:
        n, d0 = -n, -d0
    tilt = float(np.degrees(np.arccos(abs(n[2]) / np.linalg.norm(n))))
    height = float(d0 / np.linalg.norm(n))
    above = (xyz @ n + d0) / np.linalg.norm(n)     # signed height above ground plane
    dif = np.load(paths.EXTRACTED / "difop.npz")["rec"]
    g = dif[:, 4:7].mean(0)
    imu_tilt = float(np.degrees(np.arctan2(abs(g[2]), abs(g[1]))))

    # Objects above ground: DBSCAN on points 0.3-4 m above ground within 40 m
    obj = (above > 0.3) & (above < 4.0) & (dist < 40)
    labels = np.array(viz.make_pcd(xyz[obj]).cluster_dbscan(0.6, 10))
    n_clusters = int(labels.max() + 1) if labels.size else 0
    sizes = np.bincount(labels[labels >= 0]) if n_clusters else np.array([])

    checks = []

    def chk(name, ok, detail):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        t.check(name, ok, detail)

    chk("direction vectors unit-norm (Q15 interpretation)", np.all(np.abs(norms - 1) < 2e-4),
        f"|v| range {norms.min():.5f}-{norms.max():.5f}")
    chk("ranges within sensor spec 0-200 m", dist.max() <= 200 and dist.min() > 0,
        f"{dist.min():.2f}-{dist.max():.2f} m")
    chk("valid-return fraction plausible (>50%)", valid.mean() > 0.5, f"{valid.mean():.3f}")
    chk("all points in front of sensor (x>0, +-70 deg FOV)", (xyz[:, 0] > 0).mean() > 0.999,
        f"{(xyz[:, 0] > 0).mean():.4f}")
    chk("intensity spans a usable range", inten.max() > 50 and np.unique(inten).size > 30,
        f"min {inten.min()} median {np.median(inten):.0f} max {inten.max()}, {np.unique(inten).size} levels")
    chk("dominant ground plane found (RANSAC)", len(inl) / len(xyz) > 0.3,
        f"{len(inl)}/{len(xyz)} inliers ({len(inl) / len(xyz):.2f})")
    chk("ground below sensor; plausible mount height 1-10 m", 1 < height < 10, f"{height:.2f} m")
    chk("ground-plane pitch agrees with DIFOP IMU (<2 deg)", abs(tilt - imu_tilt) < 2.0,
        f"RANSAC {tilt:.2f} deg vs IMU {imu_tilt:.2f} deg")
    chk("z axis points up (ground normal has +z)", n[2] / np.linalg.norm(n) > 0.8, f"n={np.round(n / np.linalg.norm(n), 3).tolist()}")
    chk("above-ground objects present (DBSCAN clusters)", n_clusters >= 3,
        f"{n_clusters} clusters, largest {int(sizes.max()) if n_clusters else 0} pts")
    chk("header ts advances in uniform groups of 8 packets",
        len(grp) == PPF // 8 and np.allclose(grp_dt, grp_dt.mean(), atol=2e-6),
        f"{len(grp)} groups, step {grp_dt.mean() * 1e6:.1f} us")
    pt_all = np.repeat(pkt_ts, BPP) + blocks["t_off"] * 1e-6
    # Acquisition-time model (see rse1.validate_readout): NOT monotonic in pixel
    # storage order; validated against the measured E1R readout sequence instead.
    ro = rse1.validate_readout(pkt_ts, toff)
    chk("readout timing matches E1R acquisition model (8-pkt ts groups, per-packet offset pattern)",
        ro["ok"], f"span {ro['span_ms']:.2f} ms (model {ro['expected_span_ms']:.2f}), {ro['groups']} groups x "
                  f"{ro['group_step_us']:.1f} us, idle {ro['idle_ms']:.2f} ms; failed: "
                  f"{[k for k, v in ro['checks'].items() if not v]}")
    chk("pixel direction table identical across sample frames", same_dirs, f"{len(complete)} complete frames")
    chk("per-pixel time-offset table identical across sample frames", same_toff, "")

    # ------- outputs: point cloud files + Open3D render + diagnostic figures
    col = viz.colormap(np.clip(above, -0.3, 4), -0.3, 4)
    pcd = viz.make_pcd(xyz, col)
    pcd_path = paths.out_path("data/pointclouds/validation/frame_validation.pcd")
    o3d.io.write_point_cloud(str(pcd_path), pcd)
    o3d.io.write_point_cloud(str(paths.out_path("data/pointclouds/validation/frame_validation.ply")), pcd)
    # cloud with intensity in PCD (as grey) for external viewers
    gray = np.repeat((inten / 255.0)[:, None], 3, 1)
    o3d.io.write_point_cloud(str(paths.out_path("data/pointclouds/validation/frame_validation_intensity.pcd")),
                             viz.make_pcd(xyz, gray))
    axes = o3d.geometry.TriangleMesh.create_coordinate_frame(size=2.0)
    o3d_png = paths.out_path("outputs/visualizations/04_validation_frame_open3d.png")
    viz.render_o3d([pcd, axes], o3d_png, front=[-0.75, -0.25, 0.6], lookat=[12, -2, 0], up=[0.35, 0.0, 0.94], zoom=0.28)
    o3d_png2 = paths.out_path("outputs/visualizations/04_validation_frame_open3d_bev.png")
    viz.render_o3d([pcd, axes], o3d_png2, front=n / np.linalg.norm(n), lookat=[14, -4, 0], up=[1, 0, 0.35], zoom=0.30)

    # range / intensity images in sensor pixel grid
    rimg = np.zeros(N_PIX, np.float32)
    iimg = np.zeros(N_PIX, np.float32)
    rimg[:] = blocks["dist"] * rse1.DIST_RES
    iimg[:] = blocks["inten"]
    fig, ax = plt.subplots(2, 3, figsize=(20, 11))
    a = ax[0, 0].imshow(rimg.reshape(fs.GRID_ROWS, fs.GRID_COLS), cmap="turbo", vmax=60)
    ax[0, 0].set_title("range image (m), pixel = seq*96+block, 144x192"); plt.colorbar(a, ax=ax[0, 0])
    a = ax[0, 1].imshow(iimg.reshape(fs.GRID_ROWS, fs.GRID_COLS), cmap="gray")
    ax[0, 1].set_title("intensity image"); plt.colorbar(a, ax=ax[0, 1])
    ax[0, 2].hist(dist, 200); ax[0, 2].set_title("range distribution (m)"); ax[0, 2].set_yscale("log")
    s = ax[1, 0].scatter(xyz[:, 1], xyz[:, 0], c=np.clip(above, -0.3, 4), s=0.3, cmap="turbo")
    ax[1, 0].set_aspect("equal"); ax[1, 0].set_xlabel("y (m)"); ax[1, 0].set_ylabel("x (m)")
    ax[1, 0].set_title("BEV (sensor frame), colour = height above RANSAC ground"); plt.colorbar(s, ax=ax[1, 0])
    ax[1, 0].invert_xaxis()
    ax[1, 1].scatter(xyz[:, 0], xyz[:, 2], c=np.clip(above, -0.3, 4), s=0.3, cmap="turbo")
    ax[1, 1].set_xlabel("x (m)"); ax[1, 1].set_ylabel("z (m)"); ax[1, 1].set_title("side view x-z (sensor frame; pitched ~21 deg)")
    ax[1, 2].hist(inten, 256); ax[1, 2].set_title("intensity distribution"); ax[1, 2].set_yscale("log")
    plt.tight_layout()
    diag_png = paths.out_path("outputs/visualizations/04_validation_frame_diagnostics.png")
    fig.savefig(diag_png, dpi=80)
    plt.close(fig)

    h0 = first_pkt[0]
    rep = {
        "validation_frame": {"sensor_ts": vts, "wall_ts": vwall, "points_total": int(valid.size),
                             "points_valid": int(valid.sum())},
        "first_packet": {"seq": h0.seq, "proto": h0.proto, "return_mode": h0.return_mode, "time_mode": h0.time_mode,
                         "sensor_ts": h0.sensor_ts, "lidar_type": h0.lidar_type, "temperature_c": h0.temperature_c,
                         "header_hex": first_pkt[1]},
        "coordinate_convention": {
            "x": "forward (optical axis direction projected; all points have x>0)",
            "y": "lateral (left positive; azimuth = atan2(y,x) spans -70..+71 deg)",
            "z": "up in sensor frame; sensor is pitched down so the ground rises with x in sensor coordinates",
            "units": "metres (distance LSB 0.005 m; direction vectors Q15)",
        },
        "ground_plane_sensor_frame": {"normal": (n / np.linalg.norm(n)).tolist(), "height_m": height,
                                      "pitch_deg": tilt, "inlier_fraction": len(inl) / len(xyz)},
        "imu_pitch_deg": imu_tilt,
        "xyz_ranges_m": {"x": [float(xyz[:, 0].min()), float(xyz[:, 0].max())],
                         "y": [float(xyz[:, 1].min()), float(xyz[:, 1].max())],
                         "z": [float(xyz[:, 2].min()), float(xyz[:, 2].max())]},
        "range_percentiles_m": dict(zip(["p1", "p50", "p95", "p99", "max"],
                                        np.percentile(dist, [1, 50, 95, 99, 100]).round(2).tolist())),
        "intensity_percentiles": dict(zip(["p1", "p50", "p99"], np.percentile(inten, [1, 50, 99]).tolist())),
        "above_ground_clusters": n_clusters,
        "timing": {"frame_acquisition_span_ms": float(np.ptp(pt_all) * 1e3),
                   "header_ts_groups_per_frame": int(len(grp)), "group_step_us": float(grp_dt.mean() * 1e6),
                   "note": "header timestamp is per group of 8 packets (768 pixels = 4 image rows); per-point "
                           "time = packet header ts + block time_offset. Rows are read out sequentially over "
                           "~96 ms, so a vehicle at 15 m/s moves ~1.4 m during one frame: per-point times are "
                           "kept and used downstream (motion distortion is NOT negligible across the frame, "
                           "but small within one vehicle's few rows)."},
        "calibration": "E1R transmits a unit direction vector per point; rs_driver applies no further "
                       "intrinsic correction and no extrinsic transform by default. Extrinsic (ground) "
                       "levelling is derived from data in phase 7.",
        "checks": checks,
        "outputs": [str(pcd_path), str(o3d_png), str(o3d_png2), str(diag_png)],
    }
    save_json(rep, "outputs/reports/04_decode_validation.json")
    stamp = status.now_iso().replace(":", "").replace("+", "_")[:15]
    save_json(rep, f"outputs/reports/history/04_decode_validation_{stamp}.json")
    md = ["# Phase 3 — Stage A decode validation", "",
          f"Validation frame sensor_ts {vts:.6f} ({int(valid.sum())} valid of {valid.size} pixels).", "",
          "| check | result | detail |", "|---|---|---|"]
    md += [f"| {c['name']} | {'PASS' if c['ok'] else 'FAIL'} | {c['detail']} |" for c in checks]
    md += ["", f"Ground plane (sensor frame): pitch {tilt:.2f}°, height {height:.2f} m; IMU pitch {imu_tilt:.2f}°.",
           f"Above-ground clusters (0.3–4 m, <40 m): {n_clusters}.", "",
           "![open3d](../visualizations/04_validation_frame_open3d.png)",
           "![bev](../visualizations/04_validation_frame_open3d_bev.png)",
           "![diag](../visualizations/04_validation_frame_diagnostics.png)"]
    paths.out_path("outputs/reports/04_decode_validation.md").write_text("\n".join(md), encoding="utf-8")
    t.event(f"Generated first validated point-cloud frame ({int(valid.sum())} pts) and Open3D render")
    for o in rep["outputs"]:
        t.output(o)
    if not all(c["ok"] for c in checks):
        raise RuntimeError("Stage A validation failed: " + "; ".join(c["name"] for c in checks if not c["ok"]))
    return raw_dirs, toff


# ----------------------------------------------------------------- stage B
def stage_b(t, log, src, cfg, raw_dirs, toff):
    out = fs.FRAMES_DIR
    idx = np.load(paths.EXTRACTED / "packet_index.npz")
    seqs = idx["seq"].astype(np.int64)
    sts = idx["sensor_ts"]
    # frame index per packet from pkt_seq rewinds (rs_driver rule: seq < prev - 10)
    rew = np.r_[False, seqs[1:] < seqs[:-1] - 10]
    fid = np.cumsum(rew)
    F = int(fid[-1]) + 1
    total = len(seqs)
    # header-ts group step (8 packets / group)
    d = np.diff(sts)
    grp_dt = float(np.median(d[(d > 0) & (d < 0.01)]))
    # frame start time: each packet implies start = ts - (seq // 8) * grp_dt
    start_est = sts - (seqs // 8) * grp_dt
    frame_start = np.array([np.median(x) for x in np.split(start_est, np.flatnonzero(rew))])
    resid = start_est - frame_start[fid]
    log.info("frames by seq rewind: %d; group step %.1f us; start-time residual max %.1f us",
             F, grp_dt * 1e6, np.abs(resid).max() * 1e6)
    rng = np.lib.format.open_memmap(paths.out_path(out / "range_u16.npy"), "w+", np.uint16, (F, N_PIX))
    inten = np.lib.format.open_memmap(paths.out_path(out / "intensity_u8.npy"), "w+", np.uint8, (F, N_PIX))
    pkt_ts = np.full((F, PPF), np.nan)
    pmask = np.zeros((F, PPF), bool)
    np.save(paths.out_path(out / "pixel_dirs_raw.npy"), raw_dirs)
    np.save(paths.out_path(out / "pixel_toff_us.npy"), toff)
    wall = np.full(F, np.nan)
    temp = np.zeros(F, np.int16)
    dup = dir_mismatch = toff_mismatch = order_mismatch = 0
    raw_flat = raw_dirs.reshape(PPF, BPP, 3)
    toff_flat = toff.reshape(PPF, BPP)
    t.event(f"Full decode started: {total:,} MSOP packets -> {F} frames")
    for k, (w, pl) in enumerate(iter_msop(src)):
        h = rse1.parse_msop_header(pl)
        fi = fid[k]
        if h.seq != seqs[k]:
            order_mismatch += 1
        if np.isnan(wall[fi]):
            wall[fi] = w - (h.sensor_ts - frame_start[fi])   # pcap time of frame start
            temp[fi] = h.temperature_c
        b = rse1.parse_msop_blocks(pl)
        if pmask[fi, h.seq]:
            dup += 1
        pmask[fi, h.seq] = True
        pkt_ts[fi, h.seq] = h.sensor_ts
        s = slice(h.seq * BPP, h.seq * BPP + BPP)
        rng[fi, s] = b["dist"]
        inten[fi, s] = b["inten"]
        if not (np.array_equal(b["vx"], raw_flat[h.seq, :, 0]) and np.array_equal(b["vy"], raw_flat[h.seq, :, 1])
                and np.array_equal(b["vz"], raw_flat[h.seq, :, 2])):
            dir_mismatch += 1
        if not np.array_equal(b["t_off"], toff_flat[h.seq]):
            toff_mismatch += 1
        if k % 20000 == 0:
            t.progress(k, total, f"Stage B: packet {k:,}/{total:,} (frame {fi + 1}/{F})")
            if k == 20000:
                t.event("Full decode: first 20,000 packets written to frame store")
    rng.flush()
    inten.flush()
    np.save(paths.out_path(out / "pkt_mask.npy"), pmask)
    np.save(paths.out_path(out / "pkt_ts.npy"), pkt_ts)
    npk = pmask.sum(1)
    min_pk = cfg["min_packets_per_frame"]
    valid_pts = np.count_nonzero(np.asarray(rng), axis=1)
    meta = pd.DataFrame({
        "frame": np.arange(F), "sensor_ts": frame_start, "wall_ts": wall,
        # pcap start 1791893100 s = 2026-10-13 12:05:00 UTC = 17:35:00 IST, matching the
        # filename e1r_20261013_173500 -> capture clock is UTC epoch; shown in IST.
        "wall_time": pd.to_datetime(wall, unit="s", utc=True).tz_convert("Asia/Kolkata").strftime("%Y-%m-%d %H:%M:%S.%f"),
        "t_rel_s": frame_start - frame_start[0], "n_packets": npk, "valid_points": valid_pts,
        "temperature_c": temp, "usable": npk >= min_pk,
    })
    meta.to_csv(paths.out_path(out / "frame_meta.csv"), index=False)
    return dict(F=F, npk=npk, dup=dup, dir_mismatch=dir_mismatch, toff_mismatch=toff_mismatch,
                order_mismatch=order_mismatch, valid_pts=valid_pts, meta=meta, total=total,
                grp_dt=grp_dt, resid_max_us=float(np.abs(resid).max() * 1e6))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample-only", action="store_true")
    a = ap.parse_args()
    log = setup_logging("04_decode_packets")
    cfg = load_config("sensor_config")
    src = paths.input_pcap(cfg["input_pcap"])
    with status.task(SCRIPT, phase=3,
                     activity="Decoding RoboSense E1R MSOP packets into timestamped frames"
                              + (" (sample validation only)" if a.sample_only else ""),
                     inputs=[cfg["input_pcap"]],
                     outputs=["data/extracted/frames/", "outputs/reports/04_decode_validation.json"]) as t:
        with Timer(log, "stage A"):
            raw_dirs, toff = stage_a(t, log, src, cfg)
        if a.sample_only:
            t.incomplete("Stage A sample validation passed; full decode (stage B) not yet run")
            return
        with Timer(log, "stage B"):
            r = stage_b(t, log, src, cfg, raw_dirs, toff)
        F, npk = r["F"], r["npk"]
        usable = int((npk >= cfg["min_packets_per_frame"]).sum())
        full = int((npk == PPF).sum())
        lost = int(PPF * F - npk.sum())
        t.check("every MSOP packet decoded", int(npk.sum()) + r["dup"] == r["total"], f"{int(npk.sum())} placed / {r['total']}")
        t.check("no duplicate packets", r["dup"] == 0, str(r["dup"]))
        t.check("pixel directions fixed in all packets", r["dir_mismatch"] == 0, f"{r['dir_mismatch']} mismatching packets")
        t.check("time-offset table fixed in all packets", r["toff_mismatch"] == 0, f"{r['toff_mismatch']} mismatching packets")
        t.check("packet order identical to packet index (scan 01)", r["order_mismatch"] == 0, str(r["order_mismatch"]))
        t.check("frame start times consistent across packets (<50 us)", r["resid_max_us"] < 50,
                f"max residual {r['resid_max_us']:.1f} us; group step {r['grp_dt'] * 1e6:.1f} us")
        fp = np.diff(r["meta"].sensor_ts)
        t.check("frame period 100 ms +- 0.1 ms", np.all(np.abs(fp - 0.1) < 1e-4), f"{fp.min() * 1e3:.3f}-{fp.max() * 1e3:.3f} ms")
        inner = npk[1:-1]
        n_inner_missing = int((inner < PPF).sum())
        t.check("packet loss limited (<1% of interior frames affected)", n_inner_missing <= 0.01 * len(inner),
                f"{lost} packets missing in total; first frame {int(npk[0])}/288, last {int(npk[-1])}/288, "
                f"{n_inner_missing} interior frames with gaps")
        t.check(">= 99% of frames usable", usable / F >= 0.99, f"{usable}/{F} usable, {full} complete")
        meta = r["meta"]
        rep = {"frames": F, "complete_frames": full, "usable_frames": usable,
               "packets_missing": lost, "duplicates": r["dup"],
               "direction_mismatch_packets": r["dir_mismatch"], "toff_mismatch_packets": r["toff_mismatch"],
               "incomplete_frames": meta.loc[~meta.usable, ["frame", "n_packets"]].to_dict("records"),
               "frames_with_missing_packets": meta.loc[(meta.n_packets < PPF) & meta.usable, ["frame", "n_packets"]].to_dict("records"),
               "valid_points_per_frame": {"min": int(r["valid_pts"][meta.usable].min()),
                                          "mean": float(r["valid_pts"][meta.usable].mean()),
                                          "max": int(r["valid_pts"].max())},
               "total_valid_points": int(r["valid_pts"].sum()),
               "frame_rate_hz": float(1 / np.median(np.diff(meta.sensor_ts))),
               "storage": {p.name: p.stat().st_size for p in fs.FRAMES_DIR.iterdir()}}
        save_json(rep, "outputs/reports/04_decode_summary.json")
        t.stat("frames_decoded", F)
        t.stat("frames_usable", usable)
        t.stat("points_total", int(r["valid_pts"].sum()))
        t.stat("points_per_frame_avg", round(float(r["valid_pts"][meta.usable].mean()), 1))
        t.event(f"Decoded {F} frames ({usable} usable, {full} complete); {int(r['valid_pts'].sum()):,} valid points")
        log.info("%s", {k: v for k, v in rep.items() if k not in ("frames_with_missing_packets",)})


if __name__ == "__main__":
    main()
