"""RoboSense E1/E1R (solid-state flash LiDAR) MSOP / DIFOP decoding.

Packet layout follows RoboSense's open-source rs_driver (decoder_RSE1.hpp,
BSD-3): all multi-byte fields are big-endian.

MSOP (UDP 6699, 1200 bytes):
    header (32 B): id[4]=55 AA 5A A5, pkt_seq u16, protocol_version u16,
                   return_mode u8, time_mode u8, timestamp {sec u48, usec u32},
                   reserved[10], lidar_type u8, temperature u8 (deg C + 80)
    96 x block (12 B): time_offset u16 (us), distance u16 (x 0.005 m),
                   x,y,z int16 (unit direction vector, Q15: /32768),
                   intensity u8, point_attribute u8
    reserved[16]
DIFOP (UDP 7788, 256 bytes): id[8]=A5 FF 00 5A 11 11 55 55, ...,
    timeMode u8 @101, timeSyncStatus u8 @102, timestamp @103,
    accel x/y/z, gyro x/y/z as big-endian float32 @208.

Point (m) = distance * dir / 32768.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass

import numpy as np

MSOP_ID = b"\x55\xaa\x5a\xa5"
DIFOP_ID = b"\xa5\xff\x00\x5a\x11\x11\x55\x55"
MSOP_LEN = 1200
DIFOP_LEN = 256
HEADER_LEN = 32
BLOCKS_PER_PKT = 96
PKTS_PER_FRAME = 288            # pkt_seq runs 0..287 (verified in capture)
POINTS_PER_FRAME = BLOCKS_PER_PKT * PKTS_PER_FRAME  # 27648
DIST_RES = 0.005
VECTOR_BASE = 32768.0
TEMP_OFFSET = 80

BLOCK_DTYPE = np.dtype([
    ("t_off", ">u2"), ("dist", ">u2"),
    ("vx", ">i2"), ("vy", ">i2"), ("vz", ">i2"),
    ("inten", "u1"), ("attr", "u1"),
])
assert BLOCK_DTYPE.itemsize == 12


@dataclass
class MsopHeader:
    seq: int
    proto: int
    return_mode: int
    time_mode: int
    sensor_ts: float     # sensor clock, seconds
    lidar_type: int
    temperature_c: int


def is_msop(pl: bytes) -> bool:
    return len(pl) == MSOP_LEN and pl[:4] == MSOP_ID


def is_difop(pl: bytes) -> bool:
    return len(pl) == DIFOP_LEN and pl[:8] == DIFOP_ID


def parse_ts(b: bytes) -> float:
    sec = int.from_bytes(b[0:6], "big")
    usec = int.from_bytes(b[6:10], "big")
    return sec + usec * 1e-6


def parse_msop_header(pl: bytes) -> MsopHeader:
    seq, proto = struct.unpack_from(">HH", pl, 4)
    return MsopHeader(
        seq=seq, proto=proto, return_mode=pl[8], time_mode=pl[9],
        sensor_ts=parse_ts(pl[10:20]), lidar_type=pl[30],
        temperature_c=pl[31] - TEMP_OFFSET,
    )


def parse_msop_blocks(pl: bytes) -> np.ndarray:
    return np.frombuffer(pl, BLOCK_DTYPE, BLOCKS_PER_PKT, HEADER_LEN)


def parse_difop(pl: bytes) -> dict:
    acc_gyro = struct.unpack_from(">6f", pl, 208)
    ip = lambda o: ".".join(map(str, pl[o:o + 4]))  # noqa: E731
    return {
        "time_mode": pl[101],
        "time_sync_status": pl[102],
        "sensor_ts": parse_ts(pl[103:113]),
        "acc": acc_gyro[0:3],
        "gyro": acc_gyro[3:6],
        # Network block: offsets inferred by matching the bytes against the
        # observed UDP/IP headers (not documented in rs_driver).
        "sensor_ip": ip(44),
        "netmask": ip(48),
        "mac": pl[52:58].hex(":"),
        "dest_ip": ip(58),
        "msop_ports": struct.unpack_from(">HH", pl, 62),
        "difop_ports": struct.unpack_from(">HH", pl, 70),
    }


def blocks_to_xyz(blk: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return (xyz float32 [N,3] in metres, valid mask) for an array of blocks."""
    d = blk["dist"].astype(np.float32) * DIST_RES
    v = np.stack([blk["vx"], blk["vy"], blk["vz"]], -1).astype(np.float32) / VECTOR_BASE
    return v * d[:, None], d > 0


