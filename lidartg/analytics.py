"""Traffic analytics on top of tracks, road model and crossing events (Phase 13, A5)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import road


def in_zone(s, d, zone) -> np.ndarray:
    return (s >= zone["s_min"]) & (s <= zone["s_max"]) & (d >= zone["d_min"]) & (d <= zone["d_max"])


def zone_states(states: pd.DataFrame, model: dict, dirs: pd.DataFrame) -> pd.DataFrame:
    """Observed states of A/B tracks with (s, d, v_s) and in-zone flag."""
    keep = dirs[dirs["direction"].isin(["A", "B"])][["track_id", "direction", "lane"]]
    st = road.observed(states).merge(keep, on="track_id")
    s, d = road.project(st[["x", "y"]].to_numpy(), model)
    ax = np.asarray(model["axis"])
    st = st.assign(s=s, d=d, v_s=st["vx"] * ax[0] + st["vy"] * ax[1])
    st["in_zone"] = in_zone(s, d, model["observation_zone"])
    return st


def volume_over_time(ev: pd.DataFrame, t_start: float, t_end: float, bin_s: float) -> pd.DataFrame:
    edges = np.arange(t_start, t_end + bin_s, bin_s)
    out = pd.DataFrame({"bin_start_t": edges[:-1], "bin_end_t": edges[1:]})
    for dname in ("A", "B"):
        tc = ev.loc[ev["direction"] == dname, "t_cross"].to_numpy() if len(ev) else np.array([])
        out[f"count_{dname}"] = np.histogram(tc, edges)[0]
    out["count_total"] = out["count_A"] + out["count_B"]
    out["bin_len_s"] = np.minimum(out["bin_end_t"], t_end) - out["bin_start_t"]
    out["flow_veh_per_h"] = out["count_total"] / out["bin_len_s"] * 3600
    return out


def track_zone_speeds(zs: pd.DataFrame, min_obs: int = 3, vmax: float = 40.0) -> pd.DataFrame:
    rows = []
    for tid, g in zs[zs["in_zone"]].groupby("track_id"):
        v = g["v_s"].abs().to_numpy()
        # independent speed estimate from net displacement in zone (filter-independent)
        g = g.sort_values("t")
        dt = g["t"].iloc[-1] - g["t"].iloc[0]
        v_disp = abs(g["s"].iloc[-1] - g["s"].iloc[0]) / dt if dt > 0 else np.nan
        n = len(g)
        rel = "ok" if n >= min_obs and dt >= 0.5 and np.isfinite(v_disp) and \
            abs(np.median(v) - v_disp) <= max(1.5, 0.2 * v_disp) else "low"
        rows.append(dict(track_id=tid, direction=g["direction"].iloc[0], lane=g["lane"].iloc[0],
                         n_obs_zone=n, zone_time_s=dt, speed_filter_med=float(np.median(v)),
                         speed_filter_iqr=float(np.subtract(*np.percentile(v, [75, 25]))),
                         speed_disp=v_disp, reliability=rel,
                         plausible=bool(np.median(v) <= vmax)))
    return pd.DataFrame(rows)


def density_per_frame(zs: pd.DataFrame, zone: dict, frames: np.ndarray | None = None) -> pd.DataFrame:
    z = zs[zs["in_zone"]]
    c = z.groupby(["frame", "direction"])["track_id"].nunique().unstack(fill_value=0)
    for dname in ("A", "B"):
        if dname not in c.columns:
            c[dname] = 0
    if frames is not None:
        c = c.reindex(frames, fill_value=0)
    L_km = (zone["s_max"] - zone["s_min"]) / 1000.0
    t = zs.groupby("frame")["t"].median().reindex(c.index)
    out = pd.DataFrame({"frame": c.index, "t": t.to_numpy(), "n_A": c["A"].to_numpy(), "n_B": c["B"].to_numpy()})
    out["n_total"] = out["n_A"] + out["n_B"]
    out["density_A_veh_per_km"] = out["n_A"] / L_km
    out["density_B_veh_per_km"] = out["n_B"] / L_km
    return out


def headways(ev: pd.DataFrame, by: str = "direction") -> pd.DataFrame:
    """Time headways at the counting line between consecutive crossings of the same group."""
    rows = []
    if len(ev) == 0:
        return pd.DataFrame(columns=["group_by", "group", "lead_track", "follow_track", "t_lead", "t_follow",
                                     "headway_s"])
    for grp, g in ev.dropna(subset=[by]).groupby(by):
        g = g.sort_values("t_cross")
        for a, b in zip(g.iloc[:-1].itertuples(), g.iloc[1:].itertuples()):
            rows.append(dict(group_by=by, group=grp, lead_track=a.track_id, follow_track=b.track_id,
                             lead_category=a.category, follow_category=b.category,
                             t_lead=a.t_cross, t_follow=b.t_cross, headway_s=b.t_cross - a.t_cross,
                             follow_speed_mps=b.speed_mps))
    return pd.DataFrame(rows)


def spacings(zs: pd.DataFrame, lengths: dict | None = None) -> pd.DataFrame:
    """Per frame, per lane: centre-to-centre spacing along the axis between consecutive vehicles
    in the zone; bumper gap ≈ spacing - (l_lead + l_follow)/2 (lengths are LiDAR lower bounds)."""
    z = zs[zs["in_zone"] & zs["lane"].notna()]
    rows = []
    for (fr, lane), g in z.groupby(["frame", "lane"]):
        if len(g) < 2:
            continue
        dname = g["direction"].iloc[0]
        sgn = 1 if dname == "A" else -1
        g = g.assign(sp=g["s"] * sgn).sort_values("sp")        # ascending = from follower to leader
        for f, l in zip(g.iloc[:-1].itertuples(), g.iloc[1:].itertuples()):
            sp = l.sp - f.sp
            ll = (lengths or {}).get(l.track_id, np.nan)
            lf = (lengths or {}).get(f.track_id, np.nan)
            rows.append(dict(frame=fr, t=float(g["t"].median()), lane=lane, direction=dname,
                             lead_track=l.track_id, follow_track=f.track_id, spacing_m=sp,
                             gap_m_approx=sp - 0.5 * (ll + lf) if np.isfinite(ll + lf) else np.nan))
    return pd.DataFrame(rows)


def describe(x) -> dict:
    x = pd.Series(x).dropna()
    if len(x) == 0:
        return {"n": 0}
    return {"n": int(len(x)), "mean": float(x.mean()), "median": float(x.median()), "std": float(x.std()),
            "p10": float(x.quantile(.1)), "p90": float(x.quantile(.9)), "min": float(x.min()),
            "max": float(x.max())}


# ------------------------------------------------------------------ queues
def windowed_speed(zs: pd.DataFrame, win_s: float = 1.0) -> pd.Series:
    """Displacement speed along s over +-win_s of observed positions (robust to box-centre stalls
    and to the tracker's zero-velocity initialisation)."""
    out = pd.Series(np.nan, index=zs.index)
    for _, g in zs.sort_values("t").groupby("track_id"):
        t, s = g["t"].to_numpy(), g["s"].to_numpy()
        j0 = np.searchsorted(t, t - win_s)
        j1 = np.searchsorted(t, t + win_s, "right") - 1
        dt = t[j1] - t[j0]
        v = np.where(dt >= win_s, np.abs(s[j1] - s[j0]) / np.maximum(dt, 1e-9), np.nan)
        out.loc[g.index] = v
    return out


def queue_analysis(zs: pd.DataFrame, zones: dict, lengths: dict, q: dict, frames_t: pd.Series):
    """Per frame and direction: stopped / slow vehicles inside that direction's approach zone,
    clustered by bumper gap <= max_gap_m; queue length = extent of the largest cluster (m).
    zs needs columns frame, t, track_id, direction, s, d, v_win. Returns (timeseries, events)."""
    v_stop, v_slow = q.get("stopped_speed_mps", 0.5), q.get("slow_speed_mps", 2.0)
    gap_max, min_dur = q.get("max_gap_m", 8.0), q.get("min_stopped_s", 2.0)
    rows = []
    for dn, sg in (("A", 1), ("B", -1)):
        z = zones[f"approach_{dn}"]
        sub = zs[(zs.direction == dn) & (zs.s >= z["s_min"]) & (zs.s <= z["s_max"]) & (zs.v_win < v_slow)]
        byf = dict(tuple(sub.groupby("frame")))
        for fr, t in frames_t.items():
            g = byf.get(fr)
            n_slow = 0 if g is None else int(g.track_id.nunique())
            n_stop = 0 if g is None else int(g.loc[g.v_win < v_stop, "track_id"].nunique())
            qlen, qn = 0.0, 0
            if g is not None and len(g):
                g = g.assign(L=g.track_id.map(lengths).fillna(2.0), p=g.s * sg).sort_values("p")
                cl = [[g.iloc[0]]]
                for r in g.iloc[1:].itertuples():
                    prev = cl[-1][-1]
                    gap = (r.p - r.L / 2) - (prev.p + prev.L / 2)
                    if gap <= gap_max:
                        cl[-1].append(g.loc[r.Index])
                    else:
                        cl.append([g.loc[r.Index]])
                for c in cl:
                    has_stop = any(x.v_win < v_stop for x in c)
                    if len(c) >= 2 or has_stop:
                        ext = (c[-1].p + c[-1].L / 2) - (c[0].p - c[0].L / 2)
                        if ext > qlen:
                            qlen, qn = float(ext), len(c)
            rows.append(dict(frame=fr, t=t, direction=dn, n_slow=n_slow, n_stopped=n_stop,
                             queue_vehicles=qn, queue_length_m=qlen))
    ts = pd.DataFrame(rows)
    ev = []
    for dn, g in ts.groupby("direction"):
        g = g.sort_values("t")
        on = (g.queue_vehicles > 0).to_numpy()
        tt = g.t.to_numpy()
        k = 0
        while k < len(on):
            if on[k]:
                j = k
                while j + 1 < len(on) and on[j + 1]:
                    j += 1
                if tt[j] - tt[k] >= min_dur:
                    gg = g.iloc[k:j + 1]
                    ev.append(dict(direction=dn, t_start=tt[k], t_end=tt[j], duration_s=tt[j] - tt[k],
                                   max_queue_length_m=float(gg.queue_length_m.max()),
                                   max_queue_vehicles=int(gg.queue_vehicles.max()),
                                   max_stopped=int(gg.n_stopped.max())))
                k = j + 1
            else:
                k += 1
    return ts, pd.DataFrame(ev, columns=["direction", "t_start", "t_end", "duration_s", "max_queue_length_m",
                                         "max_queue_vehicles", "max_stopped"])
