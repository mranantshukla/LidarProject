"""Road model + direction classification (Phase 10, agent A5).

Everything is derived from the tracks themselves (no assumed road axis):

* axis      : dominant (axial) orientation of the net displacement vectors of moving, confirmed
              tracks (weighted doubled-angle mean = 1-D PCA of directions, sign-free).
* origin    : centroid of the observed positions of those tracks (s = 0, d = 0 there).
* s, d      : s = (p - origin) . axis, d = (p - origin) . lateral, lateral = [-uy, ux].
* lanes     : per direction, 1-D Gaussian mixture (BIC-selected k) of per-track median d.
* counting line / observation zone: chosen from the per-s-bin coverage of moving tracks.

Direction A = +axis, B = -axis.  The sign convention of the axis is fixed so that +axis has a
negative y component (moves toward the sensor's right, "left -> right" as seen from the sensor);
if the axis is (almost) parallel to x, +axis is chosen as +x (away from the sensor).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

DIRS = ("A", "B", "stationary", "uncertain")


# ------------------------------------------------------------------ helpers
def observed(states: pd.DataFrame) -> pd.DataFrame:
    """Rows backed by a real detection (not coasted predictions)."""
    if "det_id" in states.columns:
        return states[states["det_id"] >= 0]
    return states


def project(xy: np.ndarray, model: dict) -> tuple[np.ndarray, np.ndarray]:
    xy = np.asarray(xy, float).reshape(-1, 2)
    o = np.asarray(model["origin"], float)
    a = np.asarray(model["axis"], float)
    lat = np.asarray(model["lateral"], float)
    return (xy - o) @ a, (xy - o) @ lat


def sign_convention(u: np.ndarray, eps: float = 0.15) -> np.ndarray:
    u = np.asarray(u, float) / np.linalg.norm(u)
    if abs(u[1]) > eps:
        return u if u[1] < 0 else -u
    return u if u[0] >= 0 else -u


def describe_direction(u: np.ndarray) -> str:
    """Plain-words description of motion along unit vector u in the level frame
    (x forward from the sensor, y to the sensor's left)."""
    ux, uy = float(u[0]), float(u[1])
    lr = "left -> right as seen from the sensor (toward -y)" if uy < 0 else \
         "right -> left as seen from the sensor (toward +y)"
    fb = "moving away from the sensor (+x)" if ux > 0 else "approaching the sensor (-x)"
    ang = math.degrees(math.atan2(uy, ux))
    if abs(uy) >= abs(ux):
        main, sec = lr, fb
    else:
        main, sec = fb, lr
    return f"{main}, while {sec.split(' (')[0]}; heading {ang:+.0f} deg in level XY"


# --------------------------------------------------------------- per-track
def track_motion_table(states: pd.DataFrame, min_obs: int = 3) -> pd.DataFrame:
    """Per-track net displacement from observed states."""
    obs = observed(states).sort_values(["track_id", "t"])
    rows = []
    for tid, g in obs.groupby("track_id", sort=False):
        if len(g) < min_obs:
            continue
        x, y, t = g["x"].to_numpy(), g["y"].to_numpy(), g["t"].to_numpy()
        # robust ends: median of first/last 3 observations
        k = min(3, len(g) // 2 or 1)
        p0 = np.array([np.median(x[:k]), np.median(y[:k])])
        p1 = np.array([np.median(x[-k:]), np.median(y[-k:])])
        dx = p1 - p0
        rows.append(dict(track_id=tid, n_obs=len(g), t0=t[0], t1=t[-1], duration_s=t[-1] - t[0],
                         dx=dx[0], dy=dx[1], disp=float(np.hypot(*dx)),
                         path=float(np.hypot(np.diff(x), np.diff(y)).sum()),
                         xm=float(np.median(x)), ym=float(np.median(y))))
    return pd.DataFrame(rows)


def dominant_axis(dx: np.ndarray, dy: np.ndarray, w: np.ndarray | None = None) -> tuple[np.ndarray, float]:
    """Axial (sign-free) dominant direction via weighted doubled-angle mean.
    Returns (unit vector, concentration R in [0,1])."""
    th = np.arctan2(dy, dx)
    w = np.ones_like(th) if w is None else np.asarray(w, float)
    C, S = np.sum(w * np.cos(2 * th)), np.sum(w * np.sin(2 * th))
    R = float(np.hypot(C, S) / max(w.sum(), 1e-12))
    phi = 0.5 * math.atan2(S, C)
    return np.array([math.cos(phi), math.sin(phi)]), R


def fit_lanes_1d(d: np.ndarray, max_k: int = 3, min_sep: float = 2.0, seed: int = 0) -> list[dict]:
    """Cluster lateral offsets into lanes (GMM, BIC). Returns sorted list of
    {mean, sd, n, d_min, d_max}; adjacent component boundaries at the midpoints."""
    from sklearn.mixture import GaussianMixture
    d = np.asarray(d, float)
    d = d[np.isfinite(d)]
    if len(d) == 0:
        return []
    best = None
    for k in range(1, max_k + 1):
        if len(d) < 3 * k:
            break
        g = GaussianMixture(k, random_state=seed, n_init=3).fit(d[:, None])
        mu = np.sort(g.means_.ravel())
        if k > 1 and np.min(np.diff(mu)) < min_sep:   # lanes must be physically separate
            continue
        bic = g.bic(d[:, None])
        if best is None or bic < best[0]:
            best = (bic, g)
    if best is None:
        mu, sd = np.array([np.median(d)]), np.array([max(np.std(d), 0.3)])
        lab = np.zeros(len(d), int)
    else:
        g = best[1]
        order = np.argsort(g.means_.ravel())
        mu = g.means_.ravel()[order]
        sd = np.sqrt(g.covariances_.reshape(-1))[order]
        lab = np.argsort(order)[g.predict(d[:, None])]
    lanes = []
    for i in range(len(mu)):
        lo = d.min() - 0.5 if i == 0 else 0.5 * (mu[i - 1] + mu[i])
        hi = d.max() + 0.5 if i == len(mu) - 1 else 0.5 * (mu[i] + mu[i + 1])
        lanes.append(dict(mean=float(mu[i]), sd=float(sd[i]), n=int((lab == i).sum()),
                          d_min=float(lo), d_max=float(hi)))
    return lanes


def coverage_profile(states: pd.DataFrame, model: dict, track_ids, bin_m: float = 1.0,
                     max_gap_s: float = 0.35):
    """Number of distinct (moving) tracks whose consecutive observed positions bracket each
    s-bin centre with a time gap <= max_gap_s (i.e. a crossing there would be observed)."""
    obs = observed(states)
    obs = obs[obs["track_id"].isin(set(track_ids))].sort_values(["track_id", "t"])
    s, _ = project(obs[["x", "y"]].to_numpy(), model)
    if len(s) == 0:
        return np.array([]), np.array([])
    edges = np.arange(np.floor(s.min()), np.ceil(s.max()) + bin_m, bin_m)
    centers = 0.5 * (edges[:-1] + edges[1:])
    cnt = np.zeros(len(centers), int)
    tid, t = obs["track_id"].to_numpy(), obs["t"].to_numpy()
    for k in np.unique(tid):
        m = tid == k
        ss, tt = s[m], t[m]
        cov = np.zeros(len(centers), bool)
        for i in range(len(ss) - 1):
            if tt[i + 1] - tt[i] <= max_gap_s:
                lo, hi = sorted((ss[i], ss[i + 1]))
                cov |= (centers >= lo) & (centers <= hi)
        cnt += cov
    return centers, cnt


def dwell_profile(states: pd.DataFrame, model: dict, track_ids, centers: np.ndarray, cnt: np.ndarray,
                  bin_m: float = 1.0) -> np.ndarray:
    """Observed samples per covering track in each s-bin, normalised by its median over well-covered
    bins. Values >> 1 mean box centres 'stall' there (typically an occlusion shadow: the visible part
    shrinks, the centre lags, then jumps) — a bad place for a counting line."""
    obs = observed(states)
    obs = obs[obs["track_id"].isin(set(track_ids))]
    s, _ = project(obs[["x", "y"]].to_numpy(), model)
    edges = np.concatenate([centers - bin_m / 2, [centers[-1] + bin_m / 2]])
    n = np.histogram(s, edges)[0].astype(float)
    r = n / np.maximum(cnt, 1)
    good = cnt >= 0.5 * cnt.max()
    return r / max(np.median(r[good]), 1e-9)


def choose_counting_line(centers: np.ndarray, cnt: np.ndarray, frac_line: float = 0.9,
                         frac_zone: float = 0.5, smooth: int = 3, exclude: np.ndarray | None = None):
    """s0 = centre of the longest contiguous high-coverage run (>= frac_line*max, bins in `exclude`
    removed) within the high-coverage region around the max-coverage bin; zone = contiguous region
    with >= frac_zone*max around the peak."""
    if len(cnt) == 0:
        raise ValueError("no coverage data")
    c = np.convolve(cnt, np.ones(smooth) / smooth, mode="same") if smooth > 1 else cnt.astype(float)
    i = int(np.argmax(c))

    def region(fr):
        th = fr * c[i]
        lo = i
        while lo > 0 and c[lo - 1] >= th:
            lo -= 1
        hi = i
        while hi < len(c) - 1 and c[hi + 1] >= th:
            hi += 1
        return lo, hi
    lo, hi = region(frac_line)
    if exclude is not None and exclude[lo:hi + 1].any():
        runs, cur = [], None
        for k in range(lo, hi + 1):
            if not exclude[k]:
                cur = [k, k] if cur is None else [cur[0], k]
            else:
                if cur:
                    runs.append(cur)
                cur = None
        if cur:
            runs.append(cur)
        if runs:
            lo, hi = max(runs, key=lambda r: r[1] - r[0])
    s0 = float(0.5 * (centers[lo] + centers[hi]))
    zlo, zhi = region(frac_zone)
    half = 0.5 * (centers[1] - centers[0]) if len(centers) > 1 else 0.5
    return s0, (float(centers[zlo] - half), float(centers[zhi] + half)), c


# ----------------------------------------------------------- road model fit
def fit_road_model(states: pd.DataFrame, summary: pd.DataFrame | None, cfg: dict) -> tuple[dict, dict]:
    """Fit the road model. Returns (model dict per contract, diagnostics dict)."""
    rc = cfg.get("road", cfg)
    mt = track_motion_table(states, rc.get("min_obs", 3))
    if summary is not None and "confirmed" in summary.columns:
        conf = set(summary.loc[summary["confirmed"].astype(bool), "track_id"])
        mt = mt[mt["track_id"].isin(conf)]
    moving = mt[(mt["disp"] >= rc.get("axis_min_disp_m", 8.0)) &
                (mt["duration_s"] >= rc.get("axis_min_duration_s", 0.8))].copy()
    if len(moving) < rc.get("axis_min_tracks", 3):
        raise ValueError(f"only {len(moving)} moving tracks — cannot derive a road axis")
    u, R = dominant_axis(moving["dx"].to_numpy(), moving["dy"].to_numpy(), moving["disp"].to_numpy())
    u = sign_convention(u)
    # keep only tracks aligned with the axis to refine (reject crossing/turning)
    cosang = np.abs(moving["dx"] * u[0] + moving["dy"] * u[1]) / moving["disp"]
    aligned = moving[cosang >= math.cos(math.radians(rc.get("axis_align_deg", 30)))]
    if len(aligned) >= 3:
        u2, R = dominant_axis(aligned["dx"].to_numpy(), aligned["dy"].to_numpy(), aligned["disp"].to_numpy())
        u = sign_convention(u2)
    lat = np.array([-u[1], u[0]])
    obs = observed(states)
    obs_al = obs[obs["track_id"].isin(set(aligned["track_id"]))]
    origin = obs_al[["x", "y"]].to_numpy().mean(0)
    model = {"axis": [float(u[0]), float(u[1])], "lateral": [float(lat[0]), float(lat[1])],
             "origin": [float(origin[0]), float(origin[1])]}
    # per-track direction sign and lateral offset
    sgn = np.sign(aligned["dx"] * u[0] + aligned["dy"] * u[1]).to_numpy()
    dmed = {}
    for tid, g in obs_al.groupby("track_id"):
        _, d = project(g[["x", "y"]].to_numpy(), model)
        dmed[tid] = float(np.median(d))
    aligned = aligned.assign(sign=sgn, d_med=aligned["track_id"].map(dmed))
    lanes, lane_diag = [], {}
    for dname, sv in (("A", 1), ("B", -1)):
        dd = aligned.loc[aligned["sign"] == sv, "d_med"].to_numpy()
        L = fit_lanes_1d(dd, rc.get("lanes_max_per_direction", 3), rc.get("lane_min_sep_m", 2.2))
        lane_diag[dname] = {"n_tracks": int(len(dd)), "d_values": dd.tolist(), "components": L}
        for k, l in enumerate(L):
            lanes.append({"id": f"{dname}{k + 1}", "direction": dname, "d_min": l["d_min"],
                          "d_max": l["d_max"], "d_center": l["mean"], "d_sd": l["sd"], "n_tracks": l["n"]})
    # resolve overlaps between the two directions' outer bounds (split at midpoint)
    lanes = _split_overlaps(lanes)
    centers, cnt = coverage_profile(states, model, aligned["track_id"], rc.get("coverage_bin_m", 1.0),
                                    rc.get("coverage_max_gap_s", 0.35))
    dwell = dwell_profile(states, model, aligned["track_id"], centers, cnt, rc.get("coverage_bin_m", 1.0))
    bad = dwell > rc.get("dwell_ratio_max", 1.4)
    margin = int(rc.get("dwell_margin_bins", 1))
    excl = bad.copy()
    for k in np.flatnonzero(bad):
        excl[max(0, k - margin):k + margin + 1] = True
    s0, (zs0, zs1), csm = choose_counting_line(centers, cnt, rc.get("line_cov_frac", 0.9),
                                               rc.get("zone_cov_frac", 0.5), exclude=excl)
    d_all = [l["d_min"] for l in lanes] + [l["d_max"] for l in lanes]
    model.update({
        "counting_line_s": s0,
        "lanes": lanes,
        "direction_labels": {"A": "A: " + describe_direction(u), "B": "B: " + describe_direction(-u)},
        "observation_zone": {"s_min": zs0, "s_max": zs1,
                             "d_min": float(min(d_all)) if d_all else -10.0,
                             "d_max": float(max(d_all)) if d_all else 10.0},
        "counting_line_xy": [list(map(float, origin + s0 * u + dv * lat))
                             for dv in ((min(d_all), max(d_all)) if d_all else (-10, 10))],
        "axis_heading_deg": float(math.degrees(math.atan2(u[1], u[0]))),
        "axis_concentration_R": R,
        "n_tracks_used": int(len(aligned)),
        "counting_line_excluded_s": [float(c) for c in centers[bad]],
        "method": "weighted doubled-angle mean of net displacement of moving confirmed tracks; "
                  "GMM/BIC lanes on per-track median lateral offset; counting line at centre of "
                  "max-coverage s region",
    })
    diag = {"motion": mt, "moving": moving, "aligned": aligned, "lanes": lane_diag,
            "coverage": (centers, cnt, csm), "dwell": dwell, "dwell_excluded": excl}
    return model, diag


def _split_overlaps(lanes):
    lanes = sorted(lanes, key=lambda l: l["d_center"])
    for a, b in zip(lanes[:-1], lanes[1:]):
        if a["d_max"] > b["d_min"]:
            m = 0.5 * (a["d_center"] + b["d_center"])
            a["d_max"], b["d_min"] = m, m
    return lanes


def lane_of(d: float, direction: str, model: dict) -> str | None:
    best, bd = None, 1e9
    for l in model["lanes"]:
        if l["direction"] != direction:
            continue
        if l["d_min"] <= d <= l["d_max"]:
            return l["id"]
        dist = min(abs(d - l["d_min"]), abs(d - l["d_max"]))
        if dist < bd:
            best, bd = l["id"], dist
    return best if bd <= 1.5 else None


# ------------------------------------------------------ direction per track
@dataclass
class DirParams:
    min_obs: int = 3
    min_consecutive: int = 2
    min_disp_m: float = 3.0
    min_duration_s: float = 0.3
    stationary_disp_m: float = 1.5
    stationary_speed_mps: float = 0.8
    consistency_min: float = 0.7
    reversal_m: float = 2.0
    max_lateral_ratio: float = 0.7
    smooth_win: int = 3


def classify_track(g: pd.DataFrame, model: dict, p: DirParams, zone: dict | None = None) -> dict:
    """Direction of one track (g = its states). Uses only observed states."""
    g = observed(g).sort_values("t")
    out = {"track_id": g["track_id"].iloc[0] if len(g) else None, "n_obs": len(g)}
    if len(g) < max(p.min_obs, 2):
        return {**out, "direction": "uncertain", "reason": "too few observations"}
    fr = g["frame"].to_numpy() if "frame" in g.columns else np.arange(len(g))
    run = _max_consecutive(fr)
    s, d = project(g[["x", "y"]].to_numpy(), model)
    if p.smooth_win > 1 and len(s) >= p.smooth_win:
        s = pd.Series(s).rolling(p.smooth_win, center=True, min_periods=1).median().to_numpy()
    t = g["t"].to_numpy()
    ds_net = s[-1] - s[0]
    dd_net = float(np.median(d[-3:]) - np.median(d[:3]))
    dur = t[-1] - t[0]
    steps = np.diff(s)
    mv = np.abs(steps) > 0.05
    consist = float(np.mean(np.sign(steps[mv]) == np.sign(ds_net))) if mv.any() and ds_net != 0 else 0.0
    # reversal: largest retrace against the net direction
    sd = s * np.sign(ds_net) if ds_net != 0 else s
    retrace = float(np.max(np.maximum.accumulate(sd) - sd)) if len(sd) else 0.0
    med_speed = float(np.median(g["speed"])) if "speed" in g.columns else abs(ds_net) / max(dur, 1e-6)
    out.update(s_first=float(s[0]), s_last=float(s[-1]), ds_net=float(ds_net), dd_net=dd_net,
               duration_s=float(dur), consistency=consist, retrace_m=retrace, max_consecutive=run,
               median_speed=med_speed, d_median=float(np.median(d)))
    if zone is not None:
        out["partial_entry"] = bool(s.min() > zone["s_min"] + 2.0 or s.max() < zone["s_max"] - 2.0)
    if run < p.min_consecutive:
        return {**out, "direction": "uncertain", "reason": "no consecutive valid positions"}
    if abs(ds_net) < p.stationary_disp_m and med_speed < p.stationary_speed_mps \
            and float(np.ptp(s)) < 2 * p.stationary_disp_m:
        return {**out, "direction": "stationary", "reason": "net displacement and speed below thresholds"}
    if dur < p.min_duration_s:
        return {**out, "direction": "uncertain", "reason": "duration too short"}
    if abs(ds_net) < p.min_disp_m:
        return {**out, "direction": "uncertain", "reason": "displacement along axis too small"}
    if abs(dd_net) > p.max_lateral_ratio * abs(ds_net):
        return {**out, "direction": "uncertain", "reason": "motion not along road axis"}
    if retrace > p.reversal_m:
        return {**out, "direction": "uncertain", "reason": f"reversal of {retrace:.1f} m"}
    if consist < p.consistency_min:
        return {**out, "direction": "uncertain", "reason": f"inconsistent motion ({consist:.2f})"}
    dname = "A" if ds_net > 0 else "B"
    return {**out, "direction": dname, "reason": "ok", "lane": lane_of(float(np.median(d)), dname, model)}


def _max_consecutive(fr: np.ndarray) -> int:
    if len(fr) == 0:
        return 0
    best = cur = 1
    for a, b in zip(fr[:-1], fr[1:]):
        cur = cur + 1 if b - a == 1 else 1
        best = max(best, cur)
    return best


def classify_directions(states: pd.DataFrame, model: dict, p: DirParams) -> pd.DataFrame:
    rows = [classify_track(g, model, p, model.get("observation_zone"))
            for _, g in states.groupby("track_id", sort=True)]
    df = pd.DataFrame(rows)
    if "lane" not in df.columns:
        df["lane"] = None
    return df


# ------------------------------------------------------------ zones / entry-exit
def build_zones(model: dict, site: dict | None) -> dict:
    """Zones in road coordinates with provenance. Numeric site-config values override data values."""
    z = model["observation_zone"]
    s0 = model["counting_line_s"]
    sz = ((site or {}).get("zones") or {})

    def ov(name, data_val):
        v = sz.get(name, "auto")
        if isinstance(v, dict) and all(isinstance(v.get(k), (int, float)) for k in ("s_min", "s_max")):
            return {**{k: v.get(k) for k in ("s_min", "s_max", "d_min", "d_max")}, "source": "manual"}
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return {"s": float(v), "source": "manual"}
        return data_val
    lanes = {d: [l for l in model["lanes"] if l["direction"] == d] for d in "AB"}

    def drange(d):
        ls = lanes[d]
        return (min(l["d_min"] for l in ls), max(l["d_max"] for l in ls)) if ls else (z["d_min"], z["d_max"])
    zones = {
        "observation": ov("observation", {**z, "source": "data",
                                          "method": "contiguous s-range with >= zone_cov_frac of peak track coverage"}),
        "counting_line_s": ov("counting_line_s", {"s": s0, "source": "data",
                                                   "method": "centre of max-coverage plateau, dwell-anomaly bins excluded"}),
        "approach_A": ov("approach_A", {"s_min": z["s_min"], "s_max": s0, "d_min": drange("A")[0],
                                        "d_max": drange("A")[1], "source": "data",
                                        "method": "observation zone upstream of the counting line for A (+s travel)"}),
        "approach_B": ov("approach_B", {"s_min": s0, "s_max": z["s_max"], "d_min": drange("B")[0],
                                        "d_max": drange("B")[1], "source": "data",
                                        "method": "observation zone upstream of the counting line for B (-s travel)"}),
    }
    g = sz.get("gate") or {}
    if all(isinstance(g.get(k), (int, float)) for k in ("s_min", "s_max")):
        zones["gate"] = {k: g.get(k) for k in ("s_min", "s_max", "d_min", "d_max")} | {"source": "manual"}
    else:
        zones["gate"] = {"s_min": None, "s_max": None, "d_min": None, "d_max": None, "source": "unavailable"}
    return zones


def entry_exit_mapping(gate_side: str | None, source: str, evidence: list[str]) -> dict:
    """Moving TOWARD the gate = EXIT, AWAY from the gate = ENTRY (user-confirmed rule).
    A = +s travel: if the gate is at the +s end, A moves toward it -> A = exit, B = entry."""
    if gate_side in ("+s", "-s"):
        entry = "B" if gate_side == "+s" else "A"
        return {"entry_direction": entry, "exit_direction": "A" if entry == "B" else "B", "gate_side": gate_side,
                "status": "confirmed", "source": source, "evidence": evidence,
                "rule": "toward the gate = EXIT, away from the gate = ENTRY"}
    return {"entry_direction": None, "exit_direction": None, "gate_side": None, "status": "unconfirmed",
            "source": "unavailable", "evidence": evidence,
            "rule": "toward the gate = EXIT, away from the gate = ENTRY"}


def direction_display(model: dict, d: str) -> str:
    ee = model.get("entry_exit") or {}
    if ee.get("status") == "confirmed":
        return f"Direction {d} ({'ENTRY' if ee['entry_direction'] == d else 'EXIT'})"
    return f"Direction {d} (entry/exit mapping unconfirmed)"


# ------------------------------------------------------------------ gate evidence
def static_span_profile(xyz_level: np.ndarray, model: dict, s_edges: np.ndarray, d_lo: float, d_hi: float,
                        z_min: float = 0.3, z_max: float = 3.0, d_bin: float = 0.5) -> np.ndarray:
    """For each s-bin: fraction of the carriageway width [d_lo, d_hi] (in d_bin cells) containing static
    background points at barrier/structure height. A gate structure across the road gives ~1."""
    s, d = project(xyz_level[:, :2], model)
    z = xyz_level[:, 2]
    m = (z > z_min) & (z < z_max) & (d >= d_lo) & (d <= d_hi)
    d_edges = np.arange(d_lo, d_hi + d_bin, d_bin)
    H = np.histogram2d(s[m], d[m], [s_edges, d_edges])[0]
    return (H > 0).mean(axis=1)


def traversal_speeds(states: pd.DataFrame, model: dict, dirs: pd.DataFrame, seg_edges, max_gap_s=0.5):
    """Median speed over consecutive s-segments from interpolated crossing times (robust to box-centre
    stall/jump artefacts) per direction. Returns DataFrame(direction, s_a, s_b, median_mps, n)."""
    from .counting import find_crossing
    obs = observed(states).merge(dirs[dirs.direction.isin(["A", "B"])][["track_id", "direction"]], on="track_id")
    s_all, _ = project(obs[["x", "y"]].to_numpy(), model)
    obs = obs.assign(s=s_all).sort_values(["track_id", "t"])
    rows = []
    for dn, sg in (("A", 1), ("B", -1)):
        acc = {k: [] for k in range(len(seg_edges) - 1)}
        for _, g in obs[obs.direction == dn].groupby("track_id"):
            t, s = g.t.to_numpy(), g.s.to_numpy()
            tc = []
            for e in seg_edges:
                x = find_crossing(t, s, e, sg, max_gap_s)
                tc.append(x[0] if x else np.nan)
            for k in range(len(seg_edges) - 1):
                dt = (tc[k + 1] - tc[k]) * sg
                if np.isfinite(dt) and dt > 0:
                    acc[k].append((seg_edges[k + 1] - seg_edges[k]) / dt)
        for k, v in acc.items():
            rows.append(dict(direction=dn, s_a=seg_edges[k], s_b=seg_edges[k + 1],
                             median_mps=float(np.median(v)) if v else np.nan, n=len(v)))
    return pd.DataFrame(rows)


def stop_locations(states: pd.DataFrame, model: dict, dirs: pd.DataFrame, win_s: float = 1.0,
                   v_stop: float = 0.5) -> pd.DataFrame:
    """Per A/B track: minimum windowed (+-win_s) displacement speed and where it occurs."""
    obs = observed(states).merge(dirs[dirs.direction.isin(["A", "B"])][["track_id", "direction"]], on="track_id")
    s_all, _ = project(obs[["x", "y"]].to_numpy(), model)
    obs = obs.assign(s=s_all).sort_values(["track_id", "t"])
    rows = []
    for tid, g in obs.groupby("track_id"):
        t, s = g.t.to_numpy(), g.s.to_numpy()
        best = (np.inf, np.nan)
        for i in range(len(t)):
            j0, j1 = np.searchsorted(t, t[i] - win_s), np.searchsorted(t, t[i] + win_s, "right") - 1
            if t[j1] - t[j0] >= win_s:
                v = abs(s[j1] - s[j0]) / (t[j1] - t[j0])
                if v < best[0]:
                    best = (v, s[i])
        rows.append(dict(track_id=tid, direction=g.direction.iloc[0], v_min=best[0], s_at_min=best[1],
                         stopped=bool(best[0] < v_stop)))
    return pd.DataFrame(rows)


def infer_gate(span: np.ndarray, s_centers: np.ndarray, stops: pd.DataFrame, trav: pd.DataFrame, zone: dict,
               span_min: float = 0.6, stop_frac_min: float = 0.3, cluster_m: float = 5.0):
    """Decide whether the data show a gate. Returns (gate_zone or None, gate_side or None, evidence list)."""
    ev = []
    inz = (s_centers >= zone["s_min"]) & (s_centers <= zone["s_max"])
    span_hit = inz & (span >= span_min)
    ev.append(f"static structure spanning >= {span_min:.0%} of the carriageway width: "
              + (f"at s = {s_centers[span_hit].round(1).tolist()}" if span_hit.any() else
                 f"none (max span {span[inz].max():.0%} at s = {s_centers[inz][np.argmax(span[inz])]:.1f})"))
    n = len(stops)
    st = stops[stops.stopped]
    ev.append(f"{len(st)} of {n} directional tracks stop (windowed speed < 0.5 m/s)"
              + (f" at s = {np.round(st.s_at_min.to_numpy(float), 1).tolist()}" if 0 < len(st) <= 15 else ""))
    cluster = None
    if len(st) >= max(3, stop_frac_min * n):
        h, e = np.histogram(st.s_at_min, np.arange(zone["s_min"], zone["s_max"] + cluster_m, cluster_m))
        k = int(np.argmax(h))
        if h[k] >= stop_frac_min * n:
            cluster = (e[k], e[k + 1])
    for dn in ("A", "B"):
        tr = trav[trav.direction == dn].dropna()
        if len(tr):
            ev.append(f"traversal speed {dn} along s: " + ", ".join(
                f"[{a:.0f},{b:.0f}]={v:.1f}" for a, b, v in zip(tr.s_a, tr.s_b, tr.median_mps)) + " m/s")
    gate, side = None, None
    if span_hit.any() or cluster:
        if span_hit.any():
            ss = s_centers[span_hit]
            gate = {"s_min": float(ss.min() - 1), "s_max": float(ss.max() + 1)}
        else:
            gate = {"s_min": float(cluster[0]), "s_max": float(cluster[1])}
        mid = 0.5 * (gate["s_min"] + gate["s_max"])
        L = zone["s_max"] - zone["s_min"]
        if mid > zone["s_max"] - 0.3 * L:
            side = "+s"
        elif mid < zone["s_min"] + 0.3 * L:
            side = "-s"
        ev.append(f"gate candidate s in [{gate['s_min']:.1f}, {gate['s_max']:.1f}]; side "
                  + (side or "undetermined (candidate is mid-segment, not at one end)"))
    else:
        ev.append("no gate evidence: no static structure across the road and no consistent stopping location")
    return gate, side, ev
