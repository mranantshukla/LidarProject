"""Regression tests for the RoboSense E1R decoder and acquisition-time model."""
import struct
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lidartg import rse1  # noqa: E402

STEP = 2667.4e-6
TOFF_PKT = np.repeat(np.arange(12) * 216, 8).astype(np.uint16)   # measured per-packet pattern


def make_packet(seq, ts, dist=None, dirs=None, inten=None, toff=TOFF_PKT):
    sec, usec = int(ts), int(round((ts - int(ts)) * 1e6))
    hdr = rse1.MSOP_ID + struct.pack(">HHBB", seq, 0, 4, 0) + sec.to_bytes(6, "big") + usec.to_bytes(4, "big")
    hdr += bytes(10) + bytes([98, 53 + 80])
    blk = np.zeros(96, rse1.BLOCK_DTYPE)
    blk["t_off"] = toff
    blk["dist"] = dist if dist is not None else 2000
    d = dirs if dirs is not None else np.tile([32767, 0, 0], (96, 1))
    blk["vx"], blk["vy"], blk["vz"] = d[:, 0], d[:, 1], d[:, 2]
    blk["inten"] = inten if inten is not None else 7
    pl = hdr + blk.tobytes() + bytes(16)
    assert len(pl) == rse1.MSOP_LEN
    return pl


def frame_ts(t0=1000.0):
    return t0 + (np.arange(288) // 8) * STEP


def test_header_roundtrip():
    pl = make_packet(17, 946424.093579)
    h = rse1.parse_msop_header(pl)
    assert rse1.is_msop(pl) and h.seq == 17 and h.return_mode == 4 and h.lidar_type == 98
    assert h.temperature_c == 53 and abs(h.sensor_ts - 946424.093579) < 1e-6


def test_xyz_matches_rs_driver_formula():
    d = np.tile([0, 23170, 23170], (96, 1))        # 45 deg in y-z plane (Q15)
    pl = make_packet(0, 1.0, dist=np.full(96, 2000), dirs=d)
    xyz, valid = rse1.blocks_to_xyz(rse1.parse_msop_blocks(pl))
    # rs_driver: x = vx * distance / 32768 with distance = dist * 0.005
    assert valid.all()
    np.testing.assert_allclose(xyz[0], [0, 23170 * 10 / 32768, 23170 * 10 / 32768], rtol=1e-6)


def test_zero_distance_is_invalid_not_dropped_silently():
    pl = make_packet(0, 1.0, dist=np.r_[np.zeros(10), np.full(86, 100)].astype(np.uint16))
    _, valid = rse1.blocks_to_xyz(rse1.parse_msop_blocks(pl))
    assert valid.sum() == 86


def test_readout_model_accepts_real_e1r_pattern():
    r = rse1.validate_readout(frame_ts(), np.tile(TOFF_PKT, 288))
    assert r["ok"], r["checks"]
    assert abs(r["span_ms"] - (35 * STEP + 2376e-6) * 1e3) < 1e-3   # 95.73 ms is a complete frame
    # the naive assumption that caused the original failure is false for E1R data:
    assert r["monotonic_in_storage_order"] is False


def test_readout_model_rejects_broken_timing():
    ts = frame_ts()
    ts[5] += 1e-3                                   # one packet off its group timestamp
    assert not rse1.validate_readout(ts, np.tile(TOFF_PKT, 288))["ok"]
    bad = np.tile(TOFF_PKT, 288)
    bad[100] = 9999                                 # pattern differs in one packet
    assert not rse1.validate_readout(frame_ts(), bad)["ok"]


def test_point_times_keep_pixel_correspondence():
    t = rse1.point_times(frame_ts(0.0), np.tile(TOFF_PKT, 288))
    assert t.shape == (27648,)
    assert t[96] == 0.0 and t[95] == pytest.approx(2376e-6)   # restarts at packet 1, same group
    assert t[768] == pytest.approx(STEP)                       # next 8-packet group


@pytest.mark.skipif(not (ROOT / "data/extracted/frames/pkt_ts.npy").exists(), reason="frame store not built")
def test_decoded_store_follows_model():
    from lidartg.frames import FrameStore
    S = FrameStore()
    i = int(np.flatnonzero(np.asarray(S.pkt_mask).all(1))[100])
    assert rse1.validate_readout(np.asarray(S.pkt_ts[i]), S.toff)["ok"]
    f = S.frame(i)
    assert np.isfinite(f.xyz).all() and len(f.xyz) > 20000
