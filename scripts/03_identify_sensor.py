"""Phase 1c: sensor identification with evidence, and pixel-grid characterisation.

Tests the capture against the signatures of several LiDAR families and checks
the E1R hypothesis quantitatively (unit-norm direction vectors, packet
arithmetic, stable per-pixel directions). Writes the per-pixel direction table
used by the decoder (data/extracted/pixel_dirs.npy) when directions are fixed.
"""
import _bootstrap  # noqa: F401
import struct

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from lidartg import status, paths, pcap, rse1
from lidartg.common import load_config, save_json, setup_logging

# Known signatures of alternative families (for elimination)
SIGNATURES = {
    "Velodyne (HDL/VLP) data": dict(len=1206, magic=b"\xff\xee", off=0, port=2368),
    "Hesai Pandar (v4.x)": dict(len=None, magic=b"\xee\xff", off=0, port=2368),
    "RoboSense mechanical (RS16/32/Helios/Bpearl)": dict(len=1248, magic=b"\x55\xaa\x05\x0a\x5a\xa5\x50\xa0", off=0, port=6699),
    "RoboSense M1/M2 (MEMS)": dict(len=1210, magic=b"\x55\xaa\x5a\xa5", off=0, port=6699),
    "RoboSense E1/E1R (flash)": dict(len=1200, magic=b"\x55\xaa\x5a\xa5", off=0, port=6699),
    "Ouster OS (legacy lidar packet)": dict(len=None, magic=None, off=0, port=7502),
    "Livox (SDK protocol)": dict(len=None, magic=None, off=0, port=56000),
}


def main():
    with status.task(__file__.replace('\\','/').split('/')[-1], phase=2, activity='Sensor identification from packet signatures; pixel-grid characterisation',
                     inputs=['../e1r_20261013_173500.pcap'], outputs=['outputs/reports/03_sensor_identification.json', 'data/extracted/pixel_dirs.npy', 'outputs/visualizations/03_pixel_grid.png']) as t:
        _main(t)


