"""Direction-wise vehicle counting at a virtual counting line (Phase 12, A5).

1. Fragment linking: tracks that are continuous in space-time (track i ends, track j starts within
   a short gap, at the position i would have reached, same lateral offset, compatible direction) are
   merged into one "vehicle chain" — guards against ID switches / fragmentation near the line.
2. Crossing: a chain is counted once, at the first time its smoothed s(t) (observed states only)
   crosses s0 in its own travel direction; t_cross is linearly interpolated between the two
   bracketing per-object timestamps. Jitter back and forth over the line is counted once.
3. Duplicate suppression: two crossing events of the same direction within dup_dt_s and dup_dd_m
   (over-segmented vehicle → two simultaneous tracks) are merged.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import road


# ------------------------------------------------------------ track ends
def track_ends(states: pd.DataFrame, model: dict, smooth_win: int = 3, k: int = 5) -> pd.DataFrame:
    obs = road.observed(states).sort_values(["track_id", "t"])
    rows = []
    for tid, g in obs.groupby("track_id", sort=False):
        s, d = road.project(g[["x", "y"]].to_numpy(), model)
        t = g["t"].to_numpy()
        if len(g) >= 2:
            kk = min(k, len(g))
            v0 = np.polyfit(t[:kk], s[:kk], 1)[0] if kk >= 2 and np.ptp(t[:kk]) > 0 else 0.0
            v1 = np.polyfit(t[-kk:], s[-kk:], 1)[0] if kk >= 2 and np.ptp(t[-kk:]) > 0 else 0.0
        else:
            v0 = v1 = 0.0
        rows.append(dict(track_id=tid, t0=t[0], t1=t[-1], s0=s[0], s1=s[-1], d0=float(np.median(d[:3])),
                         d1=float(np.median(d[-3:])), v0=v0, v1=v1, n=len(g)))
    return pd.DataFrame(rows)


def link_fragments(states: pd.DataFrame, model: dict, dirs: pd.DataFrame, cfg: dict) -> dict:
    """Return {track_id: chain_id}. Stationary tracks are never linked."""
    c = cfg.get("linking", {})
    max_gap, max_ovl = c.get("max_gap_s", 1.5), c.get("max_overlap_s", 0.5)
    gate_s0, gate_sv, gate_d = c.get("gate_s_m", 2.5), c.get("gate_s_per_s", 2.0), c.get("gate_d_m", 1.5)
    dmap = dirs.set_index("track_id")["direction"].to_dict()
    ends = track_ends(states, model)
    ends = ends[ends["track_id"].map(lambda x: dmap.get(x, "uncertain") != "stationary")]
    ends = ends.sort_values("t0").reset_index(drop=True)
    cands = []
    E = ends.to_dict("records")
    for i, a in enumerate(E):
        da = dmap.get(a["track_id"], "uncertain")
        for b in E:
            if b["track_id"] == a["track_id"]:
                continue
            gap = b["t0"] - a["t1"]
            if gap > max_gap or gap < -max_ovl or b["t1"] <= a["t1"]:
                continue
            db = dmap.get(b["track_id"], "uncertain")
            if da in "AB" and db in "AB" and da != db:
                continue
            v = a["v1"] if abs(a["v1"]) > 0.5 else b["v0"]
            sgn = {"A": 1, "B": -1}.get(da if da in "AB" else db, np.sign(v))
            if sgn != 0 and abs(v) > 0.5 and np.sign(v) != sgn:
                continue
            s_pred = a["s1"] + v * gap
            es, ed = abs(s_pred - b["s0"]), abs(a["d1"] - b["d0"])
            if es > gate_s0 + gate_sv * max(gap, 0) or ed > gate_d:
                continue
            cands.append((es / (gate_s0 + 1e-9) + ed / gate_d + max(gap, 0), a["track_id"], b["track_id"]))
    cands.sort()
    succ, pred = {}, {}
    for _, a, b in cands:
        if a in succ or b in pred:
            continue
        # avoid cycles
        x = a
        while x in pred:
            x = pred[x]
        if x == b:
            continue
        succ[a], pred[b] = b, a
    chain = {}
    for tid in dirs["track_id"]:
        root = tid
        while root in pred:
            root = pred[root]
        chain[tid] = root
    return chain


# --------------------------------------------------------------- crossing
def find_crossing(t: np.ndarray, s: np.ndarray, s0: float, sign: int, max_gap_s: float = 1.0):
    """First crossing of s0 in direction `sign`. Returns (t_cross, i_before) or None."""
    z = (s - s0) * sign
    for i in range(len(z) - 1):
        if z[i] < 0 <= z[i + 1]:
            if t[i + 1] - t[i] > max_gap_s:
                return None
            f = -z[i] / (z[i + 1] - z[i]) if z[i + 1] != z[i] else 0.0
            return float(t[i] + f * (t[i + 1] - t[i])), i
    return None


def make_wall_clock(frame_meta: pd.DataFrame | None):
    """Return f(sensor_t) -> UTC epoch seconds via a robust linear fit of wall_ts on sensor_ts."""
    if frame_meta is None or len(frame_meta) < 2:
        return None
    m = frame_meta
    if "usable" in m.columns:
        m = m[m["usable"].astype(bool)]
    x, y = m["sensor_ts"].to_numpy(float), m["wall_ts"].to_numpy(float)
    off = np.median(y - x)               # slope 1 (both are seconds); robust offset
    return lambda t: np.asarray(t, float) + off


def count_crossings(states: pd.DataFrame, model: dict, dirs: pd.DataFrame, classes: pd.DataFrame | None,
                    cfg: dict, wall_fn=None, tz_offset_h: float = 5.5) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Returns (crossing_events, per-chain diagnostics)."""
    cc = cfg.get("crossing", {})
    p = road.DirParams(**cfg.get("direction", {})) if cfg.get("direction") else road.DirParams()
    chain = link_fragments(states, model, dirs, cfg) if cfg.get("linking", {}).get("enabled", True) \
        else {t: t for t in dirs["track_id"]}
    dmap = dirs.set_index("track_id")["direction"].to_dict()
    st = states.copy()
    st["chain_id"] = st["track_id"].map(chain)
    st = st[st["chain_id"].notna()]
    cls = classes.set_index("track_id") if classes is not None and len(classes) else None
    s0 = model["counting_line_s"]
    events, diag = [], []
    for cid, g in st.groupby("chain_id"):
        members = sorted(g["track_id"].unique().tolist())
        mdirs = {dmap.get(m, "uncertain") for m in members}
        if mdirs == {"stationary"}:
            diag.append(dict(chain_id=cid, members=members, direction="stationary", counted=False,
                             reason="stationary"))
            continue
        obs = road.observed(g).sort_values("t").drop_duplicates("t")
        if len(members) > 1:
            r = road.classify_track(obs.assign(track_id=cid, frame=np.arange(len(obs))), model, p)
            direction = r["direction"]
        else:
            r = None
            direction = dmap.get(cid, "uncertain")
        if direction not in ("A", "B"):
            diag.append(dict(chain_id=cid, members=members, direction=direction, counted=False,
                             reason=f"direction {direction}" + (f" ({r['reason']})" if r else "")))
            continue
        s, d = road.project(obs[["x", "y"]].to_numpy(), model)
        w = cc.get("smooth_win", 3)
        if w > 1 and len(s) >= w:
            s = pd.Series(s).rolling(w, center=True, min_periods=1).median().to_numpy()
        t = obs["t"].to_numpy()
        sign = 1 if direction == "A" else -1
        x = find_crossing(t, s, s0, sign, cc.get("max_interp_gap_s", 1.0))
        if x is None:
            zs = (s - s0) * sign
            why = "starts after the line" if zs.min() >= 0 else ("ends before the line" if zs.max() < 0
                                                               else "gap too long at line")
            diag.append(dict(chain_id=cid, members=members, direction=direction, counted=False, reason=why,
                             s_first=float(s[0]), s_last=float(s[-1])))
            continue
        tc, i = x
        win = obs[(obs["t"] >= tc - cc.get("speed_window_s", 0.5)) & (obs["t"] <= tc + cc.get("speed_window_s", 0.5))]
        if {"vx", "vy"} <= set(win.columns) and len(win):
            vs = (win["vx"] * model["axis"][0] + win["vy"] * model["axis"][1]).abs()
            spd = float(vs.median())
        else:
            spd = float(abs(s[i + 1] - s[i]) / max(t[i + 1] - t[i], 1e-6))
        dc = float(np.interp(tc, t, d))
        cat, conf, n_good = "Uncertain", "none", -1
        if cls is not None:
            for m in members:
                if m in cls.index:
                    rr = cls.loc[m]
                    better = (rr["category"] != "Uncertain", int(rr.get("n_good", 0)))
                    if better > ((cat != "Uncertain"), n_good):
                        cat, conf, n_good = rr["category"], rr["confidence"], int(rr.get("n_good", 0))
        ev = dict(track_id=members[int(np.argmin([abs(g.loc[g.track_id == m, 't'].sub(tc).abs().min())
                                                  for m in members]))],
                  chain_id=cid, members=";".join(map(str, members)), n_fragments=len(members),
                  direction=direction, lane=road.lane_of(dc, direction, model), d_cross=dc,
                  category=cat, class_confidence=conf, t_cross=tc, speed_mps=spd,
                  interp_gap_s=float(t[i + 1] - t[i]))
        events.append(ev)
        diag.append(dict(chain_id=cid, members=members, direction=direction, counted=True, reason="crossed"))
    ev = pd.DataFrame(events)
    if len(ev):
        ev = suppress_duplicates(ev, cc.get("dup_dt_s", 0.25), cc.get("dup_dd_m", 1.0))
        ev = ev.sort_values("t_cross").reset_index(drop=True)
        if wall_fn is not None:
            wts = wall_fn(ev["t_cross"].to_numpy())
            ev["wall_ts"] = wts
            ev["wall_time"] = (pd.to_datetime(wts, unit="s", utc=True)
                               + pd.Timedelta(hours=tz_offset_h)).strftime("%Y-%m-%d %H:%M:%S.%f").str[:-3] + " IST"
        ev["speed_kmh"] = ev["speed_mps"] * 3.6
    return ev, pd.DataFrame(diag)