PKTS_PER_TS_GROUP = 8     # header timestamp advances once per 8 packets (measured)


def point_times(pkt_ts: np.ndarray, toff_us: np.ndarray) -> np.ndarray:
    """Per-pixel acquisition time in storage (pixel) order.

    pkt_ts: (288,) header timestamp of each packet; toff_us: (27648,) block
    time_offset. Same formula as rs_driver: point_time = pkt_ts + time_offset*1e-6.
    """
    return np.repeat(np.asarray(pkt_ts, np.float64), BLOCKS_PER_PKT) + np.asarray(toff_us, np.float64) * 1e-6


def validate_readout(pkt_ts: np.ndarray, toff_us: np.ndarray, frame_period_s: float = 0.1) -> dict:
    """Validate the E1R acquisition-time model of one complete frame.

    Measured readout model (scripts/04, outputs/reports/03_timestamp_validation.json):
      * header ts constant within each group of 8 packets, advancing by a constant
        step (~2.667 ms) from group to group -> 36 groups per frame;
      * inside every packet, time_offset is non-decreasing over the 96 blocks and
        the 96-entry pattern is identical in all 288 packets.
    Consequently time is NOT monotonic in pixel storage order (it restarts at each
    packet). Expected span = (groups-1)*step + max(time_offset) < frame period.
    """
    pkt_ts = np.asarray(pkt_ts, np.float64)
    tp = np.asarray(toff_us).reshape(PKTS_PER_FRAME, BLOCKS_PER_PKT).astype(np.int64)
    grp = pkt_ts.reshape(-1, PKTS_PER_TS_GROUP)
    const_in_group = bool(np.all(grp == grp[:, :1]))
    steps = np.diff(grp[:, 0])
    step = float(np.mean(steps)) if steps.size else float("nan")
    uniform_steps = bool(steps.size and np.all(np.abs(steps - step) < 2e-6))
    nondecr_in_pkt = bool(np.all(np.diff(tp, axis=1) >= 0))
    same_pattern = bool(np.all(tp == tp[0]))
    t = point_times(pkt_ts, toff_us)
    span = float(t.max() - t.min())
    expected = (grp.shape[0] - 1) * step + tp.max() * 1e-6
    naive_monotonic = bool(np.all(np.diff(t) >= 0))   # documented to be False on E1R
    checks = {
        "header_ts_constant_within_8_packet_groups": const_in_group,
        "header_ts_uniform_group_step": uniform_steps,
        "time_offset_non_decreasing_within_packet": nondecr_in_pkt,
        "time_offset_pattern_identical_in_all_packets": same_pattern,
        "span_matches_model_within_10us": bool(abs(span - expected) < 1e-5),
        "span_less_than_frame_period": bool(span < frame_period_s),
    }
    return {"ok": all(checks.values()), "checks": checks, "groups": int(grp.shape[0]),
            "group_step_us": step * 1e6, "span_ms": span * 1e3, "expected_span_ms": expected * 1e3,
            "idle_ms": (frame_period_s - span) * 1e3,
            "time_offset_steps_us": np.unique(tp).tolist(),
            "monotonic_in_storage_order": naive_monotonic}


def dirs_to_xyz(dist_raw: np.ndarray, dirs: np.ndarray) -> np.ndarray:
    """dist_raw: uint16 [N]; dirs: float32 [N,3] unit vectors -> xyz [N,3]."""
    return dirs * (dist_raw.astype(np.float32) * DIST_RES)[:, None]
