"""Classical 3D object detection for the static roadside E1R flash LiDAR (owned by A3).

Pipeline per frame (all thresholds in configs/detection.yaml):
 1. Foreground = valid return whose range is significantly shorter than the
    per-pixel background range (lidartg.background):
        r < bg - max(abs_margin, rel_margin*bg, k_spread*bg_spread)
    Pixels whose background is "no return" (sky / beyond range) count as
    foreground when they return (optional, inside the optical FOV only).
 2. Foreground points -> level frame (lidartg.geometry.to_level); keep
    min_z < z < max_z (removes residual ground / noise / overhead clutter).
 3. Clustering = connected components of a graph whose edges are
      (a) pixel-grid neighbours (window radius `grid_win`) whose 3D distance is
          below  d_abs + d_rel * range * pixel_offset  (range-adaptive: the
          pixel footprint grows linearly with range), and
      (b) any two foreground points closer than `merge_xy` in level XY
          (bridges glass / dark-paint holes in the pixel mask).
 4. Oriented box per cluster in level XY: rectangle fitting by yaw search
    (criterion "area" = min-area, "closeness" = L-shape [Zhang et al. 2017],
    "variance"); l >= w, yaw wrapped to (-pi/2, pi/2]; height = robust top z
    above ground (box bottom on the ground, z=0).  Only visible surfaces are
    measured, so dimensions are LOWER BOUNDS; `truncated` flags clusters that
    touch the grid/FOV border or are occluded by a nearer surface.
 5. Heuristic size classes (cls_source="heuristic_size") and a heuristic score.
"""
from __future__ import annotations

import math

import numpy as np
from scipy import sparse
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

GRID_ROWS, GRID_COLS = 144, 192

DEFAULTS = {
    "foreground": {"abs_margin_m": 0.6, "rel_margin": 0.06, "k_spread": 3.0,
                   "min_range_m": 1.0, "max_range_m": 60.0, "no_bg_pixels_foreground": True},
    "height_filter": {"min_z_m": 0.25, "max_z_m": 5.0},
    "cluster": {"grid_win": 2, "d_abs_m": 0.35, "d_rel": 0.035, "merge_xy_m": 0.5,
                "min_points": 10},
    "box": {"criterion": "area", "yaw_step_deg": 1.0, "top_z_percentile": 98.0},
    "truncation": {"occlusion_margin_m": 1.0, "edge_rows": 1, "edge_cols": 1},
    "filter": {"min_height_m": 0.5, "max_zmin_m": 1.5, "max_l_m": 20.0, "max_w_m": 4.0,
               "max_h_m": 5.0},
    "classes": {
        "pedestrian": {"l_max": 1.2, "w_max": 1.0, "h_min": 1.0, "h_max": 2.2},
        "two_wheeler": {"l_max": 2.6, "w_max": 1.2, "h_min": 0.9, "h_max": 2.2},
        "car": {"l_min": 2.0, "w_min": 1.0, "h_min": 0.9, "l_max": 6.0, "w_max": 2.7, "h_max": 2.4},
        "large_vehicle": {"l_max": 20.0, "w_max": 3.5, "h_max": 5.0},
    },
    "score": {"n_sat": 60.0, "truncated_factor": 0.8, "unknown_factor": 0.5},
}


