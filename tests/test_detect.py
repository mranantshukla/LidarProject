"""Unit tests for lidartg.detect / lidartg.background (synthetic data)."""
import math

import numpy as np

from lidartg import background, detect

H, W = detect.GRID_ROWS, detect.GRID_COLS
P = H * W


def test_wrap_half_pi():
    a = detect.wrap_half_pi(np.array([0.0, np.pi / 2, -np.pi / 2, np.pi, 3.0, -3.0]))
    assert np.all(a > -np.pi / 2 - 1e-9) and np.all(a <= np.pi / 2 + 1e-9)
    assert np.isclose(a[1], np.pi / 2) and np.isclose(a[2], np.pi / 2) and np.isclose(a[3], 0.0)


def _rect_points(cx, cy, l, w, yaw, n=400, seed=0):
    rng = np.random.default_rng(seed)
    u = rng.uniform(-l / 2, l / 2, n)
    v = rng.uniform(-w / 2, w / 2, n)
    c, s = math.cos(yaw), math.sin(yaw)
    return np.c_[cx + u * c - v * s, cy + u * s + v * c]


def test_fit_rectangle_recovers_box():
    for crit in ("area", "closeness", "variance"):
        for yaw in (0.3, -1.2, 1.4):
            xy = _rect_points(10, -4, 4.5, 1.8, yaw)
            b = detect.fit_rectangle(xy, crit, 0.5)
            assert b["l"] >= b["w"]
            assert abs(b["l"] - 4.5) < 0.3 and abs(b["w"] - 1.8) < 0.3, (crit, b)
            assert abs(detect.wrap_half_pi(b["yaw"] - yaw)) < np.deg2rad(4), (crit, yaw, b)
            assert abs(b["cx"] - 10) < 0.2 and abs(b["cy"] + 4) < 0.2


def test_background_stats_ignore_traffic_and_missing():
    F = 200
    R = np.full((F, 4), 20.0, np.float32)
    R[:40, 0] = 8.0                   # pixel 0: occupied 20 % of time by a vehicle
    R[:, 1] = 0.0                     # pixel 1: never returns (sky)
    R[::7, 2] = np.nan                # pixel 2: missing packets
    R[:, 3] = 20 + np.random.default_rng(1).normal(0, 1.0, F)   # vegetation-like noise
    st = background.pixel_stats(R, 70, 30, 0.2)
    assert abs(st["bg_range"][0] - 20) < 1e-3
    assert np.isnan(st["bg_range"][1]) and st["valid_frac"][1] == 0
    assert st["valid_frac"][2] == 1.0
    assert st["bg_spread"][3] > 0.5 and st["bg_spread"][0] < 1e-3


def _scene():
    """Flat-ish background at 20 m everywhere; returns (dirs, bg)."""
    rows, cols = np.divmod(np.arange(P), W)
    az = np.deg2rad((cols - W / 2) * 0.7)
    el = np.deg2rad((rows - H / 2) * 0.6)
    dirs = np.c_[np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)].astype(np.float32)
    bg = {"bg_range": np.full(P, 20.0, np.float32), "bg_spread": np.zeros(P, np.float32),
          "valid_frac": np.ones(P, np.float32)}
    bg["fov_mask"] = np.ones(P, bool)
    return dirs, bg


def test_detect_frame_finds_object_and_flags():
    dirs, bg = _scene()
    r = np.full(P, 20.0, np.float32)
    rows, cols = np.divmod(np.arange(P), W)
    obj = (rows >= 70) & (rows < 85) & (cols >= 90) & (cols < 110)     # object at 10 m
    r[obj] = 10.0
    edge = (rows >= 70) & (rows < 80) & (cols >= W - 6)               # object at right grid edge
    r[edge] = 8.0
    have = np.ones(P, bool)
    # level frame = sensor frame lifted 2 m (so the object region has z > 0.25)
    to_level = lambda x: (np.asarray(x) + np.array([0, 0, 2.0])).astype(np.float32)  # noqa: E731
    cfg = detect.merge_cfg({"filter": {"max_zmin_m": 5.0}})
    dets, diag = detect.detect_frame(r, have, dirs, lambda p: np.full(len(p), 1.5), bg, to_level, cfg)
    assert diag["n_fg_pixels"] == int(obj.sum() + edge.sum())
    assert len(dets) == 2
    d_obj = min(dets, key=lambda d: abs(d["min_range_m"] - 10))
    d_edge = min(dets, key=lambda d: abs(d["min_range_m"] - 8))
    assert d_obj["n_points"] == obj.sum() and not d_obj["truncated"]
    assert d_edge["truncated"]
    assert d_obj["cls_source"] == "heuristic_size" and d_obj["t"] == 1.5
    for d in dets:
        assert d["l"] >= d["w"] and -np.pi / 2 < d["yaw"] <= np.pi / 2 + 1e-9


def test_occlusion_flag_and_ground_neighbour_not_occluder():
    dirs, bg = _scene()
    rows, cols = np.divmod(np.arange(P), W)
    r = np.full(P, 20.0, np.float32)
    far = (rows >= 70) & (rows < 85) & (cols >= 90) & (cols < 110)
    r[far] = 12.0
    lab = np.zeros(int(far.sum()), int)
    pix = np.flatnonzero(far)
    occluder = (rows >= 70) & (rows < 85) & (cols == 110)          # nearer pixel column beside it
    r2 = r.copy()
    r2[occluder] = 5.0
    above = np.ones(P, bool)
    tcfg = detect.DEFAULTS["truncation"]
    assert detect.truncation_flags(pix, r2[pix], lab, r2, bg["fov_mask"], tcfg, above)[0]
    above[occluder] = False                                          # same nearer pixels but ground
    assert not detect.truncation_flags(pix, r2[pix], lab, r2, bg["fov_mask"], tcfg, above)[0]
    assert not detect.truncation_flags(pix, r[pix], lab, r, bg["fov_mask"], tcfg, above)[0]


def test_classify():
    cl = detect.DEFAULTS["classes"]
    assert detect.classify(0.6, 0.4, 1.7, cl) == "pedestrian"
    assert detect.classify(1.8, 0.7, 1.4, cl) == "two_wheeler"
    assert detect.classify(4.3, 1.8, 1.5, cl) == "car"
    assert detect.classify(9.0, 2.5, 3.2, cl) == "large_vehicle"
    assert detect.classify(1.5, 1.4, 0.6, cl) == "unknown"
