"""Phase 1a: file inspection and packet statistics (streams the pcap once).

Outputs:
  outputs/reports/01_file_inspection.json
  outputs/reports/01_packet_stats.md
  data/extracted/packet_index.npz   (per-MSOP-packet: pcap ts, seq, sensor ts, temp)
  data/extracted/difop.npz          (IMU / time-sync records)
"""
import _bootstrap  # noqa: F401
import collections
import hashlib
import os
import struct

import numpy as np

from lidartg import status, paths, pcap, rse1
from lidartg.common import Timer, load_config, save_json, setup_logging


def sha256(path, chunk=1 << 24):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(chunk):
            h.update(b)
    return h.hexdigest()


def main():
    with status.task(__file__.replace('\\','/').split('/')[-1], phase=1, activity='Streaming pcap scan: file integrity, flows, packet statistics',
                     inputs=['../e1r_20261013_173500.pcap'], outputs=['outputs/reports/01_file_inspection.json', 'outputs/reports/01_packet_stats.md', 'data/extracted/packet_index.npz', 'data/extracted/difop.npz']) as t:
        _main(t)


def _main(t):
    log = setup_logging("01_inspect_data")
    cfg = load_config("sensor_config")
    src = paths.input_pcap(cfg["input_pcap"])
    st = os.stat(src)
    log.info("input: %s (%d bytes)", src, st.st_size)
    fmt = pcap.sniff_format(src)
    log.info("container format by magic bytes: %s", fmt)
    if fmt != "pcap":
        raise SystemExit(f"Run 02_decompress.py first (format={fmt})")

    with Timer(log, "sha256"):
        digest = sha256(src)

    with open(src, "rb") as f:
        gh = pcap.read_global_header(f)

    flows = collections.Counter()
    lens = collections.Counter()
    non_udp = 0
    n = 0
    t0 = t1 = None
    msop_ts, msop_seq, msop_sts, msop_temp, msop_rm = [], [], [], [], []
    hdr_fields = collections.Counter()
    difop = []
    truncated = 0
    with Timer(log, "packet scan"):
        for ts, frame, orig in pcap.iter_records(src):
            n += 1
            t0 = ts if t0 is None else t0
            t1 = ts
            if orig != len(frame):
                truncated += 1
            p = pcap.parse_udp(ts, frame)
            if p is None:
                non_udp += 1
                continue
            flows[(p.src, p.dst, p.sport, p.dport, len(p.payload), p.payload[:4].hex())] += 1
            lens[len(p.payload)] += 1
            if rse1.is_msop(p.payload):
                h = rse1.parse_msop_header(p.payload)
                msop_ts.append(ts)
                msop_seq.append(h.seq)
                msop_sts.append(h.sensor_ts)
                msop_temp.append(h.temperature_c)
                msop_rm.append(h.return_mode)
                hdr_fields[(h.proto, h.return_mode, h.time_mode, h.lidar_type)] += 1
            elif rse1.is_difop(p.payload):
                d = rse1.parse_difop(p.payload)
                difop.append([ts, d["sensor_ts"], d["time_mode"], d["time_sync_status"], *d["acc"], *d["gyro"]])

    msop_ts = np.array(msop_ts)
    msop_seq = np.array(msop_seq, np.int32)
    msop_sts = np.array(msop_sts)
    difop = np.array(difop)
    np.savez(paths.out_path("data/extracted/packet_index.npz"), pcap_ts=msop_ts, seq=msop_seq,
             sensor_ts=msop_sts, temp=np.array(msop_temp, np.int16))
    np.savez(paths.out_path("data/extracted/difop.npz"), rec=difop,
             cols=np.array(["pcap_ts", "sensor_ts", "time_mode", "sync", "ax", "ay", "az", "gx", "gy", "gz"]))

    dt = np.diff(msop_ts)
    sdt = np.diff(msop_sts)
    wraps = np.where(np.diff(msop_seq) < 0)[0]
    seq_jumps = np.diff(msop_seq)
    lost = int(np.sum(np.where(seq_jumps > 1, seq_jumps - 1, 0)))
    frame_starts = msop_sts[wraps + 1]
    acc = difop[:, 4:7]
    gmean = acc.mean(0)

    rep = {
        "file": {
            "path": str(src), "size_bytes": st.st_size, "sha256": digest,
            "container": fmt, "compression": "none (classic libpcap; magic d4c3b2a1)",
            "pcap_version": gh.version, "linktype": gh.linktype, "snaplen": gh.snaplen,
            "timestamp_resolution_s": gh.ts_res, "truncated_records": truncated,
        },
        "capture": {
            "records": n, "start_epoch": t0, "end_epoch": t1, "duration_s": t1 - t0,
            "non_udp_records": non_udp,
            "mean_record_rate_hz": n / (t1 - t0),
        },
        "flows": [
            {"src": k[0], "dst": k[1], "sport": k[2], "dport": k[3], "payload_len": k[4],
             "payload_magic": k[5], "packets": v, "rate_hz": v / (t1 - t0)}
            for k, v in flows.most_common()
        ],
        "payload_lengths": dict(lens),
        "msop": {
            "packets": len(msop_ts),
            "header_variants(proto,return_mode,time_mode,lidar_type)": {str(k): v for k, v in hdr_fields.items()},
            "seq_min": int(msop_seq.min()), "seq_max": int(msop_seq.max()),
            "seq_wraps(frames)": len(wraps),
            "lost_packets_from_seq_gaps": lost,
            "pcap_interarrival_median_s": float(np.median(dt)),
            "pcap_interarrival_p99_s": float(np.percentile(dt, 99)),
            "note_pcap_ts": "pcap timestamps are batched (many packets share a timestamp) -> sensor clock used for intra-frame timing",
            "sensor_clock_start_s": float(msop_sts[0]), "sensor_clock_end_s": float(msop_sts[-1]),
            "sensor_clock_span_s": float(msop_sts[-1] - msop_sts[0]),
            "sensor_pkt_interval_median_us": float(np.median(sdt) * 1e6),
            "frame_period_median_s": float(np.median(np.diff(frame_starts))),
            "frame_period_min_max_s": [float(np.diff(frame_starts).min()), float(np.diff(frame_starts).max())],
            "temperature_c_range": [int(min(msop_temp)), int(max(msop_temp))],
        },
        "difop": {
            "packets": len(difop),
            "rate_hz": len(difop) / (t1 - t0),
            "time_mode_values": np.unique(difop[:, 2]).tolist(),
            "time_sync_status_values": np.unique(difop[:, 3]).tolist(),
            "accel_mean_mps2": gmean, "accel_norm": float(np.linalg.norm(gmean)),
            "accel_std": acc.std(0),
            "gyro_mean": difop[:, 7:10].mean(0), "gyro_std": difop[:, 7:10].std(0),
        },
    }
    save_json(rep, "outputs/reports/01_file_inspection.json")

    md = ["# 01 — File inspection & packet statistics", "",
          f"* File: `{src.name}` — {st.st_size:,} bytes, SHA-256 `{digest}`",
          f"* Container: **{fmt}** (classic libpcap, little-endian, µs timestamps, linktype {gh.linktype} = Ethernet). "
          "Not Zstandard-compressed despite the brief; no decompression needed.",
          f"* Records: {n:,}; duration {t1 - t0:.3f} s; truncated records: {truncated}; non-UDP: {non_udp}",
          "", "| src | dst | sport | dport | payload B | magic | packets | rate Hz |", "|---|---|---:|---:|---:|---|---:|---:|"]
    for fl in rep["flows"]:
        md.append(f"| {fl['src']} | {fl['dst']} | {fl['sport']} | {fl['dport']} | {fl['payload_len']} | "
                  f"`{fl['payload_magic']}` | {fl['packets']:,} | {fl['rate_hz']:.1f} |")
    m = rep["msop"]
    md += ["", "## MSOP (point data)",
           f"* seq range {m['seq_min']}–{m['seq_max']} → 288 packets/frame; {m['seq_wraps(frames)']} frame boundaries",
           f"* packets lost (seq gaps): {m['lost_packets_from_seq_gaps']}",
           f"* header timestamp advances once per group of 8 packets (~2.667 ms; 36 groups per frame), so 7 of 8 "
           f"inter-packet deltas are 0 (median {m['sensor_pkt_interval_median_us']:.1f} us). Per-point time = packet ts + "
           f"block time_offset (us). Frame period {m['frame_period_median_s']:.4f} s (min/max {m['frame_period_min_max_s']}). "
           "[Corrected: an earlier version of this report wrongly said the timestamp was per-frame.]",
           f"* sensor clock: {m['sensor_clock_start_s']:.3f} → {m['sensor_clock_end_s']:.3f} s (not UTC; time since boot ≈ "
           f"{m['sensor_clock_start_s'] / 86400:.1f} days)",
           f"* temperature {m['temperature_c_range']} °C",
           "", "## DIFOP (status / IMU)",
           f"* {rep['difop']['packets']} packets ({rep['difop']['rate_hz']:.1f} Hz); time_sync_status values {rep['difop']['time_sync_status_values']}",
           f"* mean accelerometer {np.round(gmean, 3).tolist()} m/s² (|g| = {np.linalg.norm(gmean):.3f})",
           ]
    p = paths.out_path("outputs/reports/01_packet_stats.md")
    p.write_text("\n".join(md), encoding="utf-8")
    log.info("wrote %s", p)

    t.stat("pcap_packets", n)
    t.stat("pcap_duration_s", round(t1 - t0, 3))
    t.stat("msop_packets", int(len(msop_ts)))
    t.check("no truncated pcap records", truncated == 0, f"{truncated} truncated")
    t.check("all records are UDP", non_udp == 0, f"{non_udp} non-UDP")
    t.check("MSOP packets found", len(msop_ts) > 0, f"{len(msop_ts)} MSOP")
    t.check("10 Hz frame period", abs(rep['msop']['frame_period_median_s'] - 0.1) < 0.005, f"{rep['msop']['frame_period_median_s']:.4f} s")


if __name__ == "__main__":
    main()
