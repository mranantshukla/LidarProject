"""Reusable point-cloud preprocessing (owned by agent A2).

All functions are numpy/scipy only (deterministic, testable) and operate on one
frame at a time. Coordinates: sensor frame in, level frame (lidartg.geometry)
for ROI/height operations.

Stages used by scripts/07_preprocess.py (``preprocess_frame``):
  1. invalid removal      - no-return / non-finite / outside [min_range, max_range]
  2. ROI (level frame)    - x/y box + z window above the local ground
  3. outlier removal      - statistical (k-NN mean distance) and/or radius
  4. voxel downsampling   - centroid per voxel (intensity averaged); optional

Background / foreground helpers (flash LiDAR, fixed pixel directions):
  ``foreground_mask`` and ``bev_components`` (connected components on a BEV
  occupancy grid) are used for frame analysis (scripts/06_analyze_frames.py).
"""
from __future__ import annotations

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree


# ---------------------------------------------------------------- basic masks
def valid_mask(xyz, min_range=0.5, max_range=200.0):
    xyz = np.asarray(xyz)
    r = np.linalg.norm(xyz, axis=1)
    return np.isfinite(xyz).all(1) & (r >= min_range) & (r <= max_range)


def roi_mask(P_level, x_range, y_range, z_range, h=None):
    """Box ROI in the level frame. ``z_range`` applies to ``h`` (height above local
    ground) when given, else to P_level z."""
    P = np.asarray(P_level)
    z = P[:, 2] if h is None else np.asarray(h)
    return ((P[:, 0] >= x_range[0]) & (P[:, 0] <= x_range[1]) &
            (P[:, 1] >= y_range[0]) & (P[:, 1] <= y_range[1]) &
            (z >= z_range[0]) & (z <= z_range[1]))


def statistical_outlier_mask(P, k=8, std_ratio=2.5, range_adaptive=True):
    """Keep points whose mean k-NN distance <= mean + std_ratio*std.

    With ``range_adaptive`` the k-NN distance is divided by the point's range:
    the E1R's angular sampling makes neighbour spacing grow linearly with range,
    so the plain criterion would delete distant (sparse but genuine) objects.
    """
    P = np.asarray(P, np.float64)
    if len(P) <= k:
        return np.ones(len(P), bool)
    d, _ = cKDTree(P).query(P, k + 1)
    md = d[:, 1:].mean(1)
    if range_adaptive:
        md = md / np.maximum(np.linalg.norm(P, axis=1), 1.0)
    return md <= md.mean() + std_ratio * md.std()


def radius_outlier_mask(P, radius=0.5, min_neighbors=2, range_scale=0.0, origin=None):
    """Keep points with >= min_neighbors other points within radius (+ range_scale*range)."""
    P = np.asarray(P, np.float64)
    if len(P) == 0:
        return np.zeros(0, bool)
    if min_neighbors <= 0:
        return np.ones(len(P), bool)
    if len(P) <= min_neighbors:
        return np.zeros(len(P), bool)
    o = np.zeros(3) if origin is None else np.asarray(origin, float)
    rad = radius + range_scale * np.linalg.norm(P - o, axis=1)
    # >= m neighbours within rad  <=>  distance to the m-th nearest other point <= rad
    d, _ = cKDTree(P).query(P, min_neighbors + 1)
    return d[:, min_neighbors] <= rad


def voxel_downsample(P, voxel, attrs=None):
    """Centroid per voxel. Returns (P_ds, attrs_ds or None, voxel_index_of_each_input_point)."""
    P = np.asarray(P, np.float64)
    if len(P) == 0 or voxel <= 0:
        return P, attrs, np.arange(len(P))
    key = np.floor(P / voxel).astype(np.int64)
    _, inv, cnt = np.unique(key, axis=0, return_inverse=True, return_counts=True)
    inv = inv.ravel()
    out = np.zeros((len(cnt), 3))
    np.add.at(out, inv, P)
    out /= cnt[:, None]
    a_out = None
    if attrs is not None:
        a = np.asarray(attrs, np.float64)
        a_out = np.zeros((len(cnt),) + a.shape[1:])
        np.add.at(a_out, inv, a)
        a_out /= cnt.reshape((-1,) + (1,) * (a.ndim - 1))
    return out, a_out, inv


# ---------------------------------------------------------- background / fg
def foreground_mask(range_m, bg_range, margin=0.5, rel=0.03):
    """Pixel is foreground if it returns and is closer than the background by
    max(margin, rel*bg), or returns where the background has no stable return."""
    r = np.asarray(range_m)
    bg = np.asarray(bg_range)
    v = r > 0
    thr = np.maximum(margin, rel * bg)
    return v & ((bg <= 0) | (r < bg - thr))


