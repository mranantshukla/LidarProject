"""Headway / tailgating measurement in road coordinates (Phase 14, agent A6).

Coordinate conventions
----------------------
* Road model (``outputs/traffic_analytics/road_model.json``): ``s`` = (p - origin) . axis,
  ``d`` = (p - origin) . lateral, with p the box centre in the level frame. Direction A travels
  along +axis, direction B along -axis.
* Direction-signed progress: ``sigma`` = +1 (A) / -1 (B); ``p = sigma * s`` and
  ``v = sigma * v_s`` so that for every vehicle "ahead" means larger ``p`` and ``v > 0`` when
  moving in its direction of travel.
* Front reference point: ``front = p + ext/2`` where ``ext`` is the along-road extent of the box
  (``l |cos(dpsi)| + w |sin(dpsi)|``; dpsi = box heading - road axis angle).  In the
  ``centre_plus_length`` mode ``front = p + L/2`` with the robust track length L.
* Front-to-front distance (= space headway) ``f2f = front_lead - front_follow``.
  Bumper-to-bumper gap ``gap = f2f - L_lead`` (the leader's rear bumper is ``L_lead`` behind its
  front).  LiDAR sees only the sensor-facing sides, so L is a LOWER bound of the true length and
  ``gap`` is therefore an UPPER bound of the true gap: errors make tailgating look *less* severe.

Timing: every track state carries its own acquisition time ``t`` (mean time of the object's
points; a frame is read out over 95.7 ms).  All vehicles are interpolated onto a common time
grid (``grid_dt_s``) before pairing, never mixing states of different instants.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

IST = timezone(timedelta(hours=5, minutes=30))


# --------------------------------------------------------------------- road model
@dataclass
class RoadModel:
    axis: np.ndarray
    lateral: np.ndarray
    origin: np.ndarray
    counting_line_s: float
    lanes: list = field(default_factory=list)
    zone: dict = field(default_factory=dict)
    labels: dict = field(default_factory=dict)

    @classmethod
    def from_dict(cls, d: dict) -> "RoadModel":
        ax = np.asarray(d["axis"], float)
        ax = ax / np.linalg.norm(ax)
        lat = np.asarray(d.get("lateral", [-ax[1], ax[0]]), float)
        lat = lat / np.linalg.norm(lat)
        lanes = []
        for ln in d.get("lanes") or []:
            lanes.append({"id": str(ln.get("id")), "direction": str(ln.get("direction")),
                          "d_min": float(ln["d_min"]), "d_max": float(ln["d_max"])})
        return cls(ax, lat, np.asarray(d.get("origin", [0.0, 0.0]), float),
                   float(d.get("counting_line_s", 0.0)), lanes,
                   dict(d.get("observation_zone") or {}), dict(d.get("direction_labels") or {}))

    @property
    def axis_angle(self) -> float:
        return math.atan2(self.axis[1], self.axis[0])

    def to_sd(self, x, y):
        dx = np.asarray(x, float) - self.origin[0]
        dy = np.asarray(y, float) - self.origin[1]
        return dx * self.axis[0] + dy * self.axis[1], dx * self.lateral[0] + dy * self.lateral[1]

    def to_xy(self, s, d):
        s, d = np.asarray(s, float), np.asarray(d, float)
        return (self.origin[0] + s * self.axis[0] + d * self.lateral[0],
                self.origin[1] + s * self.axis[1] + d * self.lateral[1])


def sigma_of(direction) -> int:
    return {"A": 1, "B": -1}.get(str(direction), 0)


# --------------------------------------------------------------------- time helpers
def make_wall_clock(frame_meta: pd.DataFrame | None):
    """Return f(t_sensor) -> UTC epoch seconds (linear interp/extrap on the frame table)."""
    if frame_meta is None or len(frame_meta) < 2:
        return lambda t: np.full_like(np.asarray(t, float), np.nan)
    m = frame_meta.sort_values("sensor_ts")
    a, b = np.polyfit(m["sensor_ts"].to_numpy(float), m["wall_ts"].to_numpy(float), 1)
    return lambda t: a * np.asarray(t, float) + b


def ist_str(wall_ts: float) -> str:
    if wall_ts is None or not np.isfinite(wall_ts):
        return ""
    return datetime.fromtimestamp(float(wall_ts), tz=IST).isoformat(timespec="milliseconds")


# --------------------------------------------------------------------- lanes
def assign_lane_rows(d: np.ndarray, direction: np.ndarray, lanes: list, margin: float) -> np.ndarray:
    """Lane id per row from lateral offset. Lanes of the row's direction are preferred; a row
    outside every lane but within ``margin`` of one of its direction goes to the nearest.
    Without a lane model each direction is a single lane '<dir>0'."""
    d = np.asarray(d, float)
    direction = np.asarray(direction).astype(str)
    out = np.array([f"{x}0" for x in direction], dtype=object)
    if not lanes:
        return out
    for i in range(len(d)):
        cand = [ln for ln in lanes if ln["direction"] == direction[i]] or lanes
        best, bestdist = None, np.inf
        for ln in cand:
            if ln["d_min"] <= d[i] <= ln["d_max"]:
                best, bestdist = ln["id"], 0.0
                break
            dist = min(abs(d[i] - ln["d_min"]), abs(d[i] - ln["d_max"]))
            if dist < bestdist:
                best, bestdist = ln["id"], dist
        out[i] = best if bestdist <= margin else "none"
    return out


def smooth_lanes(t: np.ndarray, lane: np.ndarray, min_dwell_s: float):
    """Remove lane flickers shorter than min_dwell_s; return (smoothed lanes, change list).
    A change is reported at the first state of the new (persistent) lane."""
    lane = np.asarray(lane, dtype=object).copy()
    t = np.asarray(t, float)
    n = len(lane)
    if n == 0:
        return lane, []
    dt0 = float(np.median(np.diff(t))) if n > 1 else 0.0
    starts = [0] + [i for i in range(1, n) if lane[i] != lane[i - 1]]
    runs = [[lane[s], s, e] for s, e in zip(starts, starts[1:] + [n])]

    def dur(r):
        return t[r[2] - 1] - t[r[1]] + dt0

    while len(runs) > 1:
        j = min(range(len(runs)), key=lambda i: dur(runs[i]))
        if dur(runs[j]) >= min_dwell_s:
            break
        if j == 0:
            nb = runs[1]
        elif j == len(runs) - 1:
            nb = runs[j - 1]
        else:
            nb = runs[j - 1] if dur(runs[j - 1]) >= dur(runs[j + 1]) else runs[j + 1]
        runs[j][0] = nb[0]
        merged = [runs[0]]
        for r in runs[1:]:
            if r[0] == merged[-1][0]:
                merged[-1][2] = r[2]
            else:
                merged.append(r)
        runs = merged
    out = np.empty(n, dtype=object)
    for r in runs:
        out[r[1]:r[2]] = r[0]
    changes = [{"t": float(t[runs[j][1]]), "from": runs[j - 1][0], "to": runs[j][0]}
               for j in range(1, len(runs)) if runs[j - 1][0] != "none" and runs[j][0] != "none"]
    return out, changes


# --------------------------------------------------------------------- per-vehicle states
def norm_category(category) -> str:
    c = str(category or "").strip().lower()
    for ch in "-/ ":
        c = c.replace(ch, "_")
    return c


def length_bounds_for(category, bounds: dict):
    c = norm_category(category)
    if c in bounds and c != "default":
        v = bounds[c]
        return float(v[0]), float(v[1]), c
    for key, v in bounds.items():
        if key != "default" and key in c:
            return float(v[0]), float(v[1]), key
    v = bounds.get("default", [2.0, 18.0])
    return float(v[0]), float(v[1]), "default"


def vehicle_states(states: pd.DataFrame, road: RoadModel, direction: dict, cfg: dict) -> pd.DataFrame:
    """Road-coordinate states for every track with a direction in cfg['directions']."""
    dirs = set(cfg.get("directions", ["A", "B"]))
    st = states[states["track_id"].map(lambda k: direction.get(k) in dirs)].copy()
    st = st.sort_values(["track_id", "t"]).reset_index(drop=True)
    if st.empty:
        return st
    st["direction"] = st["track_id"].map(direction)
    st["sigma"] = st["direction"].map(sigma_of).astype(float)
    s, d = road.to_sd(st["x"], st["y"])
    st["s"], st["d"] = s, d
    vs = st["vx"].to_numpy(float) * road.axis[0] + st["vy"].to_numpy(float) * road.axis[1]
    st["v_s"] = vs
    st["p"] = st["sigma"] * st["s"]
    st["v"] = st["sigma"] * st["v_s"]
    if "heading" in st and st["heading"].notna().any():
        dpsi = st["heading"].to_numpy(float) - road.axis_angle
        dpsi = np.where(np.isfinite(dpsi), dpsi, 0.0)
    else:
        dpsi = np.zeros(len(st))
    st["ext"] = st["l"].to_numpy(float) * np.abs(np.cos(dpsi)) + st["w"].to_numpy(float) * np.abs(np.sin(dpsi))
    st["observed"] = st["det_id"].fillna(-1).astype(int) >= 0 if "det_id" in st else True
    if "truncated" not in st:
        st["truncated"] = False
    st["truncated"] = st["truncated"].fillna(False).astype(bool)
    return st


def robust_lengths(st: pd.DataFrame, categories: dict, cfg: dict) -> pd.DataFrame:
    """Per-track length used for gap computation (classification-aware sanity bounds)."""
    pct = float(cfg.get("length_percentile", 80))
    nmin = int(cfg.get("length_min_obs", 3))
    bounds = cfg.get("length_bounds", {"default": [2.0, 18.0]})
    rows = []
    for tid, g in st.groupby("track_id"):
        good = g[g["observed"] & ~g["truncated"]]
        if len(good) < nmin:
            good = g[g["observed"]]
        cat = categories.get(tid, "")
        lo, hi, key = length_bounds_for(cat, bounds)
        if len(good) >= nmin:
            raw = float(np.percentile(good["ext"], pct))
            iqr = float(np.subtract(*np.percentile(good["ext"], [75, 25])))
            if raw < lo:
                used, src = lo, "raised_to_class_min"
            elif raw > hi:
                used, src = hi, "capped_to_class_max"
            else:
                used, src = raw, "measured"
        else:
            raw, iqr = np.nan, np.nan
            used, src = 0.5 * (lo + hi), "class_default"
        unc = max(0.3, iqr if np.isfinite(iqr) else 0.0, abs(used - raw) if np.isfinite(raw) else 0.5 * (hi - lo))
        rows.append({"track_id": tid, "category": cat, "bounds_key": key, "len_min": lo, "len_max": hi,
                     "length_raw_m": raw, "length_iqr_m": iqr, "length_m": used, "length_unc_m": unc,
                     "length_source": src, "n_len_obs": int(len(good))})
    return pd.DataFrame(rows)


def add_front_and_lanes(st: pd.DataFrame, lengths: pd.DataFrame, road: RoadModel, cfg: dict):
    """Adds L (robust length), front_p, rear_p_obs, lane_raw, lane. Returns (st, lane_changes)."""
    L = lengths.set_index("track_id")["length_m"]
    st = st.copy()
    st["L"] = st["track_id"].map(L).astype(float)
    if cfg.get("front_reference", "observed_edge") == "centre_plus_length":
        st["front_p"] = st["p"] + st["L"] / 2
    else:
        st["front_p"] = st["p"] + st["ext"] / 2
    st["rear_p_obs"] = st["p"] - st["ext"] / 2
    st["lane_raw"] = assign_lane_rows(st["d"].to_numpy(), st["direction"].to_numpy(), road.lanes,
                                      float(cfg.get("lane_margin_m", 1.0)))
    st["lane"] = st["lane_raw"]
    changes = []
    for tid, idx in st.groupby("track_id").groups.items():
        g = st.loc[idx]
        sm, ch = smooth_lanes(g["t"].to_numpy(), g["lane_raw"].to_numpy(), float(cfg.get("lane_change_min_s", 0.5)))
        st.loc[idx, "lane"] = sm
        for c in ch:
            changes.append({"track_id": tid, **c})
    return st, pd.DataFrame(changes, columns=["track_id", "t", "from", "to"])


# --------------------------------------------------------------------- common time grid
GRID_COLS = ["p", "front_p", "rear_p_obs", "v", "d", "x", "y", "ext", "w"]


def resample(st: pd.DataFrame, dt: float, max_gap: float) -> pd.DataFrame:
    """Interpolate every track to grid times k*dt (no extrapolation, no bridging of gaps > max_gap)."""
    out = []
    for tid, g in st.groupby("track_id", sort=False):
        t = g["t"].to_numpy(float)
        if len(t) < 2:
            continue
        k = np.arange(math.ceil(t[0] / dt - 1e-9), math.floor(t[-1] / dt + 1e-9) + 1)
        if len(k) == 0:
            continue
        tau = k * dt
        r = np.clip(np.searchsorted(t, tau, side="left"), 1, len(t) - 1)
        l_ = r - 1
        ok = (t[r] - t[l_]) <= max_gap + 1e-9
        if not ok.any():
            continue
        k, tau, r, l_ = k[ok], tau[ok], r[ok], l_[ok]
        span = np.maximum(t[r] - t[l_], 1e-9)
        a = np.clip((tau - t[l_]) / span, 0.0, 1.0)
        rec = {"track_id": tid, "k": k.astype(np.int64), "t": tau}
        for c in GRID_COLS:
            v = g[c].to_numpy(float)
            rec[c] = v[l_] + a * (v[r] - v[l_])
        obs = g["observed"].to_numpy(bool)
        trn = g["truncated"].to_numpy(bool)
        lanes = g["lane"].to_numpy(object)
        near = np.where(a < 0.5, l_, r)
        rec["observed"] = obs[l_] & obs[r]
        rec["truncated"] = trn[l_] | trn[r]
        rec["lane"] = lanes[near]
        rec["direction"] = g["direction"].iloc[0]
        rec["L"] = g["L"].iloc[0]
        out.append(pd.DataFrame(rec))
    if not out:
        return pd.DataFrame(columns=["track_id", "k", "t", *GRID_COLS, "observed", "truncated", "lane", "direction", "L"])
    return pd.concat(out, ignore_index=True)


def _angular_interval(x, y, ext, w, road: RoadModel):
    """Bearing interval (rad) of an axis-aligned (road-aligned) box seen from the sensor (origin)."""
    ux, uy = road.axis
    nx, ny = road.lateral
    angs = []
    for a in (-0.5, 0.5):
        for b in (-0.5, 0.5):
            cx = x + a * ext * ux + b * w * nx
            cy = y + a * ext * uy + b * w * ny
            angs.append(np.arctan2(cy, cx))
    angs = np.vstack(angs)
    return angs.min(0), angs.max(0)


def occlusion_overlap(xa, ya, exta, wa, xb, yb, extb, wb, road: RoadModel):
    """Fraction of box B's bearing interval covered by box A when A is nearer to the sensor."""
    a0, a1 = _angular_interval(xa, ya, exta, wa, road)
    b0, b1 = _angular_interval(xb, yb, extb, wb, road)
    inter = np.clip(np.minimum(a1, b1) - np.maximum(a0, b0), 0, None)
    frac = inter / np.maximum(b1 - b0, 1e-6)
    nearer = np.hypot(xa, ya) < np.hypot(xb, yb)
    return np.where(nearer, frac, 0.0)