def merge_cfg(cfg: dict | None) -> dict:
    out = {k: (dict(v) if isinstance(v, dict) else v) for k, v in DEFAULTS.items()}
    out["classes"] = {k: dict(v) for k, v in DEFAULTS["classes"].items()}
    for k, v in (cfg or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            for kk, vv in v.items():
                if isinstance(vv, dict) and isinstance(out[k].get(kk), dict):
                    out[k][kk].update(vv)
                else:
                    out[k][kk] = vv
        else:
            out[k] = v
    return out


# ----------------------------------------------------------------- step 1
def foreground_mask(r: np.ndarray, have: np.ndarray, bg: dict, fcfg: dict) -> np.ndarray:
    """r (P,) metres (0 = no return), have (P,) packet received, bg from lidartg.background."""
    r = np.asarray(r, np.float32)
    valid = have & (r >= fcfg["min_range_m"]) & (r <= fcfg["max_range_m"])
    b = bg["bg_range"]
    s = np.nan_to_num(bg["bg_spread"], nan=0.0)
    hasb = np.isfinite(b)
    bb = np.where(hasb, b, 0.0)
    margin = np.maximum.reduce([np.full_like(bb, fcfg["abs_margin_m"]),
                                fcfg["rel_margin"] * bb, fcfg["k_spread"] * s])
    fg = valid & hasb & (r < bb - margin)
    if fcfg.get("no_bg_pixels_foreground", True):
        fg |= valid & ~hasb & bg["fov_mask"]
    return fg


# ----------------------------------------------------------------- step 3
def _grid_offsets(win: int):
    for dr in range(0, win + 1):
        for dc in range(-win, win + 1):
            if dr == 0 and dc <= 0:
                continue
            yield dr, dc


def cluster_points(pix: np.ndarray, xyz: np.ndarray, rng: np.ndarray, ccfg: dict) -> np.ndarray:
    """Label foreground points (pixel index, level xyz, range). Returns labels (N,)."""
    n = len(pix)
    if n == 0:
        return np.zeros(0, np.int64)
    H, W = GRID_ROWS, GRID_COLS
    slot = np.full(H * W, -1, np.int64)
    slot[pix] = np.arange(n)
    S = slot.reshape(H, W)
    ii, jj = [], []
    for dr, dc in _grid_offsets(int(ccfg["grid_win"])):
        a = S[0:H - dr, max(0, -dc):W - max(0, dc)]
        b = S[dr:H, max(0, dc):W + min(0, dc)]
        m = (a >= 0) & (b >= 0)
        if not m.any():
            continue
        ia, ib = a[m], b[m]
        d = np.linalg.norm(xyz[ia] - xyz[ib], axis=1)
        thr = ccfg["d_abs_m"] + ccfg["d_rel"] * np.minimum(rng[ia], rng[ib]) * math.hypot(dr, dc)
        k = d < thr
        ii.append(ia[k]); jj.append(ib[k])
    if ccfg.get("merge_xy_m", 0) > 0:
        pairs = cKDTree(xyz[:, :2]).query_pairs(ccfg["merge_xy_m"], output_type="ndarray")
        if len(pairs):
            ii.append(pairs[:, 0]); jj.append(pairs[:, 1])
    if ii:
        i = np.concatenate(ii); j = np.concatenate(jj)
    else:
        i = j = np.zeros(0, np.int64)
    g = sparse.coo_matrix((np.ones(len(i), np.int8), (i, j)), shape=(n, n))
    _, lab = connected_components(g, directed=False)
    return lab


# ----------------------------------------------------------------- step 4
def wrap_half_pi(a):
    """Wrap angle(s) to (-pi/2, pi/2]."""
    a = np.mod(np.asarray(a, float) + np.pi / 2, np.pi) - np.pi / 2
    return np.where(a <= -np.pi / 2 + 1e-12, a + np.pi, a)


def fit_rectangle(xy: np.ndarray, criterion: str = "area", yaw_step_deg: float = 1.0) -> dict:
    """Oriented rectangle around 2D points by yaw search over [0, 90 deg).
    Returns cx, cy, l, w (l >= w), yaw (long axis, wrapped to (-pi/2, pi/2])."""
    xy = np.asarray(xy, np.float64)
    th = np.deg2rad(np.arange(0.0, 90.0, yaw_step_deg))
    c, s = np.cos(th), np.sin(th)
    c1 = xy @ np.stack([c, s])            # (n,T) along e1
    c2 = xy @ np.stack([-s, c])           # (n,T) along e2
    mn1, mx1, mn2, mx2 = c1.min(0), c1.max(0), c2.min(0), c2.max(0)
    if criterion == "area" or len(xy) < 4:
        cost = (mx1 - mn1) * (mx2 - mn2)
        k = int(np.argmin(cost))
    elif criterion == "closeness":
        d1 = np.minimum(mx1 - c1, c1 - mn1)
        d2 = np.minimum(mx2 - c2, c2 - mn2)
        d = np.maximum(np.minimum(d1, d2), 0.05)
        k = int(np.argmax((1.0 / d).sum(0)))
    elif criterion == "variance":
        d1 = np.minimum(mx1 - c1, c1 - mn1)
        d2 = np.minimum(mx2 - c2, c2 - mn2)
        e1 = d1 < d2
        v = np.where(e1, d1, np.nan)
        w = np.where(~e1, d2, np.nan)
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            cost = np.nan_to_num(np.nanvar(v, 0)) + np.nan_to_num(np.nanvar(w, 0))
        k = int(np.argmin(cost))
    else:
        raise ValueError(f"unknown criterion {criterion}")
    a, b = mx1[k] - mn1[k], mx2[k] - mn2[k]
    m1, m2 = (mx1[k] + mn1[k]) / 2, (mx2[k] + mn2[k]) / 2
    cx = m1 * c[k] - m2 * s[k]
    cy = m1 * s[k] + m2 * c[k]
    if a >= b:
        l, w, yaw = a, b, th[k]
    else:
        l, w, yaw = b, a, th[k] + np.pi / 2
    return {"cx": float(cx), "cy": float(cy), "l": float(l), "w": float(w),
            "yaw": float(wrap_half_pi(yaw))}


# ----------------------------------------------------------------- step 4b
def truncation_flags(pix: np.ndarray, rng: np.ndarray, lab: np.ndarray, r_full: np.ndarray,
                     fov_mask: np.ndarray, tcfg: dict, above_ground: np.ndarray | None = None) -> np.ndarray:
    """Per-cluster bool: touches grid edge / out-of-FOV pixels, or a neighbouring
    pixel (8-neighbourhood) outside the cluster returns from >= occlusion_margin nearer
    AND lies above the ground (above_ground (P,) bool; ground just in front of an
    object's lower edge is nearer but is not an occluder)."""
    H, W = GRID_ROWS, GRID_COLS
    nl = int(lab.max()) + 1 if len(lab) else 0
    out = np.zeros(nl, bool)
    if nl == 0:
        return out
    row, col = pix // W, pix % W
    er, ec = int(tcfg.get("edge_rows", 1)), int(tcfg.get("edge_cols", 1))
    edge = (row < er) | (row >= H - er) | (col < ec) | (col >= W - ec)
    out[np.unique(lab[edge])] = True
    labgrid = np.full(H * W, -1, np.int64)
    labgrid[pix] = lab
    margin = float(tcfg["occlusion_margin_m"])
    for dr in (-1, 0, 1):
        for dc in (-1, 0, 1):
            if dr == 0 and dc == 0:
                continue
            rr, cc = row + dr, col + dc
            ok = (rr >= 0) & (rr < H) & (cc >= 0) & (cc < W)
            q = rr[ok] * W + cc[ok]
            mine = lab[ok]
            other = labgrid[q] != mine
            fovout = ~fov_mask[q]
            rq = r_full[q]
            occl = other & (rq > 0) & (rq < rng[ok] - margin)
            if above_ground is not None:
                occl &= above_ground[q]
            hit = (other & fovout) | occl
            if hit.any():
                out[np.unique(mine[hit])] = True
    return out


# ----------------------------------------------------------------- step 5
def classify(l, w, h, classes: dict) -> str:
    c = classes
    p = c["pedestrian"]
    if l <= p["l_max"] and w <= p["w_max"] and p["h_min"] <= h <= p["h_max"]:
        return "pedestrian"
    t = c["two_wheeler"]
    if l <= t["l_max"] and w <= t["w_max"] and t["h_min"] <= h <= t["h_max"]:
        return "two_wheeler"
    k = c["car"]
    if l <= k["l_max"] and w <= k["w_max"] and h <= k["h_max"]:
        ok = l >= k.get("l_min", 0) and w >= k.get("w_min", 0) and h >= k.get("h_min", 0)
        return "car" if ok else "unknown"
    g = c["large_vehicle"]
    if l <= g["l_max"] and w <= g["w_max"] and h <= g["h_max"]:
        return "large_vehicle"
    return "unknown"


def score_of(n, cls, truncated, scfg) -> float:
    """Heuristic confidence in [0,1]: point support saturating at n_sat, times
    penalties for truncation and for an unknown size class."""
    s = 1.0 - math.exp(-n / scfg["n_sat"])
    if truncated:
        s *= scfg["truncated_factor"]
    if cls == "unknown":
        s *= scfg["unknown_factor"]
    return round(float(s), 4)


# ----------------------------------------------------------------- frame
def detect_frame(r_full: np.ndarray, have: np.ndarray, dirs: np.ndarray, t_of, bg: dict,
                 to_level, cfg: dict) -> tuple[list[dict], dict]:
    """Detect objects in one frame.

    r_full (P,) range in m; have (P,) packet received; dirs (P,3) unit-ish pixel
    directions (sensor frame); t_of(pixels) -> per-point times; to_level(xyz) ->
    level-frame xyz.  Returns (detections, diagnostics)."""
    fg = foreground_mask(r_full, have, bg, cfg["foreground"])
    pix = np.flatnonzero(fg)
    xyz = to_level(dirs[pix] * r_full[pix, None]) if len(pix) else np.zeros((0, 3), np.float32)
    hf = cfg["height_filter"]
    keep = (xyz[:, 2] > hf["min_z_m"]) & (xyz[:, 2] < hf["max_z_m"])
    pix, xyz = pix[keep], xyz[keep]
    rng = r_full[pix]
    # level z of every valid pixel (for the occluder test)
    vz = np.flatnonzero(r_full > 0)
    above = np.zeros(len(r_full), bool)
    if len(vz):
        above[vz] = to_level(dirs[vz] * r_full[vz, None])[:, 2] > hf["min_z_m"]
    diag = {"n_fg_pixels": int(fg.sum()), "n_fg_points": int(len(pix)), "n_clusters": 0,
            "n_rejected": 0}
    if len(pix) == 0:
        return [], diag
    lab = cluster_points(pix, xyz, rng, cfg["cluster"])
    trunc = truncation_flags(pix, rng, lab, r_full, bg["fov_mask"], cfg["truncation"], above)
    diag["n_clusters"] = int(lab.max()) + 1
    order = np.argsort(lab, kind="stable")
    bounds = np.flatnonzero(np.diff(lab[order])) + 1
    groups = np.split(order, bounds)
    ccfg, bcfg, flt = cfg["cluster"], cfg["box"], cfg["filter"]
    dets = []
    for g in groups:
        if len(g) < ccfg["min_points"]:
            diag["n_rejected"] += 1
            continue
        P = xyz[g]
        top = float(np.percentile(P[:, 2], bcfg["top_z_percentile"]))
        zmin = float(P[:, 2].min())
        if top < flt["min_height_m"] or zmin > flt["max_zmin_m"]:
            diag["n_rejected"] += 1
            continue
        box = fit_rectangle(P[:, :2], bcfg["criterion"], bcfg["yaw_step_deg"])
        if box["l"] > flt["max_l_m"] or box["w"] > flt["max_w_m"] or top > flt["max_h_m"]:
            diag["n_rejected"] += 1
            continue
        tr = bool(trunc[lab[g[0]]])
        cls = classify(box["l"], box["w"], top, cfg["classes"])
        t = np.asarray(t_of(pix[g]), np.float64)
        dets.append({"cx": box["cx"], "cy": box["cy"], "cz": top / 2.0, "l": box["l"],
                     "w": box["w"], "h": top, "yaw": box["yaw"], "n_points": int(len(g)),
                     "score": score_of(len(g), cls, tr, cfg["score"]), "cls": cls,
                     "cls_source": "heuristic_size", "min_range_m": float(rng[g].min()),
                     "truncated": tr, "t": float(t.mean()), "zmin": zmin,
                     "_pix": pix[g]})
    return dets, diag