def bev_components(P, cell=0.4, x_range=(-5, 70), y_range=(-60, 60), min_points=1):
    """Connected components (8-neighbourhood) of BEV occupancy. Returns label per
    point (-1 = outside grid or component smaller than ``min_points``)."""
    P = np.asarray(P)
    lab = np.full(len(P), -1, np.int64)
    if len(P) == 0:
        return lab
    ix = np.floor((P[:, 0] - x_range[0]) / cell).astype(np.int64)
    iy = np.floor((P[:, 1] - y_range[0]) / cell).astype(np.int64)
    nx = int(np.ceil((x_range[1] - x_range[0]) / cell))
    ny = int(np.ceil((y_range[1] - y_range[0]) / cell))
    ok = (ix >= 0) & (ix < nx) & (iy >= 0) & (iy < ny)
    occ = np.zeros((nx, ny), bool)
    occ[ix[ok], iy[ok]] = True
    L, n = ndimage.label(occ, structure=np.ones((3, 3), bool))
    lab[ok] = L[ix[ok], iy[ok]] - 1
    if min_points > 1 and n:
        cnt = np.bincount(lab[lab >= 0], minlength=n)
        small = cnt < min_points
        lab[(lab >= 0) & small[np.maximum(lab, 0)]] = -1
    # relabel consecutively
    u = np.unique(lab[lab >= 0])
    remap = np.full(n + 1, -1)
    remap[u] = np.arange(len(u))
    lab[lab >= 0] = remap[lab[lab >= 0]]
    return lab


def cluster_summary(P, h, labels, cols=None, edge_cols=2, n_cols=192):
    """Per-cluster stats: n, centroid, PCA length/width/yaw (BEV), max / p95 height, min range,
    touches_edge (pixel column within ``edge_cols`` of the FOV edge)."""
    out = []
    for c in range(labels.max() + 1 if len(labels) else 0):
        m = labels == c
        if not m.any():
            continue
        Q = P[m]
        xy = Q[:, :2] - Q[:, :2].mean(0)
        if len(Q) >= 3:
            w, v = np.linalg.eigh(np.cov(xy.T))
            ax = v[:, 1]
        else:
            ax = np.array([1.0, 0.0])
        s = xy @ ax
        lt = xy @ np.array([-ax[1], ax[0]])
        yaw = float(np.arctan2(ax[1], ax[0]))
        yaw = (yaw + np.pi / 2) % np.pi - np.pi / 2
        rec = dict(cluster=c, n=int(m.sum()), cx=float(Q[:, 0].mean()), cy=float(Q[:, 1].mean()),
                   length=float(np.ptp(s)), width=float(np.ptp(lt)), yaw=yaw,
                   hmax=float(np.max(h[m])), h95=float(np.percentile(h[m], 95)), min_range=float(np.min(np.hypot(Q[:, 0], Q[:, 1]))),
                   touches_edge=False)
        if cols is not None:
            cc = cols[m]
            rec["touches_edge"] = bool((cc.min() < edge_cols) or (cc.max() >= n_cols - edge_cols))
        out.append(rec)
    return out


# --------------------------------------------------------------- full pipeline
def preprocess_frame(xyz, intensity, calib, grid=None, cfg=None):
    """Run the preprocessing stages on one frame.

    Returns dict with ``P`` (level-frame points kept), ``intensity``, ``h`` (height
    above local ground), ``idx`` (indices into the input arrays, None after
    downsampling) and ``counts`` (points after each stage).
    """
    from .ground import height_above_ground
    cfg = cfg or {}
    counts = {"raw": int(len(xyz))}
    m = valid_mask(xyz, cfg.get("min_range_m", 0.5), cfg.get("max_range_m", 200.0))
    idx = np.flatnonzero(m)
    counts["valid"] = int(len(idx))
    P = (np.asarray(xyz, np.float64)[idx] @ calib["R"].T + calib["t"])
    h = height_above_ground(P, grid)
    roi = cfg.get("roi")
    if roi:
        k = roi_mask(P, roi["x_range"], roi["y_range"], roi["h_range"], h)
        idx, P, h = idx[k], P[k], h[k]
    counts["roi"] = int(len(idx))
    so = cfg.get("statistical_outlier")
    if so and so.get("enabled", True) and len(P):
        k = statistical_outlier_mask(P, so["k"], so["std_ratio"], so.get("range_adaptive", True))
        idx, P, h = idx[k], P[k], h[k]
    counts["sor"] = int(len(idx))
    ro = cfg.get("radius_outlier")
    if ro and ro.get("enabled", True) and len(P):
        k = radius_outlier_mask(P, ro["radius_m"], ro["min_neighbors"], ro.get("range_scale", 0.0),
                                origin=np.asarray(calib["t"]))
        idx, P, h = idx[k], P[k], h[k]
    counts["ror"] = int(len(idx))
    inten = np.asarray(intensity, np.float64)[idx]
    vox = cfg.get("voxel_m", 0.0)
    out = dict(P=P, intensity=inten, h=h, idx=idx, counts=counts)
    if vox and vox > 0:
        Pd, attrs, _ = voxel_downsample(P, vox, np.c_[inten, h])
        out.update(P=Pd, intensity=attrs[:, 0], h=attrs[:, 1], idx=None)
    counts["voxel"] = int(len(out["P"]))
    return out


