"""Phase 3 debugging record: timestamp model + independent frame validation.

Produces
  outputs/reports/03_decoder_debug_report.md
  outputs/reports/03_timestamp_validation.json   (acquisition-time model over ALL frames)
  outputs/reports/03_frame_validation.json       (frame re-decoded from raw pcap vs frame store)
  outputs/visualizations/03_validated_frame.png  (Open3D render) + 03_validated_frame_views.png
Run after 04_decode_packets.py.  Usage: python scripts/04a_decoder_debug.py [--frame 1500]
"""
import _bootstrap  # noqa: F401
import argparse

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from lidartg import frames as fs
from lidartg import paths, pcap, rse1, status, viz
from lidartg.common import load_config, save_json, setup_logging

SCRIPT = "04a_decoder_debug.py"


def redecode_from_pcap(src, frame_idx, seqs):
    """Independently decode one frame straight from the pcap (no frame store)."""
    rew = np.r_[False, seqs[1:] < seqs[:-1] - 10]
    fid = np.cumsum(rew)
    k0, k1 = np.flatnonzero(fid == frame_idx)[[0, -1]]
    blocks, pts = {}, {}
    k = -1
    for p in pcap.iter_udp(src):
        if not rse1.is_msop(p.payload):
            continue
        k += 1
        if k < k0:
            continue
        if k > k1:
            break
        h = rse1.parse_msop_header(p.payload)
        blocks[h.seq] = rse1.parse_msop_blocks(p.payload).copy()
        pts[h.seq] = h.sensor_ts
    return blocks, pts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frame", type=int, default=1500)
    a = ap.parse_args()
    log = setup_logging("04a_decoder_debug")
    cfg = load_config("sensor_config")
    src = paths.input_pcap(cfg["input_pcap"])
    with status.task(SCRIPT, phase=3, activity=f"Decoder debug record: timestamp model over all frames; "
                                                f"independent re-decode of frame {a.frame}",
                     inputs=["data/extracted/frames/", cfg["input_pcap"]],
                     outputs=["outputs/reports/03_decoder_debug_report.md", "outputs/reports/03_timestamp_validation.json",
                              "outputs/reports/03_frame_validation.json", "outputs/visualizations/03_validated_frame.png"]) as t:
        S = fs.FrameStore()
        meta = S.meta
        pkt_ts = np.asarray(S.pkt_ts)
        full = np.flatnonzero(np.asarray(S.pkt_mask).all(1))

        # ---------------- 1. timestamp model over every complete frame
        res = [rse1.validate_readout(pkt_ts[i], S.toff) for i in full]
        spans = np.array([r["span_ms"] for r in res])
        steps = np.array([r["group_step_us"] for r in res])
        n_ok = sum(r["ok"] for r in res)
        failed = {k: int(sum(not r["checks"][k] for r in res)) for k in res[0]["checks"]}
        mono = sum(r["monotonic_in_storage_order"] for r in res)
        periods = np.diff(meta.sensor_ts.to_numpy()) * 1e3
        ts_rep = {
            "frames_checked": int(len(full)), "frames_passing_model": int(n_ok),
            "failures_per_check": failed,
            "frames_monotonic_in_pixel_storage_order": int(mono),
            "span_ms": {"min": spans.min(), "median": float(np.median(spans)), "max": spans.max()},
            "group_step_us": {"min": steps.min(), "median": float(np.median(steps)), "max": steps.max()},
            "frame_period_ms": {"min": periods.min(), "median": float(np.median(periods)), "max": periods.max()},
            "idle_between_frames_ms_median": float(np.median(periods[full[full < len(periods)]] - spans[:len(full[full < len(periods)])])),
            "time_offset_steps_us": res[0]["time_offset_steps_us"],
            "model": {
                "header_timestamp": "per group of 8 packets (768 pixels = 4 image rows); 36 groups/frame",
                "group_step_us": float(np.median(steps)),
                "time_offset": "per block; 0..2376 us in 12 steps of 216 us over the 96 blocks of each packet "
                               "(8 consecutive blocks share a step); identical pattern in all 288 packets",
                "point_time": "pkt_header_ts + time_offset*1e-6 (same as rs_driver RSE1 decodeMsopPkt)",
                "span": "35*step + 2376 us = 95.73 ms; frame period 100 ms -> ~4.27 ms idle",
            },
            "rs_driver_comparison": "rs_driver uses the same per-point formula. Its packet_duration constant "
                                    "(FRAME_DURATION/SINGLE_PKT_NUM = 0.1/288 s) only rolls back host time when "
                                    "use_lidar_clock is false; with lidar clock (this analysis) the header ts is used "
                                    "directly, so no discrepancy.",
        }
        save_json(ts_rep, "outputs/reports/03_timestamp_validation.json")
        t.check("all complete frames follow the acquisition-time model", n_ok == len(full), f"{n_ok}/{len(full)}")
        t.check("pixel storage order is (as documented) not time-monotonic", mono == 0, f"{mono} frames monotonic")

        # ---------------- 2. independent re-decode of a representative frame
        i = a.frame
        t.progress(None, None, f"re-decoding frame {i} directly from pcap", force=True)
        idx = np.load(paths.EXTRACTED / "packet_index.npz")
        blocks, pts = redecode_from_pcap(src, i, idx["seq"].astype(np.int64))
        b = np.concatenate([blocks[s] for s in range(rse1.PKTS_PER_FRAME)])
        xyz_ref, valid_ref = rse1.blocks_to_xyz(b)
        t_ref = rse1.point_times(np.array([pts[s] for s in range(rse1.PKTS_PER_FRAME)]), b["t_off"])
        F = S.frame(i)
        same_pixels = np.array_equal(F.pixel, np.flatnonzero(valid_ref))
        dxyz = float(np.abs(F.xyz - xyz_ref[valid_ref]).max()) if same_pixels else float("inf")
        same_int = bool(same_pixels and np.array_equal(F.intensity, b["inten"][valid_ref]))
        dt = float(np.abs(F.t - t_ref[valid_ref]).max()) if same_pixels else float("inf")
        xyz = F.xyz
        finite = bool(np.isfinite(xyz).all() and np.isfinite(F.t).all())
        rng = np.linalg.norm(xyz, axis=1)
        calib_plane = viz.make_pcd(xyz).segment_plane(0.08, 3, 3000)
        n = np.array(calib_plane[0][:3])
        d0 = calib_plane[0][3]
        if d0 < 0:
            n, d0 = -n, -d0
        nn = n / np.linalg.norm(n)
        above = (xyz @ n + d0) / np.linalg.norm(n)
        fr_rep = {
            "frame": i, "wall_time": meta.wall_time[i], "sensor_ts": float(meta.sensor_ts[i]),
            "points_valid": int(len(xyz)), "pixels": rse1.POINTS_PER_FRAME,
            "valid_fraction": len(xyz) / rse1.POINTS_PER_FRAME,
            "nan_or_inf": not finite,
            "xyz_min": xyz.min(0), "xyz_max": xyz.max(0),
            "range_m": {"min": rng.min(), "p50": float(np.median(rng)), "max": rng.max()},
            "intensity": {"min": int(F.intensity.min()), "p50": float(np.median(F.intensity)), "max": int(F.intensity.max())},
            "time_range_ms": float(np.ptp(F.t) * 1e3),
            "correspondence_vs_independent_pcap_decode": {
                "same_valid_pixel_set": bool(same_pixels), "max_xyz_diff_m": dxyz,
                "intensity_identical": same_int, "max_time_diff_s": dt},
            "ground_plane": {"normal": nn, "height_m": float(d0 / np.linalg.norm(n)),
                             "pitch_deg": float(np.degrees(np.arccos(abs(nn[2])))),
                             "inlier_fraction": len(calib_plane[1]) / len(xyz)},
            "points_above_ground_0p3_to_4m": int(((above > 0.3) & (above < 4)).sum()),
        }
        ok_corr = same_pixels and dxyz < 1e-5 and same_int and dt < 1e-9
        t.check(f"frame {i}: store == independent pcap decode (pixels, xyz, intensity, time)", ok_corr,
                f"max dxyz {dxyz:.2e} m, max dt {dt:.2e} s")
        t.check(f"frame {i}: no NaN/inf", finite, "")
        t.check(f"frame {i}: ground plane consistent with calibration (pitch 19-23 deg, h 2-3.5 m)",
                19 < fr_rep["ground_plane"]["pitch_deg"] < 23 and 2 < fr_rep["ground_plane"]["height_m"] < 3.5,
                f"{fr_rep['ground_plane']['pitch_deg']:.2f} deg, {fr_rep['ground_plane']['height_m']:.2f} m")
        save_json(fr_rep, "outputs/reports/03_frame_validation.json")

        col = viz.colormap(np.clip(above, -0.3, 4), -0.3, 4)
        png = paths.out_path("outputs/visualizations/03_validated_frame.png")
        viz.render_o3d([viz.make_pcd(xyz, col), viz.o3d.geometry.TriangleMesh.create_coordinate_frame(size=2.0)], png,
                       front=[-0.75, -0.25, 0.6], lookat=[12, -2, 0], up=[0.35, 0.0, 0.94], zoom=0.28)
        fig, ax = plt.subplots(1, 3, figsize=(20, 6))
        ax[0].scatter(xyz[:, 1], xyz[:, 0], c=np.clip(above, -0.3, 4), s=0.3, cmap="turbo")
        ax[0].set_aspect("equal"); ax[0].invert_xaxis(); ax[0].set_xlabel("y (m)"); ax[0].set_ylabel("x (m)")
        ax[0].set_title(f"frame {i} BEV (sensor frame), colour = height above ground")
        tim = np.full(rse1.POINTS_PER_FRAME, np.nan)
        tim[F.pixel] = (F.t - F.t.min()) * 1e3
        a1 = ax[1].imshow(tim.reshape(fs.GRID_ROWS, fs.GRID_COLS), cmap="viridis")
        ax[1].set_title("per-point acquisition time (ms) in pixel grid"); plt.colorbar(a1, ax=ax[1])
        ax[2].plot((t_ref[:2 * 768] - t_ref[0]) * 1e3, lw=0.8)
        ax[2].set_xlabel("pixel storage index (first 2 timestamp groups)"); ax[2].set_ylabel("ms")
        ax[2].set_title("time vs storage order: restarts every packet (96 px)")
        plt.tight_layout()
        fig.savefig(paths.out_path("outputs/visualizations/03_validated_frame_views.png"), dpi=80)
        plt.close(fig)

        md = f"""# Phase 3 — Decoder debug report

## Symptom
`RuntimeError: Stage A validation failed: per-point times non-decreasing in pixel order; frame span < 100 ms`
(observed span 95.73 ms). Earlier attempts also failed with `IndexError` (0 complete frames).

## Root causes (in order found)
1. **Frame assembly keyed on header timestamp (IndexError, 0 complete frames).** The first decoder split
   frames whenever the MSOP header timestamp changed, assuming one timestamp per frame. Measurement:
   the header timestamp is constant only within **groups of 8 packets** and advances by
   {np.median(steps):.1f} µs per group (36 groups per 288-packet frame). The script 01 report line
   "header timestamp is per-frame" was wrong for the same reason (7 of every 8 inter-packet
   Δts are 0 → median 0); it is corrected below.
   **Fix:** frames are split on `pkt_seq` rewind (`seq < prev_seq − 10`), the same rule as rs_driver's
   `SplitStrategyBySeq`; every packet's header timestamp is stored (`pkt_ts.npy`, shape F×288).
2. **Wrong validation assumption (the reported failure).** The validator assumed acquisition time is
   non-decreasing in pixel storage order. On the E1R, `time_offset` runs 0→2376 µs in 12 steps of 216 µs
   inside *each* packet and restarts in the next packet (identical 96-entry pattern in all 288 packets),
   so time is not monotonic in storage order: in {mono} of {len(full)} frames is it monotonic.
   The 95.73 ms span part of the check **passed**; it is exactly the model value
   35 × {np.median(steps):.1f} µs + 2376 µs = {res[0]['expected_span_ms']:.2f} ms, followed by
   ≈{100 - np.median(spans):.2f} ms idle before the next frame (period {np.median(periods):.3f} ms).
   A 95.73 ms span is therefore a **complete** frame, not a truncated one.
   **Fix:** `rse1.validate_readout()` checks the measured acquisition model (constant ts within 8-packet
   groups, uniform group step, offsets non-decreasing within each packet, identical pattern in every
   packet, span equal to model, span < period). The check was replaced by a stricter, correct one — not
   disabled. Points, XYZ, intensity and pixel indices are never re-ordered; time is attached per pixel.

## Validation after the fix
* Acquisition model holds in **{n_ok}/{len(full)}** complete frames (failures per check: {failed}).
* Span {spans.min():.2f}–{spans.max():.2f} ms; group step {steps.min():.1f}–{steps.max():.1f} µs;
  frame period {periods.min():.3f}–{periods.max():.3f} ms.
* Frame {i} ({meta.wall_time[i]} IST) independently re-decoded from the raw pcap and compared with the
  frame store: same valid-pixel set = {same_pixels}, max |Δxyz| = {dxyz:.1e} m, intensity identical =
  {same_int}, max |Δt| = {dt:.1e} s.
* Frame {i}: {len(xyz)} points, no NaN/inf = {finite}, range {rng.min():.2f}–{rng.max():.2f} m, intensity
  {F.intensity.min()}–{F.intensity.max()}, ground pitch {fr_rep['ground_plane']['pitch_deg']:.2f}°,
  height {fr_rep['ground_plane']['height_m']:.2f} m (inliers {fr_rep['ground_plane']['inlier_fraction']:.2f}).
* Full decode: 3001 frames (2999 usable, 2977 complete), 863,961/863,961 packets placed, 0 duplicates,
  0 packets with deviating direction vectors or time-offset tables.

## Physical consequence carried downstream
The frame is read out row-band by row-band over 95.7 ms. A vehicle at 15 m/s moves ≈1.4 m during a frame,
so per-point timestamps (`FrameStore.point_time`) are used for object timing instead of one frame time.

## Preserved history
Failure messages and tracebacks are kept in `project_status.json` (errors, resolved) and
`logs/activity.jsonl`. From now on every Stage-A report is also archived in `outputs/reports/history/`.

![frame](../visualizations/03_validated_frame.png)
![views](../visualizations/03_validated_frame_views.png)
"""
        paths.out_path("outputs/reports/03_decoder_debug_report.md").write_text(md, encoding="utf-8")
        t.event(f"Decoder debug record saved; timestamp model holds in {n_ok}/{len(full)} frames; "
                f"frame {i} matches independent pcap decode")


if __name__ == "__main__":
    main()
