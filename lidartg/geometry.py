"""Shared coordinate frames (owned by the orchestrator; see docs/INTERFACES.md).

Sensor frame: x forward (optical axis), y left, z up, metres; sensor pitched
~21 deg down, mounted ~2.66 m above the ground.

Level frame ("road frame"): origin = point on the ground directly below the
sensor, z = height above the fitted ground plane, x = horizontal projection of
the sensor's forward axis, y = left.  p_level = R @ p_sensor + t.
The calibration JSON is produced by scripts/08_ground_segmentation.py.
"""
from __future__ import annotations

import json
from functools import lru_cache

import numpy as np

from . import paths

CALIB_PATH = paths.PROCESSED / "ground_calibration.json"


@lru_cache(maxsize=1)
def load_calibration(path: str | None = None) -> dict:
    p = paths.resolve(path) if path else CALIB_PATH
    with open(p, "r", encoding="utf-8") as f:
        c = json.load(f)
    c["R"] = np.asarray(c["R"], np.float64)
    c["t"] = np.asarray(c["t"], np.float64)
    return c


def to_level(xyz: np.ndarray, calib: dict | None = None) -> np.ndarray:
    c = calib or load_calibration()
    return (np.asarray(xyz, np.float64) @ c["R"].T + c["t"]).astype(np.float32)


def level_from_plane(normal, d) -> tuple[np.ndarray, np.ndarray]:
    """Rotation/translation mapping a sensor-frame ground plane n.p + d = 0 (d>0,
    n.z>0) to z=0, keeping x aligned with the sensor's forward heading."""
    n = np.asarray(normal, np.float64)
    n = n / np.linalg.norm(n)
    d = float(d) / np.linalg.norm(normal)
    if d < 0:
        n, d = -n, -d
    z = n
    x = np.array([1.0, 0.0, 0.0]) - n[0] * n      # sensor x projected onto the ground plane
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    R = np.stack([x, y, z])                       # rows: level axes expressed in sensor frame
    t = np.array([0.0, 0.0, d])                   # sensor origin is d above ground
    return R, t