# --------------------------------------------------------------------- simultaneous pairing
def pair_timeseries(grid: pd.DataFrame, road: RoadModel, cfg: dict, confirmed: set | None = None) -> pd.DataFrame:
    """Nearest vehicle ahead in the same direction and lane at every grid time."""
    if grid.empty:
        return pd.DataFrame()
    g = grid[grid["lane"] != "none"].sort_values(["direction", "lane", "k", "p"]).reset_index(drop=True)
    tol = float(cfg.get("same_lane_lateral_tol_m", np.inf))
    # nearest vehicle ahead (same direction, lane id, time) whose lateral offset is within tolerance;
    # laterally distant vehicles (parallel / side-by-side riders) are skipped, not paired.
    key = (g["direction"].astype(str) + "|" + g["lane"].astype(str) + "|" + g["k"].astype(str)).to_numpy()
    dd = g["d"].to_numpy(float)
    fi, li = [], []
    starts = np.r_[0, np.nonzero(key[1:] != key[:-1])[0] + 1, len(g)]
    for a0, a1 in zip(starts[:-1], starts[1:]):
        for i in range(a0, a1 - 1):
            for j in range(i + 1, a1):
                if abs(dd[j] - dd[i]) <= tol:
                    fi.append(i)
                    li.append(j)
                    break
    F = g.iloc[fi].reset_index(drop=True)
    Ld = g.iloc[li].reset_index(drop=True)
    ts = pd.DataFrame({
        "k": F["k"].astype(np.int64), "t": F["t"], "direction": F["direction"], "lane": F["lane"],
        "lead_id": Ld["track_id"].astype(np.int64), "follow_id": F["track_id"].astype(np.int64),
        "lead_p": Ld["p"], "follow_p": F["p"], "lead_front_p": Ld["front_p"], "follow_front_p": F["front_p"],
        "lead_v": Ld["v"], "follow_v": F["v"], "lead_len": Ld["L"].astype(float), "follow_len": F["L"].astype(float),
        "lead_d": Ld["d"], "follow_d": F["d"],
        "lead_observed": Ld["observed"].astype(bool), "follow_observed": F["observed"].astype(bool),
        "lead_truncated": Ld["truncated"].astype(bool), "follow_truncated": F["truncated"].astype(bool),
    })
    ts["lateral_offset_m"] = (Ld["d"] - F["d"]).abs().to_numpy(float)
    ts["f2f_m"] = ts["lead_front_p"] - ts["follow_front_p"]
    ts["space_headway_m"] = ts["f2f_m"]
    ts["gap_m"] = ts["f2f_m"] - ts["lead_len"]
    ts["gap_direct_m"] = Ld["rear_p_obs"] - F["front_p"]            # observed leader rear edge
    ts["gap_centre_m"] = (ts["lead_p"] - ts["follow_p"]) - 0.5 * (ts["lead_len"] + ts["follow_len"])
    ts["rel_speed_mps"] = ts["follow_v"] - ts["lead_v"]              # > 0: closing
    vmin = float(cfg.get("min_speed_for_timegap_mps", 1.0))
    fv = ts["follow_v"].to_numpy(float)
    ts["time_gap_s"] = np.where(fv >= vmin, ts["gap_m"] / np.maximum(fv, 1e-6), np.nan)
    ts["inst_headway_s"] = np.where(fv >= vmin, ts["f2f_m"] / np.maximum(fv, 1e-6), np.nan)
    clos = ts["rel_speed_mps"].to_numpy(float)
    ttc = np.where((clos > float(cfg.get("ttc_min_closing_mps", 0.5))) & (ts["gap_m"] > 0),
                   ts["gap_m"] / np.maximum(clos, 1e-6), np.nan)
    ttc[ttc > float(cfg.get("ttc_max_s", 30.0))] = np.nan
    reliable = ts["lead_observed"] & ts["follow_observed"] & ~ts["lead_truncated"] & ~ts["follow_truncated"]
    ts["ttc_s"] = np.where(reliable, ttc, np.nan)
    stag = float(cfg.get("stagger_lateral_min_m", 0.6))
    off = ts["lateral_offset_m"] > stag
    ts["configuration"] = np.where(ts["gap_m"] < 0, np.where(off, "side_by_side", "overlap"),
                                   np.where(off, "staggered", "in_line"))
    ts["traffic_state"] = "moving"
    occ_f = occlusion_overlap(Ld["x"].to_numpy(float), Ld["y"].to_numpy(float), Ld["ext"].to_numpy(float), Ld["w"].to_numpy(float),
                              F["x"].to_numpy(float), F["y"].to_numpy(float), F["ext"].to_numpy(float), F["w"].to_numpy(float), road)
    occ_l = occlusion_overlap(F["x"].to_numpy(float), F["y"].to_numpy(float), F["ext"].to_numpy(float), F["w"].to_numpy(float),
                              Ld["x"].to_numpy(float), Ld["y"].to_numpy(float), Ld["ext"].to_numpy(float), Ld["w"].to_numpy(float), road)
    ts["occ_follow_frac"] = occ_f
    ts["occ_lead_frac"] = occ_l
    if confirmed is not None:
        ts["both_confirmed"] = ts["lead_id"].isin(confirmed) & ts["follow_id"].isin(confirmed)
    else:
        ts["both_confirmed"] = True
    # continuity segments per (lead, follow)
    ts = ts.sort_values(["lead_id", "follow_id", "k"]).reset_index(drop=True)
    brk = int(cfg.get("pair_max_break_samples", 2))
    newseg = (ts["lead_id"].ne(ts["lead_id"].shift()) | ts["follow_id"].ne(ts["follow_id"].shift())
              | (ts["k"].diff() > brk))
    ts["segment"] = newseg.cumsum() - 1
    ts["pair_id"] = (ts["lead_id"].astype(str) + "-" + ts["follow_id"].astype(str) + "#"
                     + ts.groupby(["lead_id", "follow_id"])["segment"].transform(lambda s: s.rank(method="dense").astype(int)).astype(str))
    return ts


