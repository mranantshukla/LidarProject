"""Synthetic tracks following docs/INTERFACES.md §3 (used by A5 tests only)."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

HEADING_DEG = -62.0          # road axis heading in level XY (deliberately not +x / +y)
ORIGIN = np.array([8.0, -7.0])
DIMS = {"Two-wheeler": (1.9, 0.8, 1.5), "Car": (4.0, 1.7, 1.45), "SUV/MUV": (4.6, 1.85, 1.8),
        "LCV": (5.2, 1.9, 2.3), "Bus": (11.0, 2.5, 3.2), "Truck": (8.0, 2.5, 3.4)}


def axis():
    a = math.radians(HEADING_DEG)
    return np.array([math.cos(a), math.sin(a)])


def make_vehicle(tid, direction, d, t0, speed, dims=(4.0, 1.7, 1.5), s_range=(-22, 22),
                 dt=0.1, noise=0.05, rng=None, s_start=None, s_end=None, coast=()):
    rng = rng or np.random.default_rng(tid)
    u = axis()
    lat = np.array([-u[1], u[0]])
    sgn = 1 if direction == "A" else -1
    sa = s_range[0] if sgn > 0 else s_range[1]
    sb = s_range[1] if sgn > 0 else s_range[0]
    sa = sa if s_start is None else s_start
    sb = sb if s_end is None else s_end
    n = int(abs(sb - sa) / (speed * dt)) + 1
    rows = []
    for k in range(n):
        s = sa + sgn * speed * dt * k
        p = ORIGIN + s * u + d * lat + rng.normal(0, noise, 2)
        v = sgn * speed * u
        fr = int(round(t0 / dt)) + k
        coasting = k in coast
        rows.append(dict(track_id=tid, frame=fr, t=fr * dt + 0.05, x=p[0], y=p[1], z=dims[2] / 2,
                         vx=v[0], vy=v[1], speed=speed, heading=math.atan2(v[1], v[0]),
                         l=dims[0] * rng.uniform(0.85, 1.0), w=dims[1] * rng.uniform(0.85, 1.0),
                         h=dims[2] * rng.uniform(0.9, 1.0), det_id=-1 if coasting else tid * 10000 + k,
                         state="coasted" if coasting else ("confirmed" if k >= 2 else "tentative"),
                         n_hits=k + 1))
    return pd.DataFrame(rows)


def make_stationary(tid, x, y, t0=0.0, n=50, dt=0.1, rng=None):
    rng = rng or np.random.default_rng(tid)
    rows = []
    for k in range(n):
        fr = int(round(t0 / dt)) + k
        rows.append(dict(track_id=tid, frame=fr, t=fr * dt + 0.05, x=x + rng.normal(0, 0.1),
                         y=y + rng.normal(0, 0.1), z=0.8, vx=0, vy=0, speed=abs(rng.normal(0, 0.1)),
                         heading=0, l=2.0, w=1.0, h=1.6, det_id=tid * 10000 + k, state="confirmed",
                         n_hits=k + 1))
    return pd.DataFrame(rows)


def summary_from_states(st: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for tid, g in st.groupby("track_id"):
        g = g.sort_values("t")
        rows.append(dict(track_id=tid, first_frame=g.frame.iloc[0], last_frame=g.frame.iloc[-1],
                         t_first=g.t.iloc[0], t_last=g.t.iloc[-1], duration_s=g.t.iloc[-1] - g.t.iloc[0],
                         n_hits=int((g.det_id >= 0).sum()), confirmed=True,
                         x_first=g.x.iloc[0], y_first=g.y.iloc[0], x_last=g.x.iloc[-1], y_last=g.y.iloc[-1],
                         disp_m=float(np.hypot(g.x.iloc[-1] - g.x.iloc[0], g.y.iloc[-1] - g.y.iloc[0])),
                         path_len_m=float(np.hypot(np.diff(g.x), np.diff(g.y)).sum()),
                         mean_speed=g.speed.mean(), median_speed=g.speed.median(),
                         l_med=g.l.median(), w_med=g.w.median(), h_med=g.h.median(),
                         l_p90=g.l.quantile(.9), w_p90=g.w.quantile(.9), h_p90=g.h.quantile(.9),
                         n_truncated=0))
    return pd.DataFrame(rows)


def scene(seed=0):
    """Two directions, A: lanes d=-5.25,-1.75; B: lanes d=+1.75,+5.25; a few stationary objects."""
    rng = np.random.default_rng(seed)
    parts, tid, truth = [], 1, []
    cats = list(DIMS)
    for i in range(40):
        direction = "A" if i % 2 == 0 else "B"
        lane = rng.integers(2)
        d = (-5.25, -1.75)[lane] if direction == "A" else (1.75, 5.25)[lane]
        cat = cats[i % len(cats)]
        sp = rng.uniform(6, 15)
        parts.append(make_vehicle(tid, direction, d + rng.normal(0, 0.3), t0=i * 3.0, speed=sp,
                                  dims=DIMS[cat], rng=rng))
        truth.append((tid, direction, cat))
        tid += 1
    for k in range(3):
        parts.append(make_stationary(tid, 3.0 + k, 6.0 + 2 * k, t0=5 * k, rng=rng))
        truth.append((tid, "stationary", None))
        tid += 1
    st = pd.concat(parts, ignore_index=True)
    return st, summary_from_states(st), truth
