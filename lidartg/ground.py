"""Ground modelling for the static roadside E1R (owned by agent A2).

Contents
--------
* Per-pixel temporal background (median range over many frames): the E1R is a
  flash LiDAR with fixed pixel directions, so the median range of each pixel over
  time is the static scene with passing vehicles removed.
* Plane fitting: numpy RANSAC + least-squares refinement, and an *area-balanced*
  fit on per-cell median heights (so the dense near field does not dominate).
* ``GroundGrid``: per-cell ground height (level frame, default 0.5 m cells) for
  the region where the ground is observed, with nearest-cell extrapolation up to
  ``extrap_max_m`` and the primary plane (z = 0) beyond that.
* Segmentation: label points ground / non-ground by height above the ground
  model with a range-dependent threshold.

Typical use (other agents)::

    from lidartg import geometry, ground
    P = geometry.to_level(frame.xyz)                     # level frame
    g = ground.GroundGrid.load()                         # data/processed/ground_height_grid.npz
    h = ground.height_above_ground(P, g)                 # metres above local ground
    is_ground = ground.segment_ground(P, g)              # bool mask (params from configs)

``GroundGrid.lookup(x, y)`` returns the local ground height z_g (level frame) so
that ``z - z_g`` is the height above the local ground; it returns 0.0 (the plane)
outside the observed ground area + extrapolation band.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import paths

GRID_PATH = paths.PROCESSED / "ground_height_grid.npz"


# ----------------------------------------------------------------- background
def background_range(store, frames, stat: str = "median", min_valid: float = 0.5):
    """Per-pixel temporal statistic of range over ``frames``.

    Returns (bg_range[P] metres, 0 where invalid, valid_rate[P]). Pixels returning
    in fewer than ``min_valid`` of the frames get bg_range 0.
    """
    R = np.stack([np.asarray(store.rng[i]) for i in frames]).astype(np.float32)
    R *= 0.005
    valid = R > 0
    rate = valid.mean(0)
    R[~valid] = np.nan
    with np.errstate(all="ignore"):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            if stat == "median":
                bg = np.nanmedian(R, 0)
            elif stat.startswith("p"):
                bg = np.nanpercentile(R, float(stat[1:]), 0)
            else:
                raise ValueError(stat)
    bg = np.nan_to_num(bg, nan=0.0)
    bg[rate < min_valid] = 0.0
    return bg.astype(np.float32), rate.astype(np.float32)


# --------------------------------------------------------------------- planes
def normalize_plane(n, d):
    """Unit normal, d >= 0 (origin above plane), n.z > 0 convention."""
    n = np.asarray(n, np.float64)
    s = np.linalg.norm(n)
    n, d = n / s, float(d) / s
    if d < 0:
        n, d = -n, -d
    return n, d


def plane_lsq(pts):
    """Total-least-squares plane through pts -> (n, d)."""
    c = pts.mean(0)
    _, _, vt = np.linalg.svd(pts - c, full_matrices=False)
    n = vt[-1]
    if n[2] < 0:
        n = -n
    return normalize_plane(n, -n @ c)


def ransac_plane(pts, thresh=0.05, iters=500, seed=0, refine=True, max_tilt_deg=None, prior_n=None):
    """RANSAC plane fit. Optional constraint: normal within ``max_tilt_deg`` of ``prior_n``.

    Returns (n, d, inlier_mask).
    """
    pts = np.asarray(pts, np.float64)
    if len(pts) < 3:
        raise ValueError("need >= 3 points")
    rng = np.random.default_rng(seed)
    best, best_cnt = None, -1
    cos_lim = np.cos(np.deg2rad(max_tilt_deg)) if max_tilt_deg is not None else None
    for _ in range(iters):
        s = pts[rng.choice(len(pts), 3, replace=False)]
        n = np.cross(s[1] - s[0], s[2] - s[0])
        nn = np.linalg.norm(n)
        if nn < 1e-9:
            continue
        n /= nn
        if cos_lim is not None and abs(n @ prior_n) < cos_lim:
            continue
        d = -n @ s[0]
        cnt = int((np.abs(pts @ n + d) < thresh).sum())
        if cnt > best_cnt:
            best, best_cnt = (n, d), cnt
    if best is None:
        raise RuntimeError("RANSAC found no valid model")
    n, d = normalize_plane(*best)
    inl = np.abs(pts @ n + d) < thresh
    if refine and inl.sum() >= 3:
        for _ in range(3):
            n, d = plane_lsq(pts[inl])
            inl = np.abs(pts @ n + d) < thresh
    return n, d, inl


def plane_angles(n):
    """(pitch_deg, roll_deg) of the sensor implied by the ground normal in sensor frame.

    pitch > 0 = sensor nose-down (forward axis tilted towards the ground);
    roll > 0 = ground normal tilted towards +y in the sensor frame.
    """
    n = np.asarray(n, np.float64) / np.linalg.norm(n)
    pitch = np.degrees(np.arctan2(-n[0], n[2]))
    roll = np.degrees(np.arctan2(n[1], np.hypot(n[0], n[2])))
    return float(pitch), float(roll)


def robust_sigma(x):
    x = np.asarray(x, np.float64)
    return float(1.4826 * np.median(np.abs(x - np.median(x)))) if len(x) else float("nan")


def to_plane_frame(pts, n, d):
    """Express sensor points in the level frame defined by plane (n, d)."""
    from .geometry import level_from_plane
    R, t = level_from_plane(n, d)
    return np.asarray(pts, np.float64) @ R.T + t, R, t


def fit_plane_balanced(pts, n, d, cell=1.0, min_pts=5, band=0.3, thresh=0.06, iters=3,
                       ransac_iters=500, seed=0):
    """Area-balanced ground plane: iteratively fit a plane to per-cell median heights.

    ``pts`` are sensor-frame points, (n, d) an initial plane. Each XY cell (level
    frame) contributes one sample (its median height of points within ``band`` of
    the current plane), so dense near-field returns do not dominate.
    Returns (n, d, info) with the plane in the sensor frame.
    """
    pts = np.asarray(pts, np.float64)
    info = {}
    for it in range(iters):
        P, R, t = to_plane_frame(pts, n, d)
        m = np.abs(P[:, 2]) < band
        cx, cy, zm, cnt = cell_medians(P[m], cell, min_pts)
        C = np.c_[cx, cy, zm]
        if len(C) < 10:
            raise RuntimeError(f"too few ground cells ({len(C)})")
        n2, d2, inl = ransac_plane(C, thresh, ransac_iters, seed=seed + it,
                                   prior_n=np.array([0, 0, 1.0]), max_tilt_deg=5)
        ns, ds = normalize_plane(R.T @ n2, n2 @ t + d2)
        n, d = ns, ds
        info = {"n_cells": int(len(C)), "n_inlier_cells": int(inl.sum()),
                "cell_inlier_frac": float(inl.mean()),
                "cell_rmse_m": float(np.sqrt(np.mean((C[inl] @ n2 + d2) ** 2)))}
    return n, d, info


# ------------------------------------------------------------------ cell stats
def cell_index(x, y, x0, y0, cell):
    return (np.floor((np.asarray(x) - x0) / cell).astype(np.int64),
            np.floor((np.asarray(y) - y0) / cell).astype(np.int64))


def cell_medians(P, cell=0.5, min_pts=3):
    """Median z per XY cell. Returns (cx, cy, zmed, count) arrays for cells with >= min_pts."""
    P = np.asarray(P, np.float64)
    ix = np.floor(P[:, 0] / cell).astype(np.int64)
    iy = np.floor(P[:, 1] / cell).astype(np.int64)
    key = ix * 100003 + iy
    order = np.argsort(key, kind="stable")
    k, z = key[order], P[order, 2]
    starts = np.flatnonzero(np.r_[True, k[1:] != k[:-1]])
    ends = np.r_[starts[1:], len(k)]
    cnt = ends - starts
    keep = cnt >= min_pts
    zmed = np.array([np.median(z[s:e]) for s, e in zip(starts[keep], ends[keep])])
    ixs, iys = ix[order][starts[keep]], iy[order][starts[keep]]
    return (ixs + 0.5) * cell, (iys + 0.5) * cell, zmed, cnt[keep]


# ----------------------------------------------------------------- ground grid
@dataclass
class GroundGrid:
    """Per-cell ground height in the level frame.

    z[i, j] is the ground height at cell centre (x0 + (i+0.5)*cell, y0 + (j+0.5)*cell);
    NaN where the ground was not observed. ``filled`` holds the extrapolated values
    (nearest observed cell, within ``extrap_max_m``) used by ``lookup``.
    """
    x0: float
    y0: float
    cell: float
    z: np.ndarray        # (nx, ny) observed (NaN = unobserved)
    filled: np.ndarray   # (nx, ny) observed + nearest-cell extrapolation (NaN = use plane)
    count: np.ndarray    # (nx, ny) number of background points per cell
    extrap_max_m: float

    @classmethod
    def build(cls, P_ground, cell=0.5, min_pts=3, extrap_max_m=10.0, margin_m=None, smooth=True):
        """Build from level-frame points believed to be ground."""
        P = np.asarray(P_ground, np.float64)
        margin = extrap_max_m if margin_m is None else margin_m
        x0 = np.floor((P[:, 0].min() - margin) / cell) * cell
        y0 = np.floor((P[:, 1].min() - margin) / cell) * cell
        nx = int(np.ceil((P[:, 0].max() + margin - x0) / cell))
        ny = int(np.ceil((P[:, 1].max() + margin - y0) / cell))
        ix, iy = cell_index(P[:, 0], P[:, 1], x0, y0, cell)
        z = np.full((nx, ny), np.nan)
        cnt = np.zeros((nx, ny), np.int32)
        key = ix * ny + iy
        order = np.argsort(key, kind="stable")
        k = key[order]
        zz = P[order, 2]
        starts = np.flatnonzero(np.r_[True, k[1:] != k[:-1]])
        ends = np.r_[starts[1:], len(k)]
        for s, e in zip(starts, ends):
            kk = k[s]
            c = e - s
            cnt.flat[kk] = c
            if c >= min_pts:
                z.flat[kk] = np.median(zz[s:e])
        if smooth:
            z = _nanmedian_filter3(z)
        filled = _nearest_fill(z, cell, extrap_max_m)
        return cls(float(x0), float(y0), float(cell), z, filled, cnt, float(extrap_max_m))

    def lookup(self, x, y, observed_only: bool = False):
        """Ground height z_g (level frame) at (x, y); 0.0 (the primary plane) where unknown."""
        x = np.asarray(x, np.float64)
        y = np.asarray(y, np.float64)
        ix, iy = cell_index(x, y, self.x0, self.y0, self.cell)
        nx, ny = self.z.shape
        inside = (ix >= 0) & (ix < nx) & (iy >= 0) & (iy < ny)
        out = np.zeros(x.shape, np.float64)
        src = self.z if observed_only else self.filled
        v = src[ix[inside], iy[inside]]
        out[inside] = np.where(np.isfinite(v), v, 0.0)
        return out

    def save(self, path: Path | str = GRID_PATH, **meta) -> Path:
        p = paths.out_path(path)
        np.savez_compressed(p, x0=self.x0, y0=self.y0, cell=self.cell, z=self.z, filled=self.filled,
                            count=self.count, extrap_max_m=self.extrap_max_m,
                            meta=np.array(repr(meta)))
        return p

    @classmethod
    def load(cls, path: Path | str = GRID_PATH) -> "GroundGrid":
        f = np.load(paths.resolve(path), allow_pickle=False)
        return cls(float(f["x0"]), float(f["y0"]), float(f["cell"]), f["z"], f["filled"],
                   f["count"], float(f["extrap_max_m"]))


def _nanmedian_filter3(z):
    """3x3 NaN-aware median (only on observed cells) to suppress single-cell noise."""
    nx, ny = z.shape
    pad = np.pad(z, 1, constant_values=np.nan)
    stack = np.stack([pad[i:i + nx, j:j + ny] for i in range(3) for j in range(3)])
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        m = np.nanmedian(stack, 0)
    return np.where(np.isfinite(z), m, np.nan)


def _nearest_fill(z, cell, max_dist_m):
    from scipy.ndimage import distance_transform_edt
    known = np.isfinite(z)
    if not known.any():
        return z.copy()
    dist, (ii, jj) = distance_transform_edt(~known, return_indices=True)
    f = z[ii, jj]
    f[dist * cell > max_dist_m] = np.nan
    return f


# ---------------------------------------------------------------- segmentation
def height_above_ground(P, grid: GroundGrid | None = None):
    """Height of level-frame points above the local ground (grid) or the plane z=0."""
    P = np.asarray(P)
    if grid is None:
        return P[:, 2].astype(np.float64)
    return P[:, 2] - grid.lookup(P[:, 0], P[:, 1])


def ground_threshold(r_xy, base=0.15, slope=0.005, max_thr=0.35):
    """Range-dependent height threshold: base + slope * horizontal range, capped."""
    return np.minimum(base + slope * np.asarray(r_xy, np.float64), max_thr)


def segment_ground(P, grid: GroundGrid | None = None, base=0.15, slope=0.005, max_thr=0.35,
                   below=-0.5):
    """True for ground points: below < height_above_ground <= threshold(range).

    Points far below the ground model (< ``below``) are treated as non-ground
    (multipath / noise), not as ground.
    """
    h = height_above_ground(P, grid)
    thr = ground_threshold(np.hypot(P[:, 0], P[:, 1]), base, slope, max_thr)
    return (h <= thr) & (h >= below)