# ------------------------------------------------------------------ PCD I/O
_PCD_TYPES = {np.dtype(np.float32): ("F", 4), np.dtype(np.float64): ("F", 8), np.dtype(np.uint8): ("U", 1),
              np.dtype(np.uint16): ("U", 2), np.dtype(np.uint32): ("U", 4), np.dtype(np.int32): ("I", 4)}


def write_pcd(path, xyz, fields: dict | None = None, binary: bool = True):
    """Write a PCD v0.7 file (x y z + extra per-point scalar fields, e.g. intensity)."""
    xyz = np.asarray(xyz, np.float32)
    cols = {"x": xyz[:, 0], "y": xyz[:, 1], "z": xyz[:, 2]}
    for k, v in (fields or {}).items():
        v = np.asarray(v)
        if v.dtype not in _PCD_TYPES:
            v = v.astype(np.float32)
        cols[k] = v
    n = len(xyz)
    names = list(cols)
    types = [_PCD_TYPES[cols[k].dtype] for k in names]
    hdr = ("# .PCD v0.7 - Point Cloud Data file format\nVERSION 0.7\n"
           f"FIELDS {' '.join(names)}\nSIZE {' '.join(str(s) for _, s in types)}\n"
           f"TYPE {' '.join(t for t, _ in types)}\nCOUNT {' '.join('1' for _ in names)}\n"
           f"WIDTH {n}\nHEIGHT 1\nVIEWPOINT 0 0 0 1 0 0 0\nPOINTS {n}\nDATA {'binary' if binary else 'ascii'}\n")
    with open(path, "wb") as f:
        f.write(hdr.encode("ascii"))
        if binary:
            rec = np.empty(n, dtype=[(k, cols[k].dtype) for k in names])
            for k in names:
                rec[k] = cols[k]
            f.write(rec.tobytes())
        else:
            for i in range(n):
                f.write((" ".join(repr(float(cols[k][i])) if cols[k].dtype.kind == "f" else str(int(cols[k][i]))
                                  for k in names) + "\n").encode("ascii"))
    return path


def read_pcd(path):
    """Minimal reader for files written by ``write_pcd`` (binary or ascii). Returns dict of arrays."""
    with open(path, "rb") as f:
        hdr = {}
        while True:
            line = f.readline().decode("ascii").strip()
            if line.startswith("#") or not line:
                continue
            k, *v = line.split()
            hdr[k] = v
            if k == "DATA":
                break
        names, sizes, types = hdr["FIELDS"], [int(s) for s in hdr["SIZE"]], hdr["TYPE"]
        n = int(hdr["POINTS"][0])
        dt = [(nm, {"F": "f", "U": "u", "I": "i"}[t] + str(s)) for nm, s, t in zip(names, sizes, types)]
        if hdr["DATA"][0] == "binary":
            rec = np.frombuffer(f.read(n * np.dtype(dt).itemsize), dtype=dt)
        else:
            rec = np.loadtxt(f, dtype=dt, ndmin=1)
    return {k: np.asarray(rec[k]) for k in names}


def write_ply(path, xyz, fields: dict | None = None):
    """Binary little-endian PLY with float x y z + extra scalar properties (e.g. intensity)."""
    xyz = np.asarray(xyz, np.float32)
    cols = {"x": xyz[:, 0], "y": xyz[:, 1], "z": xyz[:, 2]}
    tmap = {"f4": "float", "f8": "double", "u1": "uchar", "u2": "ushort", "u4": "uint", "i4": "int"}
    for k, v in (fields or {}).items():
        v = np.asarray(v)
        if v.dtype.str[1:] not in tmap:
            v = v.astype(np.float32)
        cols[k] = v
    n = len(xyz)
    hdr = "ply\nformat binary_little_endian 1.0\nelement vertex %d\n" % n
    hdr += "".join(f"property {tmap[v.dtype.str[1:]]} {k}\n" for k, v in cols.items()) + "end_header\n"
    rec = np.empty(n, dtype=[(k, "<" + v.dtype.str[1:]) for k, v in cols.items()])
    for k, v in cols.items():
        rec[k] = v
    with open(path, "wb") as f:
        f.write(hdr.encode("ascii"))
        f.write(rec.tobytes())
    return path


def write_kitti_bin(path, xyz, intensity01):
    """KITTI velodyne format: float32 (x, y, z, reflectance in [0,1]) per point."""
    a = np.c_[np.asarray(xyz, np.float32), np.asarray(intensity01, np.float32)].astype(np.float32)
    a.tofile(path)
    return path


def read_kitti_bin(path):
    return np.fromfile(path, np.float32).reshape(-1, 4)