def in_zone(s, d, zone: dict | None) -> np.ndarray:
    s = np.asarray(s, float)
    if not zone or zone.get("s_min") is None or zone.get("s_max") is None:
        return np.zeros(s.shape, bool)
    m = (s >= float(zone["s_min"])) & (s <= float(zone["s_max"]))
    if zone.get("d_min") is not None and zone.get("d_max") is not None:
        d = np.asarray(d, float)
        m &= (d >= float(zone["d_min"])) & (d <= float(zone["d_max"]))
    return m


def tag_traffic_state(ts: pd.DataFrame, slow_mps: float, gate_zone: dict | None = None,
                      queued: dict | None = None) -> pd.DataFrame:
    """traffic_state per pair sample: gate_zone (either vehicle inside the gate zone) > queued
    (either vehicle slower than slow_mps, or inside an A5 queue interval) > moving."""
    if ts is None or ts.empty:
        return ts
    ts = ts.copy()
    sig = ts["direction"].map(sigma_of).to_numpy(float)
    gate = (in_zone(ts["lead_p"].to_numpy(float) * sig, ts["lead_d"], gate_zone)
            | in_zone(ts["follow_p"].to_numpy(float) * sig, ts["follow_d"], gate_zone))
    q = (np.minimum(ts["lead_v"].to_numpy(float), ts["follow_v"].to_numpy(float)) < slow_mps)
    if queued:
        tt = ts["t"].to_numpy(float)
        for col in ("lead_id", "follow_id"):
            ids = ts[col].to_numpy()
            for tid in set(ids) & set(queued):
                m = ids == tid
                for t0, t1 in queued[tid]:
                    q[m] |= (tt[m] >= t0) & (tt[m] <= t1)
    ts["traffic_state"] = np.where(gate, "gate_zone", np.where(q, "queued", "moving"))
    return ts