def suppress_duplicates(ev: pd.DataFrame, dt: float, dd: float) -> pd.DataFrame:
    ev = ev.sort_values("t_cross").reset_index(drop=True)
    keep = np.ones(len(ev), bool)
    dup_of = [None] * len(ev)
    for i in range(len(ev)):
        if not keep[i]:
            continue
        for j in range(i + 1, len(ev)):
            if ev.t_cross[j] - ev.t_cross[i] > dt:
                break
            if keep[j] and ev.direction[j] == ev.direction[i] and abs(ev.d_cross[j] - ev.d_cross[i]) < dd:
                keep[j] = False
                dup_of[j] = ev.chain_id[i]
    ev["duplicate_of"] = dup_of
    return ev[keep].drop(columns="duplicate_of").reset_index(drop=True)


def count_table(ev: pd.DataFrame, categories: list[str]) -> pd.DataFrame:
    rows = []
    for c in categories:
        sub = ev[ev["category"] == c] if len(ev) else ev
        a = int((sub["direction"] == "A").sum()) if len(sub) else 0
        b = int((sub["direction"] == "B").sum()) if len(sub) else 0
        rows.append({"Vehicle Category": c, "Direction A": a, "Direction B": b, "Total": a + b})
    df = pd.DataFrame(rows)
    tot = {"Vehicle Category": "Total", "Direction A": int(df["Direction A"].sum()),
           "Direction B": int(df["Direction B"].sum())}
    tot["Total"] = tot["Direction A"] + tot["Direction B"]
    return pd.concat([df, pd.DataFrame([tot])], ignore_index=True)


