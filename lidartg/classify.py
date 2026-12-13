"""Heuristic vehicle size classification from per-track temporal aggregation (Phase 11, A5).

Per track: select "good" observed frames (detection not truncated, enough points, not too far),
aggregate a high quantile (default p90) of l, w, h — LiDAR boxes are lower bounds of true size —
and apply ordered, configurable size rules (configs/classification.yaml). Tracks with too little
evidence are "Uncertain". All labels are HEURISTIC (size only, no appearance, no ground truth).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

GROUPS = {"motor_vehicle": ["Two-wheeler", "Car", "SUV/MUV", "LCV", "Bus", "Truck", "Other-motor"],
          "non_motorized": ["Bicycle", "Pedestrian"], "unknown": ["Uncertain"]}
CATEGORIES = GROUPS["motor_vehicle"] + GROUPS["non_motorized"] + GROUPS["unknown"]
NON_MOTORIZED = GROUPS["non_motorized"]


def group_of(cat: str, groups: dict | None = None) -> str:
    for g, cs in (groups or GROUPS).items():
        if cat in cs:
            return g
    return "unknown"
CONF_ORDER = ["none", "low", "medium", "high"]


def attach_detection_info(states: pd.DataFrame, dets: pd.DataFrame | None) -> pd.DataFrame:
    """Join per-detection quality info (n_points, truncated, min_range_m) and raw dims onto states."""
    st = states.copy()
    if dets is None or len(dets) == 0:
        return st
    cols = [c for c in ("det_id", "n_points", "truncated", "min_range_m", "l", "w", "h") if c in dets.columns]
    d = dets[cols].rename(columns={"l": "det_l", "w": "det_w", "h": "det_h"})
    return st.merge(d, on="det_id", how="left")


def aggregate_dims(states: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    a = cfg.get("aggregation", {})
    q = a.get("quantile", 0.9)
    obs = states[states["det_id"] >= 0] if "det_id" in states.columns else states
    # raw detection dims when available (the filter may smooth/lag size); else track dims
    use_det = all(c in obs.columns for c in ("det_l", "det_w", "det_h"))
    rows = []
    for tid, g in obs.groupby("track_id"):
        good = np.ones(len(g), bool)
        if "n_points" in g.columns:
            good &= g["n_points"].fillna(0).to_numpy() >= a.get("min_points", 30)
        if a.get("exclude_truncated", True) and "truncated" in g.columns:
            good &= ~g["truncated"].fillna(True).astype(bool).to_numpy()
        if "min_range_m" in g.columns:
            good &= g["min_range_m"].fillna(1e9).to_numpy() <= a.get("max_range_m", 45.0)
        n_good = int(good.sum())
        basis = "good_frames"
        sel = g[good]
        if n_good < a.get("min_good_frames", 3):
            sel, basis = g, "all_observed_frames"
        L = sel["det_l"] if use_det else sel["l"]
        W = sel["det_w"] if use_det else sel["w"]
        H = sel["det_h"] if use_det else sel["h"]
        if use_det:  # rows w/o detection join fall back to track dims
            L, W, H = L.fillna(sel["l"]), W.fillna(sel["w"]), H.fillna(sel["h"])
        v = g["speed"].median() if "speed" in g.columns else np.nan
        rows.append(dict(track_id=tid, n_obs=len(g), n_good=n_good, dims_basis=basis, speed_med=float(v),
                         l_used=float(L.quantile(q)), w_used=float(W.quantile(q)), h_used=float(H.quantile(q)),
                         l_med=float(L.median()), w_med=float(W.median()), h_med=float(H.median()),
                         l_iqr=float(L.quantile(.75) - L.quantile(.25)),
                         h_iqr=float(H.quantile(.75) - H.quantile(.25))))
    return pd.DataFrame(rows)


def _rule_ok(r: dict, l, w, h, v=np.nan) -> bool:
    if ("v_min" in r or "v_max" in r) and not np.isfinite(v):
        return False
    for k, v in (("l", l), ("w", w), ("h", h), ("v", v)):
        if f"{k}_min" in r and v < r[f"{k}_min"]:
            return False
        if f"{k}_max" in r and v > r[f"{k}_max"]:
            return False
    return True


def _margin(r: dict, l, w, h) -> float:
    m = np.inf
    for k, v in (("l", l), ("w", w), ("h", h)):
        if f"{k}_min" in r:
            m = min(m, v - r[f"{k}_min"])
        if f"{k}_max" in r:
            m = min(m, r[f"{k}_max"] - v)
    return float(m)


def rule_text(r: dict) -> str:
    parts = []
    for k in ("l", "w", "h", "v"):
        lo, hi = r.get(f"{k}_min"), r.get(f"{k}_max")
        if lo is not None and hi is not None:
            parts.append(f"{lo}<={k}<={hi}")
        elif lo is not None:
            parts.append(f"{k}>={lo}")
        elif hi is not None:
            parts.append(f"{k}<={hi}")
    txt = f"{r['category']}: " + " & ".join(parts)
    if r.get("max_confidence"):
        txt += f" (confidence <= {r['max_confidence']})"
    if r.get("note"):
        txt += f" — {r['note']}"
    return txt


def classify_one(l, w, h, n_good, n_obs, basis, cfg: dict, v=np.nan) -> tuple[str, str, str]:
    a, c = cfg.get("aggregation", {}), cfg.get("confidence", {})
    if n_obs < a.get("min_any_frames", 3) or not np.isfinite([l, w, h]).all():
        return "Uncertain", "none", "insufficient observations"
    for r in cfg["rules"]:
        if _rule_ok(r, l, w, h, v):
            ok_frames = n_good >= c.get("high_frames", 8) and basis == "good_frames"
            ok_margin = _margin(r, l, w, h) > c.get("margin_m", 0.15)
            conf = "high" if ok_frames and ok_margin else ("medium" if ok_frames or ok_margin else "low")
            if r["category"] in ("Other-motor", "Uncertain") or basis != "good_frames":
                conf = "low" if r["category"] != "Uncertain" else "none"
            cap = r.get("max_confidence")
            if cap and CONF_ORDER.index(conf) > CONF_ORDER.index(cap):
                conf = cap
            return r["category"], conf, rule_text(r)
    return "Uncertain", "none", "no size rule matched (too small / implausible dims)"


def classify_tracks(states: pd.DataFrame, cfg: dict, dets: pd.DataFrame | None = None,
                    summary: pd.DataFrame | None = None) -> pd.DataFrame:
    st = attach_detection_info(states, dets)
    agg = aggregate_dims(st, cfg)
    if len(agg) == 0:
        return pd.DataFrame(columns=["track_id", "category", "confidence", "rule"])
    res = [classify_one(r.l_used, r.w_used, r.h_used, r.n_good, r.n_obs, r.dims_basis, cfg, r.speed_med)
           for r in agg.itertuples()]
    agg["category"] = [x[0] for x in res]
    agg["confidence"] = [x[1] for x in res]
    agg["rule"] = [x[2] for x in res]
    agg["group"] = agg["category"].map(lambda c: group_of(c, cfg.get("groups")))
    agg["heuristic"] = True
    cols_extra = []
    if summary is not None and "group_hint" in summary.columns:
        agg = agg.merge(summary[["track_id", "group_hint"] + (["cls_votes"] if "cls_votes" in summary else [])],
                        on="track_id", how="left")
        agg["agrees_with_hint"] = agg["group_hint"].astype(str) == agg["group"]
        cols_extra = [c for c in ("group_hint", "cls_votes", "agrees_with_hint") if c in agg.columns]
    return agg[["track_id", "category", "confidence", "rule", "l_used", "w_used", "h_used",
                "speed_med", "n_obs", "n_good", "dims_basis", "l_med", "w_med", "h_med", "l_iqr", "h_iqr", "group", "heuristic"] + cols_extra]