def lateral_skips(grid: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Immediate neighbours (next vehicle ahead in the same direction/lane at the same time) that were NOT
    paired because their lateral offset exceeds same_lane_lateral_tol_m (side-by-side / parallel riding).
    Reported separately so nothing is dropped silently."""
    cols = ["k", "t", "direction", "lane", "ahead_id", "behind_id", "lateral_offset_m", "ds_centre_m"]
    if grid is None or grid.empty:
        return pd.DataFrame(columns=cols)
    tol = float(cfg.get("same_lane_lateral_tol_m", np.inf))
    g = grid[grid["lane"] != "none"].sort_values(["direction", "lane", "k", "p"]).reset_index(drop=True)
    nxt = g.shift(-1)
    same = (nxt["direction"] == g["direction"]) & (nxt["lane"] == g["lane"]) & (nxt["k"] == g["k"])
    off = (nxt["d"] - g["d"]).abs()
    m = same & (off > tol)
    return pd.DataFrame({"k": g.loc[m, "k"].astype(np.int64), "t": g.loc[m, "t"], "direction": g.loc[m, "direction"],
                         "lane": g.loc[m, "lane"], "ahead_id": nxt.loc[m, "track_id"].astype(np.int64),
                         "behind_id": g.loc[m, "track_id"].astype(np.int64), "lateral_offset_m": off[m],
                         "ds_centre_m": (nxt.loc[m, "p"] - g.loc[m, "p"])}, columns=cols).reset_index(drop=True)


# --------------------------------------------------------------------- crossings / sequential pairs
def front_crossings(st: pd.DataFrame, line_s: float, max_gap: float) -> pd.DataFrame:
    """First time each track's FRONT reference point crosses the line s = line_s in its direction."""
    rows = []
    for tid, g in st.groupby("track_id", sort=False):
        sig = g["sigma"].iloc[0]
        p0 = sig * line_s
        fp = g["front_p"].to_numpy(float)
        t = g["t"].to_numpy(float)
        idx = np.nonzero((fp[:-1] < p0) & (fp[1:] >= p0))[0]
        if len(idx) == 0:
            continue
        i = idx[0]
        if t[i + 1] - t[i] > max_gap:
            continue
        a = (p0 - fp[i]) / max(fp[i + 1] - fp[i], 1e-9)
        lane = g["lane"].iloc[i if a < 0.5 else i + 1]
        v = g["v"].iloc[i] + a * (g["v"].iloc[i + 1] - g["v"].iloc[i])
        dcr = g["d"].iloc[i] + a * (g["d"].iloc[i + 1] - g["d"].iloc[i])
        rows.append({"track_id": tid, "direction": g["direction"].iloc[0], "lane": lane, "d_cross": float(dcr),
                     "t_cross": t[i] + a * (t[i + 1] - t[i]), "v_cross": float(v),
                     "L": float(g["L"].iloc[0]),
                     "observed_bracket": bool(g["observed"].iloc[i] and g["observed"].iloc[i + 1])})
    return pd.DataFrame(rows, columns=["track_id", "direction", "lane", "d_cross", "t_cross", "v_cross", "L",
                                       "observed_bracket"])


def sequential_pairs(cross: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Consecutive crossings (same direction and lane) of the reference line -> time headway.
    Gap/spacing estimates assume constant speed between the two crossings (labelled 'inferred')."""
    rows = []
    hmax = float(cfg.get("sequential_max_headway_s", 60.0))
    vmin = float(cfg.get("min_speed_for_timegap_mps", 1.0))
    tol = float(cfg.get("same_lane_lateral_tol_m", np.inf))
    skipped = []
    slow = float(cfg.get("slow_speed_mps", 2.0))
    gate_at_line = bool(cfg.get("_line_in_gate_zone", False))
    for (dr, ln), g in cross[cross["lane"] != "none"].groupby(["direction", "lane"]):
        g = g.sort_values("t_cross").reset_index(drop=True)
        for j in range(1, len(g)):
            F = g.iloc[j]
            L = None
            for i in range(j - 1, -1, -1):   # latest earlier crossing within the lateral tolerance
                if F["t_cross"] - g.iloc[i]["t_cross"] > hmax:
                    break
                if abs(F["d_cross"] - g.iloc[i]["d_cross"]) <= tol:
                    L = g.iloc[i]
                    break
            P = g.iloc[j - 1]
            if L is None or int(L["track_id"]) != int(P["track_id"]):
                if F["t_cross"] - P["t_cross"] <= hmax:
                    skipped.append({"direction": dr, "lane": ln, "ahead_id": int(P["track_id"]),
                                    "behind_id": int(F["track_id"]), "t_cross_ahead": P["t_cross"],
                                    "t_cross_behind": F["t_cross"], "headway_s": F["t_cross"] - P["t_cross"],
                                    "lateral_offset_m": abs(F["d_cross"] - P["d_cross"]),
                                    "reason": "lateral offset > same_lane_lateral_tol_m (side-by-side / parallel)"})
            if L is None:
                continue
            h = F["t_cross"] - L["t_cross"]
            vl, vf = L["v_cross"], F["v_cross"]
            tg = h - L["L"] / vl if vl >= vmin else np.nan
            state = "gate_zone" if gate_at_line else ("queued" if min(vl, vf) < slow else "moving")
            rows.append({"direction": dr, "lane": ln, "lead_id": int(L["track_id"]), "follow_id": int(F["track_id"]),
                         "t_cross_lead": L["t_cross"], "t_cross_follow": F["t_cross"], "headway_s": h,
                         "lead_v_cross": vl, "follow_v_cross": vf, "lead_len": L["L"],
                         "lateral_offset_m": abs(F["d_cross"] - L["d_cross"]),
                         "space_headway_inferred_m": vl * h,
                         "gap_inferred_m": vl * h - L["L"],
                         "time_gap_inferred_s": tg, "traffic_state": state,
                         "following": bool(vl * h - L["L"] > 0)})
    out = pd.DataFrame(rows, columns=["direction", "lane", "lead_id", "follow_id", "t_cross_lead", "t_cross_follow",
                                       "headway_s", "lead_v_cross", "follow_v_cross", "lead_len",
                                       "lateral_offset_m", "space_headway_inferred_m", "gap_inferred_m",
                                       "time_gap_inferred_s", "traffic_state", "following"])
    out.attrs["lateral_skipped"] = pd.DataFrame(skipped)
    return out


# --------------------------------------------------------------------- events
def _runs(mask: np.ndarray, k: np.ndarray, merge_samples: int):
    """Index runs [i0, i1] where mask is True; runs separated by <= merge_samples grid steps are merged."""
    idx = np.nonzero(mask)[0]
    if len(idx) == 0:
        return []
    runs = [[idx[0], idx[0]]]
    for i in idx[1:]:
        if k[i] - k[runs[-1][1]] <= merge_samples + 1:
            runs[-1][1] = i
        else:
            runs.append([i, i])
    return runs


def severity_of(tg: float, sev: dict) -> str:
    for name, ub in sorted(sev.items(), key=lambda kv: kv[1]):
        if tg < ub:
            return name
    return "none"


LEN_QUALITY = {"measured": 1.0, "raised_to_class_min": 0.7, "capped_to_class_max": 0.7, "class_default": 0.5}


def flag_events(ts: pd.DataFrame, ev: dict, dt: float, len_src: dict | None = None,
                gap_col: str = "gap_m", length_delta: float = 0.0) -> pd.DataFrame:
    """Sustained time-gap events on the simultaneous time series (never a single frame).

    ``length_delta`` (sensitivity only) is added to every leader length before thresholding."""
    cols = ["pair_id", "lead_id", "follow_id", "direction", "lane", "t_start", "t_end", "duration_s", "n_samples",
            "min_gap_m", "mean_gap_m", "min_time_gap_s", "median_time_gap_s", "mean_inst_headway_s",
            "mean_rel_speed_mps", "mean_follow_speed_mps", "min_ttc_s", "observed_frac", "occlusion_frac",
            "continuity", "lead_length_source", "confidence", "severity", "evidence", "configuration",
            "mean_lateral_offset_m", "reason"]
    if ts is None or ts.empty:
        return pd.DataFrame(columns=cols)
    thr = float(ev.get("time_gap_threshold_s", 1.0))
    dmin = float(ev.get("min_duration_s", 1.0))
    nmin = int(ev.get("min_samples", 8))
    obs_min = float(ev.get("min_observed_frac", 0.6))
    vmin = float(ev.get("min_follower_speed_mps", 5.0))
    merge = int(round(float(ev.get("merge_gap_s", 0.3)) / dt))
    occ_thr = float(ev.get("occlusion_overlap_frac", 0.3))
    len_src = len_src or {}
    out = []
    for pid, g in ts.groupby("pair_id", sort=False):
        g = g.sort_values("k")
        gap = g[gap_col].to_numpy(float) - length_delta
        fv = g["follow_v"].to_numpy(float)
        tg = np.where(fv > 0, gap / np.maximum(fv, 1e-6), np.nan)
        ok = np.isfinite(tg) & (tg < thr) & (fv >= vmin)
        if ev.get("require_both_confirmed", True):
            ok &= g["both_confirmed"].to_numpy(bool)
        if "traffic_state" in g:
            ok &= ~g["traffic_state"].isin(ev.get("exclude_traffic_states", ["queued", "gate_zone"])).to_numpy()
        if "configuration" in g:
            bad_cfg = ["side_by_side", "overlap"] + (["staggered"] if ev.get("staggered_policy") == "exclude" else [])
            ok &= ~g["configuration"].isin(bad_cfg).to_numpy()
        k = g["k"].to_numpy(np.int64)
        for i0, i1 in _runs(ok, k, merge):
            sl = slice(i0, i1 + 1)
            sub = g.iloc[sl]
            m = ok[sl]
            n = int(m.sum())
            dur = (k[i1] - k[i0] + 1) * dt
            if dur < dmin - 1e-9 or n < nmin:
                continue
            both_obs = (sub["lead_observed"] & sub["follow_observed"]).to_numpy()[m]
            obs_frac = float(both_obs.mean())
            if obs_frac < obs_min:
                continue
            occ = np.maximum(sub["occ_follow_frac"], sub["occ_lead_frac"]).to_numpy()[m]
            occ_frac = float((occ > occ_thr).mean())
            trunc = (sub["lead_truncated"] | sub["follow_truncated"]).to_numpy()[m]
            cont = n / float(k[i1] - k[i0] + 1)
            lsrc = len_src.get(int(sub["lead_id"].iloc[0]), "measured")
            stag_frac = float((sub["configuration"].to_numpy()[m] == "staggered").mean()) if "configuration" in sub else 0.0
            conf = (0.7 if stag_frac > 0.5 else 1.0) * obs_frac * (1 - 0.5 * occ_frac) * (1 - 0.5 * float(trunc.mean())) * cont * LEN_QUALITY.get(lsrc, 0.5)
            tgs, gaps = tg[sl][m], gap[sl][m]
            med_tg = float(np.median(tgs))
            sev = severity_of(med_tg, ev.get("severity", {"moderate": thr}))
            ttc = sub["ttc_s"].to_numpy(float)[m]
            mean_v = float(np.mean(fv[sl][m]))
            out.append({
                "pair_id": pid, "lead_id": int(sub["lead_id"].iloc[0]), "follow_id": int(sub["follow_id"].iloc[0]),
                "direction": sub["direction"].iloc[0], "lane": sub["lane"].iloc[0],
                "t_start": float(k[i0] * dt), "t_end": float(k[i1] * dt), "duration_s": dur, "n_samples": n,
                "min_gap_m": float(np.min(gaps)), "mean_gap_m": float(np.mean(gaps)),
                "min_time_gap_s": float(np.min(tgs)), "median_time_gap_s": med_tg,
                "mean_inst_headway_s": float(np.nanmean(sub["inst_headway_s"].to_numpy(float)[m])),
                "mean_rel_speed_mps": float(np.mean(sub["rel_speed_mps"].to_numpy(float)[m])),
                "mean_follow_speed_mps": mean_v,
                "min_ttc_s": float(np.nanmin(ttc)) if np.isfinite(ttc).any() else np.nan,
                "observed_frac": obs_frac, "occlusion_frac": occ_frac, "continuity": cont,
                "lead_length_source": lsrc, "confidence": round(float(np.clip(conf, 0, 1)), 3),
                "severity": sev, "evidence": "sustained_tracking",
                "configuration": "staggered" if stag_frac > 0.5 else "in_line",
                "mean_lateral_offset_m": float(np.mean(sub["lateral_offset_m"].to_numpy(float)[m])) if "lateral_offset_m" in sub else np.nan,
                "reason": (f"bumper time gap {med_tg:.2f} s (min {np.min(tgs):.2f}) < {thr:.2f} s sustained "
                           f"{dur:.1f} s at {mean_v * 3.6:.0f} km/h, moving (not queued/gate), both tracks confirmed"
                           + (", STAGGERED (lateral offset within lane tolerance)" if stag_frac > 0.5 else "")),
            })
    return pd.DataFrame(out, columns=cols)


def crossing_candidates(seq: pd.DataFrame, ev: dict, len_src: dict, sim_pairs: set) -> pd.DataFrame:
    """Candidate (unverified) events from crossing-based time gaps of pairs never seen together
    long enough. Confidence is capped: a single inferred value cannot show a sustained gap."""
    cols = ["lead_id", "follow_id", "direction", "lane", "t_start", "headway_s", "time_gap_inferred_s",
            "gap_inferred_m", "lead_v_cross", "follow_v_cross", "lead_length_source", "confidence",
            "severity", "evidence", "reason"]
    if seq is None or seq.empty or not ev.get("crossing_candidates", True):
        return pd.DataFrame(columns=cols)
    thr = float(ev.get("time_gap_threshold_s", 1.0))
    vmin = float(ev.get("min_follower_speed_mps", 5.0))
    cap = float(ev.get("crossing_candidate_max_confidence", 0.4))
    out = []
    for _, r in seq.iterrows():
        if (int(r["lead_id"]), int(r["follow_id"])) in sim_pairs:
            continue
        tg = r["time_gap_inferred_s"]
        if r.get("traffic_state", "moving") in ev.get("exclude_traffic_states", ["queued", "gate_zone"]):
            continue
        if not (np.isfinite(tg) and tg < thr and r["follow_v_cross"] >= vmin and r["lead_v_cross"] >= vmin):
            continue
        lsrc = len_src.get(int(r["lead_id"]), "measured")
        vr = min(r["lead_v_cross"], r["follow_v_cross"]) / max(r["lead_v_cross"], r["follow_v_cross"])
        conf = cap * LEN_QUALITY.get(lsrc, 0.5) * vr
        out.append({"lead_id": int(r["lead_id"]), "follow_id": int(r["follow_id"]), "direction": r["direction"],
                    "lane": r["lane"], "t_start": float(r["t_cross_lead"]), "headway_s": float(r["headway_s"]),
                    "time_gap_inferred_s": float(tg), "gap_inferred_m": float(r["gap_inferred_m"]),
                    "lead_v_cross": float(r["lead_v_cross"]), "follow_v_cross": float(r["follow_v_cross"]),
                    "lead_length_source": lsrc, "confidence": round(conf, 3),
                    "severity": severity_of(tg, ev.get("severity", {"moderate": thr})),
                    "evidence": "crossing_only_candidate",
                    "reason": (f"CANDIDATE: inferred time gap {tg:.2f} s < {thr:.2f} s at the reference line "
                               f"(headway {r['headway_s']:.2f} s; constant-speed assumption; vehicles not "
                               f"simultaneously tracked long enough to verify a sustained gap)")})
    return pd.DataFrame(out, columns=cols)


# --------------------------------------------------------------------- pair summary
def summarise_pairs(ts: pd.DataFrame, seq: pd.DataFrame, dt: float) -> pd.DataFrame:
    """One row per (lead, follow) pair seen simultaneously and/or as consecutive line crossings."""
    rows = {}
    if ts is not None and not ts.empty:
        for (lid, fid), g in ts.groupby(["lead_id", "follow_id"]):
            rows[(lid, fid)] = {
                "lead_id": lid, "follow_id": fid, "direction": g["direction"].iloc[0], "lane": g["lane"].mode().iloc[0],
                "simultaneous": True, "n_segments": int(g["pair_id"].nunique()), "n_samples": len(g),
                "sim_duration_s": len(g) * dt, "t_first": g["t"].min(), "t_last": g["t"].max(),
                "both_observed_frac": float((g["lead_observed"] & g["follow_observed"]).mean()),
                "median_f2f_m": g["f2f_m"].median(), "median_gap_m": g["gap_m"].median(), "min_gap_m": g["gap_m"].min(),
                "median_time_gap_s": g["time_gap_s"].median(), "min_time_gap_s": g["time_gap_s"].min(),
                "median_inst_headway_s": g["inst_headway_s"].median(),
                "median_rel_speed_mps": g["rel_speed_mps"].median(), "median_follow_speed_mps": g["follow_v"].median(),
                "traffic_state": g["traffic_state"].mode().iloc[0], "frac_moving": float((g["traffic_state"] == "moving").mean()),
                "configuration": g["configuration"].mode().iloc[0], "median_lateral_offset_m": g["lateral_offset_m"].median(),
                "min_ttc_s": g["ttc_s"].min(), "max_occlusion_frac": float(np.maximum(g["occ_follow_frac"], g["occ_lead_frac"]).max()),
                "lead_len_m": g["lead_len"].iloc[0], "follow_len_m": g["follow_len"].iloc[0],
            }
    if seq is not None and not seq.empty:
        for _, r in seq.iterrows():
            key = (int(r["lead_id"]), int(r["follow_id"]))
            d = rows.setdefault(key, {"lead_id": key[0], "follow_id": key[1], "direction": r["direction"],
                                      "lane": r["lane"], "simultaneous": False, "n_samples": 0, "sim_duration_s": 0.0,
                                      "lead_len_m": r["lead_len"]})
            d.update({"sequential": True, "headway_s": r["headway_s"], "t_cross_lead": r["t_cross_lead"],
                      "t_cross_follow": r["t_cross_follow"], "time_gap_inferred_s": r["time_gap_inferred_s"],
                      "gap_inferred_m": r["gap_inferred_m"], "lead_v_cross": r["lead_v_cross"],
                      "follow_v_cross": r["follow_v_cross"], "seq_traffic_state": r["traffic_state"],
                      "seq_lateral_offset_m": r["lateral_offset_m"]})
            if not d.get("simultaneous"):
                d["traffic_state"] = r["traffic_state"]
    df = pd.DataFrame(list(rows.values()))
    if df.empty:
        return df
    if "sequential" not in df:
        df["sequential"] = False
    df["sequential"] = df["sequential"].astype(object).where(df["sequential"].notna(), False).astype(bool)
    return df.sort_values(["direction", "lead_id", "follow_id"]).reset_index(drop=True)


def gap_jitter(ts: pd.DataFrame, win: int = 5) -> float:
    """Median over pair segments of the std of gap residuals about a rolling median (tracking noise)."""
    if ts is None or ts.empty:
        return float("nan")
    sds = []
    for _, g in ts.groupby("pair_id"):
        if len(g) < win + 2:
            continue
        x = g.sort_values("k")["gap_m"]
        sds.append(float((x - x.rolling(win, center=True, min_periods=1).median()).std()))
    return float(np.median(sds)) if sds else float("nan")