def to_markdown(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for r in df.itertuples(index=False):
        lines.append("| " + " | ".join(str(v) for v in r) + " |")
    return "\n".join(lines)


GROUP_TITLES = {"motor_vehicle": "Motor vehicles", "non_motorized": "Non-motorized", "unknown": "Unknown"}


def grouped_count_table(ev: pd.DataFrame, groups: dict) -> pd.DataFrame:
    """Category x direction table in separate group blocks with subtotals and a grand total."""
    rows = []
    for g, cats in groups.items():
        sub = count_table(ev, cats)
        body = sub.iloc[:-1].copy()
        body.insert(0, "Group", GROUP_TITLES.get(g, g))
        rows.append(body)
        if len(cats) > 1:
            st = sub.iloc[[-1]].copy()
            st["Vehicle Category"] = f"Subtotal {GROUP_TITLES.get(g, g).lower()}"
            st.insert(0, "Group", GROUP_TITLES.get(g, g))
            rows.append(st)
    allc = [c for cs in groups.values() for c in cs]
    tot = count_table(ev, allc).iloc[[-1]].copy()
    tot.insert(0, "Group", "All")
    rows.append(tot)
    return pd.concat(rows, ignore_index=True)


def counts_by_group(ev: pd.DataFrame, groups: dict) -> pd.DataFrame:
    rows = []
    for g, cats in groups.items():
        sub = ev[ev["category"].isin(cats)] if len(ev) else ev
        a = int((sub["direction"] == "A").sum()) if len(sub) else 0
        b = int((sub["direction"] == "B").sum()) if len(sub) else 0
        rows.append({"group": g, "Direction A": a, "Direction B": b, "Total": a + b})
    df = pd.DataFrame(rows)
    df.loc[len(df)] = {"group": "all", "Direction A": int(df["Direction A"].sum()),
                       "Direction B": int(df["Direction B"].sum()), "Total": int(df["Total"].sum())}
    return df


def counts_entry_exit(ev: pd.DataFrame, groups: dict, entry_exit: dict) -> pd.DataFrame:
    """Per group: entry/exit counts if the mapping is confirmed; else A/B with status 'unconfirmed'."""
    cbg = counts_by_group(ev, groups)
    conf = entry_exit.get("status") == "confirmed"
    rows = []
    for r in cbg.to_dict("records"):
        if conf:
            en, ex = entry_exit["entry_direction"], entry_exit["exit_direction"]
            rows.append({"group": r["group"], "Entry": r[f"Direction {en}"], "Exit": r[f"Direction {ex}"],
                         "Total": r["Total"], "entry_direction": en, "status": "confirmed"})
        else:
            rows.append({"group": r["group"], "Entry": None, "Exit": None,
                         "Direction A (mapping unconfirmed)": r["Direction A"],
                         "Direction B (mapping unconfirmed)": r["Direction B"], "Total": r["Total"],
                         "entry_direction": None, "status": "unconfirmed"})
    return pd.DataFrame(rows)
