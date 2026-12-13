"""Per-pixel background range model for the static flash LiDAR (owned by A3).

The E1R's pixel directions are fixed, so every pixel sees the same static
surface (road, hedge, pole, sky) unless something moves through it. For each
pixel we estimate, over many usable frames and using valid returns only:

    bg_range   robust high percentile of the pixel's range (default p70); NaN
               when the pixel (almost) never returns -> "no-return background"
    bg_spread  upper-half noise scale = p(bg_q) - p(bg_q - spread_dq) (default
               p70 - p40); large for wind-blown vegetation / mixed edge pixels,
               ~mm for road and walls. Passing vehicles sit in the LOW tail of the
               range distribution, so neither statistic is biased by traffic as
               long as a pixel is occupied < ~40 % of the time.
    valid_frac fraction of frames (with the pixel's packet received) that return

Pixels of packets that were not received are treated as missing (NaN), not as
"no return". Computation is chunked over pixels, so peak RAM ~ F x chunk x 4 B.
"""
from __future__ import annotations

import numpy as np

from . import rse1

NO_RETURN_FOV_FRAC = 0.01   # valid_frac below this -> pixel outside the optical FOV / never returns


def pixel_stats(ranges: np.ndarray, q: float = 70.0, spread_dq: float = 30.0,
                min_valid_frac: float = 0.2) -> dict:
    """Background statistics from a (F, P) range array in metres (0 = no return,
    NaN = packet missing)."""
    R = np.asarray(ranges, np.float32)
    have = np.isfinite(R)
    valid = have & (R > 0)
    n_have = have.sum(0)
    valid_frac = np.where(n_have > 0, valid.sum(0) / np.maximum(n_have, 1), 0.0).astype(np.float32)
    Rv = np.where(valid, R, np.nan)
    with np.errstate(all="ignore"):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            hi, lo = np.nanpercentile(Rv, [q, max(q - spread_dq, 0.0)], axis=0)
    bg = hi.astype(np.float32)
    spread = (hi - lo).astype(np.float32)
    nob = valid_frac < min_valid_frac
    bg[nob] = np.nan
    spread[nob] = np.nan
    return {"bg_range": bg, "bg_spread": spread, "valid_frac": valid_frac}


def build_background(store, frames: np.ndarray, q: float = 70.0, spread_dq: float = 30.0,
                     min_valid_frac: float = 0.2, chunk: int = 3456, progress=None) -> dict:
    """Stream the frame store pixel-chunk by pixel-chunk (memory-mapped)."""
    frames = np.asarray(frames)
    P = store.rng.shape[1]
    out = {k: np.empty(P, np.float32) for k in ("bg_range", "bg_spread", "valid_frac")}
    pm = np.asarray(store.pkt_mask[frames])                     # (F, 288)
    for c0 in range(0, P, chunk):
        c1 = min(P, c0 + chunk)
        R = np.asarray(store.rng[frames, c0:c1], np.float32) * rse1.DIST_RES
        have = pm[:, np.arange(c0, c1) // rse1.BLOCKS_PER_PKT]
        R[~have] = np.nan
        st = pixel_stats(R, q, spread_dq, min_valid_frac)
        for k in out:
            out[k][c0:c1] = st[k]
        if progress:
            progress(c1, P)
    out["fov_mask"] = out["valid_frac"] >= NO_RETURN_FOV_FRAC   # pixel can return at all
    return out
