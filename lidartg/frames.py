"""Decoded frame store (memory-mapped, frame-by-frame access).

The E1R has a fixed pixel grid (verified per packet during decoding), so a
frame is fully described by its per-pixel range and intensity. Storage under
data/extracted/frames/:

    range_u16.npy      (F, 27648) uint16  raw distance units (x0.005 m), 0 = no return
    intensity_u8.npy   (F, 27648) uint8
    pkt_mask.npy       (F, 288)   bool    which packets of the frame were received
    pkt_ts.npy         (F, 288)   float64 header timestamp of each packet (sensor clock, s);
                                          advances per group of 8 packets (2.667 ms)
    pixel_dirs_raw.npy (27648, 3) int16   direction vector (Q15) per pixel
    pixel_toff_us.npy  (27648,)   uint16  per-pixel time offset within the frame
    frame_meta.csv     one row per frame (timestamps, packet count, validity)

Point (sensor frame, metres) = raw_dir / 32768 * range_u16 * 0.005, exactly as
RoboSense's rs_driver computes it.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from . import paths, rse1

FRAMES_DIR = paths.EXTRACTED / "frames"
GRID_COLS = 192   # pixels per row (from azimuth periodicity, script 03)
GRID_ROWS = rse1.POINTS_PER_FRAME // GRID_COLS  # 144


@dataclass
class Frame:
    idx: int
    sensor_ts: float
    wall_ts: float
    xyz: np.ndarray        # (N,3) float32, valid returns only
    intensity: np.ndarray  # (N,) uint8
    pixel: np.ndarray      # (N,) int32 pixel index of each point
    t: np.ndarray          # (N,) per-point acquisition time (sensor clock, s)


class FrameStore:
    def __init__(self, root: Path = FRAMES_DIR):
        self.root = Path(root)
        self.rng = np.load(self.root / "range_u16.npy", mmap_mode="r")
        self.inten = np.load(self.root / "intensity_u8.npy", mmap_mode="r")
        self.pkt_mask = np.load(self.root / "pkt_mask.npy", mmap_mode="r")
        self.pkt_ts = np.load(self.root / "pkt_ts.npy", mmap_mode="r")
        raw = np.load(self.root / "pixel_dirs_raw.npy")
        self.dirs = raw.astype(np.float32) / rse1.VECTOR_BASE
        self.toff = np.load(self.root / "pixel_toff_us.npy")
        self.meta = pd.read_csv(self.root / "frame_meta.csv")

    def __len__(self):
        return len(self.meta)

    def usable(self) -> np.ndarray:
        return self.meta.index[self.meta["usable"]].to_numpy()

    def range_m(self, i: int) -> np.ndarray:
        return np.asarray(self.rng[i], np.float32) * rse1.DIST_RES

    def xyz_full(self, i: int) -> np.ndarray:
        """(27648,3) incl. zeros for no-return pixels (organised cloud)."""
        return self.dirs * self.range_m(i)[:, None]

    def frame(self, i: int) -> Frame:
        r = self.range_m(i)
        v = np.flatnonzero(r > 0)
        m = self.meta.iloc[i]
        return Frame(i, float(m.sensor_ts), float(m.wall_ts), self.dirs[v] * r[v, None],
                     np.asarray(self.inten[i])[v], v.astype(np.int32), self.point_time(i, v))

    def point_time(self, i: int, pixels: np.ndarray) -> np.ndarray:
        """Acquisition time of pixels in frame i: packet header ts + block time offset."""
        return np.asarray(self.pkt_ts[i])[pixels // rse1.BLOCKS_PER_PKT] + self.toff[pixels] * 1e-6