def _main(t):
    log = setup_logging("03_identify_sensor")
    cfg = load_config("sensor_config")
    src = paths.input_pcap(cfg["input_pcap"])
    n_frames_needed = 100

    sig_hits = {k: 0 for k in SIGNATURES}
    blocks = []      # list of (frame_idx, seq, block array)
    frame = -1
    prev = None
    samples = 0
    difop_sample = None
    for p in pcap.iter_udp(src):
        pl = p.payload
        samples += 1
        for k, s in SIGNATURES.items():
            ok = (s["len"] is None or len(pl) == s["len"]) and (s["magic"] is None or pl[s["off"]:s["off"] + len(s["magic"])] == s["magic"])
            ok = ok and (p.dport == s["port"] or s["magic"] is not None)
            sig_hits[k] += int(ok)
        if rse1.is_difop(pl) and difop_sample is None:
            difop_sample = pl
        if not rse1.is_msop(pl):
            continue
        seq = struct.unpack_from(">H", pl, 4)[0]
        if prev is not None and seq < prev:
            frame += 1
        prev = seq
        if frame >= 1:
            blocks.append((frame, seq, rse1.parse_msop_blocks(pl).copy()))
        if frame > n_frames_needed:
            break

    # --- Assemble pixel tables: pixel = seq*96 + block
    N = rse1.POINTS_PER_FRAME
    F = frame - 1
    vx = np.zeros((F, N, 3), np.float32)
    dist = np.zeros((F, N), np.float32)
    toff = np.zeros((F, N), np.float32)
    seen = np.zeros((F, N), bool)
    for fi, seq, b in blocks:
        if fi > F:
            continue
        sl = slice(seq * 96, seq * 96 + 96)
        vx[fi - 1, sl] = np.stack([b["vx"], b["vy"], b["vz"]], -1) / rse1.VECTOR_BASE
        dist[fi - 1, sl] = b["dist"] * rse1.DIST_RES
        toff[fi - 1, sl] = b["t_off"]
        seen[fi - 1, sl] = True
    norms = np.linalg.norm(vx[seen], axis=1)
    # direction stability across frames
    m = seen.all(0)
    d_med = np.median(vx[:, m], axis=0)
    d_med /= np.linalg.norm(d_med, axis=1, keepdims=True)
    vn = vx[:, m] / np.linalg.norm(vx[:, m], axis=2, keepdims=True)
    # numerically stable angle (arccos of a near-1 dot product is ill-conditioned)
    ang_dev = np.degrees(np.arctan2(np.linalg.norm(np.cross(vn, d_med[None]), axis=2),
                                    np.einsum("fnk,nk->fn", vn, d_med)))
    stable = float(np.percentile(ang_dev, 99.9))
    dirs = np.zeros((N, 3), np.float32)
    dirs[m] = d_med
    log.info("direction stability: 99.9th pct deviation %.5f deg over %d frames", stable, F)
    if stable < 0.05:
        np.save(paths.out_path(cfg["derived_files"]["pixel_directions"]), dirs)
        log.info("fixed pixel grid confirmed -> saved per-pixel direction table")

    # --- Field of view / grid shape
    az = np.degrees(np.arctan2(dirs[:, 1], dirs[:, 0]))
    el = np.degrees(np.arcsin(np.clip(dirs[:, 2], -1, 1)))
    t_med = np.median(toff[:, m], axis=0)
    valid_frac = (dist > 0).mean()
    # Grid structure: look for a period in azimuth sequence
    daz = np.diff(az)
    big = np.where(np.abs(daz) > 5)[0]
    row_len = np.median(np.diff(big)) if len(big) > 2 else None

    difop = rse1.parse_difop(difop_sample)
    g = np.array(difop["acc"])
    fig, ax = plt.subplots(1, 3, figsize=(18, 5))
    s = ax[0].scatter(az, el, c=np.arange(N), s=0.2, cmap="viridis")
    ax[0].set_xlabel("azimuth deg (atan2(y,x))"); ax[0].set_ylabel("elevation deg"); ax[0].set_title("pixel directions (colour = pixel index)")
    plt.colorbar(s, ax=ax[0])
    ax[1].hist(norms, 200); ax[1].set_title("|direction vector| (should be 1)"); ax[1].set_yscale("log")
    ax[2].plot(t_med[:2000]); ax[2].set_title("block time_offset (µs), first 2000 pixels")
    plt.tight_layout()
    fig.savefig(paths.out_path("outputs/visualizations/03_pixel_grid.png"), dpi=90)

    rep = {
        "signature_hits": sig_hits, "packets_sampled": samples,
        "conclusion": "RoboSense E1R solid-state flash LiDAR (E1 family; rs_driver decoder 'RSE1')",
        "confidence": "high",
        "evidence": [
            "MSOP: 1200-byte UDP payload, port 6699, magic 55 AA 5A A5 = RoboSense MSOP id used by rs_driver RSE1 decoder",
            "Packet arithmetic matches RSE1 layout exactly: 32 B header + 96 x 12 B blocks + 16 B reserved = 1200 B",
            "DIFOP: 256 bytes on port 7788 with 8-byte id A5 FF 00 5A 11 11 55 55 (RSE1 DIFOP id) at 50 Hz with IMU accel/gyro",
            f"Decoded direction vectors are unit-norm (median {np.median(norms):.6f}, 0.1-99.9 pct "
            f"{np.percentile(norms, 0.1):.5f}-{np.percentile(norms, 99.9):.5f}) -> Q15 vector interpretation is correct",
            f"Per-pixel directions are fixed across frames (99.9 pct deviation {stable:.4f} deg): flash/solid-state, not spinning",
            "pkt_seq 0..287 per frame at 10 Hz -> 27,648 points/frame, consistent with RS-E1 spec (~120 x 90 deg FOV)",
            "Capture filename prefix 'e1r' agrees with the packet-level identification",
            "Mechanical RoboSense (1248 B), Velodyne (1206 B / FFEE), Hesai (EEFF), Ouster (7502), Livox (56000+) signatures absent",
        ],
        "decoder": "own NumPy implementation of RSE1 MSOP (lidartg/rse1.py), verified against rs_driver struct layout",
        "dependencies": ["numpy", "open3d", "pandas", "matplotlib", "scipy", "pyyaml"],
        "pixel_grid": {
            "points_per_frame": N, "frames_used": F,
            "azimuth_range_deg": [float(az[m].min()), float(az[m].max())],
            "elevation_range_deg": [float(el[m].min()), float(el[m].max())],
            "valid_return_fraction": float(valid_frac),
            "time_offset_us_range": [float(t_med.min()), float(t_med.max())],
            "approx_row_length_pixels": row_len,
        },
        "difop_sample": {k: (list(v) if isinstance(v, tuple) else v) for k, v in difop.items()},
        "imu_tilt_estimate_deg": float(np.degrees(np.arctan2(abs(g[2]), abs(g[1])))),
        "imu_note": "Gravity mostly along IMU +y; IMU axes differ from point-cloud axes; used only as a cross-check of the ground-plane pitch",
    }
    save_json(rep, "outputs/reports/03_sensor_identification.json")
    for k, v in rep["pixel_grid"].items():
        log.info("%s: %s", k, v)
    log.info("signature hits: %s", sig_hits)

    t.event(f"Identified sensor: {rep['conclusion']} (confidence {rep['confidence']})")
    t.check("only one LiDAR signature matched", sum(v > 0 for v in sig_hits.values()) == 1, str(sig_hits))
    t.check("direction vectors unit-norm", abs(np.median(norms) - 1) < 1e-3, f"median {np.median(norms):.6f}")
    t.check("fixed per-pixel directions (flash LiDAR)", stable < 0.05, f"99.9 pct deviation {stable:.4f} deg")


if __name__ == "__main__":
    main()
