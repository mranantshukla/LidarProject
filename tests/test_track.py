"""Unit tests for lidartg/track.py with synthetic detections following the contract."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lidartg import track as T  # noqa: E402

DET_COLS = ["frame", "t", "wall_ts", "det_id", "cx", "cy", "cz", "l", "w", "h", "yaw", "n_points",
            "score", "cls", "cls_source", "min_range_m", "truncated"]

TH = np.deg2rad(-50)
U = np.array([np.cos(TH), np.sin(TH)])         # road axis
N = np.array([-U[1], U[0]])                     # lateral


def synth(visible_bias=True, seed=0, n_frames=90, clutter=0):
    """Scenario: A1 and close follower A2 (lane A, +axis, 15 m/s), B1 opposite (-axis,
    12 m/s), C a slow object crossing the road through B1's lane, A1 missed for 3 frames,
    optional clutter.  Detection time = frame*0.1 + per-object readout offset (0-96 ms).
    The observed box is the visible near part of the true box (size lower bound) and its
    centre is shifted towards the sensor (visible-side bias).  Returns (dets, truth)."""
    rng = np.random.default_rng(seed)
    origin = np.array([12.0, -6.0])
    objs = {
        "A1": dict(p0=origin - 25 * U - 1.75 * N, v=15 * U, L=4.5, W=1.8, H=1.5, f0=0, f1=n_frames),
        "A2": dict(p0=origin - 34 * U - 1.75 * N, v=15 * U, L=4.6, W=1.8, H=1.6, f0=0, f1=n_frames),
        "B1": dict(p0=origin + 22 * U + 1.75 * N, v=-12 * U, L=10.0, W=2.5, H=3.2, f0=0, f1=n_frames),
        "C": dict(p0=origin + 6 * U - 3.5 * N, v=2.0 * N, L=0.6, W=0.5, H=1.7, f0=0, f1=n_frames),
    }
    missed = {("A1", f) for f in (30, 31, 32)}
    rows, truth, did = [], [], 0
    for f in range(n_frames):
        for name, o in objs.items():
            if not (o["f0"] <= f < o["f1"]):
                continue
            t = f * 0.1 + rng.uniform(0, 0.0957)
            c = o["p0"] + o["v"] * (t - o["f0"] * 0.1)
            if not (-25 < c @ U - origin @ U < 25):   # observation zone along the road
                continue
            truth.append((name, f, t, c[0], c[1]))
            if (name, f) in missed:
                continue
            spd = np.linalg.norm(o["v"])
            u = o["v"] / spd
            yaw = np.arctan2(u[1], u[0])
            L, W = o["L"], o["W"]
            cc = c.copy()
            if visible_bias and L > 2:
                # visible fraction of the length: small when seen end-on, ~1 when broadside
                los = c / np.linalg.norm(c)
                side = abs(u[0] * los[1] - u[1] * los[0])
                frac = min(1.0, 0.35 + 0.65 * side) * rng.uniform(0.85, 1.0)
                lo, wo = L * frac, W * rng.uniform(0.6, 1.0)
                su = np.sign(u @ c) or 1.0
                p = np.array([-u[1], u[0]])
                sp = np.sign(p @ c) or 1.0
                cc = c - su * (L - lo) / 2 * u - sp * (W - wo) / 2 * p   # shrink towards sensor
                L, W = lo, wo
            cc = cc + rng.normal(0, 0.08, 2)
            yaw = (yaw + np.pi / 2) % np.pi - np.pi / 2
            rows.append(dict(frame=f, t=t, wall_ts=1.7e9 + t, det_id=did, cx=cc[0], cy=cc[1],
                             cz=o["H"] / 2, l=max(L, W), w=min(L, W), h=o["H"] * rng.uniform(0.9, 1.0),
                             yaw=yaw, n_points=100, score=1.0, cls="car", cls_source="heuristic_size",
                             min_range_m=float(np.linalg.norm(c)), truncated=False))
            did += 1
        for _ in range(clutter):
            if rng.random() < 0.3:
                p = rng.uniform([0, -30], [40, 20])
                rows.append(dict(frame=f, t=f * 0.1 + 0.05, wall_ts=0, det_id=did, cx=p[0], cy=p[1],
                                 cz=0.5, l=0.5, w=0.4, h=1.0, yaw=0.0, n_points=5, score=0.3,
                                 cls="unknown", cls_source="heuristic_size", min_range_m=10,
                                 truncated=False))
                did += 1
    dets = pd.DataFrame(rows, columns=DET_COLS)
    truth = pd.DataFrame(truth, columns=["obj", "frame", "t", "x", "y"])
    return dets, truth


def det_owner(dets, truth_dets_obj):
    return dict(zip(dets.det_id, truth_dets_obj))


def run(dets, cfg=None):
    trk = T.run_tracker(dets, cfg)
    trk.finish()
    st = trk.states_table()
    return trk, st, T.summarize(st, trk.all_tracks())


def obj_of_det(dets, truth):
    """Map det_id -> object name (nearest truth at same frame)."""
    m = {}
    for f, g in dets.groupby("frame"):
        tr = truth[truth.frame == f]
        for _, r in g.iterrows():
            d = np.hypot(tr.x - r.cx, tr.y - r.cy)
            m[r.det_id] = tr.obj.iloc[int(np.argmin(d))] if len(tr) and d.min() < 6 else "clutter"
    return m


@pytest.fixture(scope="module")
def scenario():
    dets, truth = synth()
    trk, st, sm = run(dets)
    return dets, truth, trk, st, sm


def test_contract_columns_and_integrity(scenario):
    dets, truth, trk, st, sm = scenario
    assert list(st.columns) == T.STATE_COLS
    assert list(sm.columns) == T.SUMMARY_COLS
    assert not st[["x", "y", "z", "vx", "vy", "speed", "heading", "l", "w", "h"]].isna().any().any()
    assert not st.duplicated(["track_id", "frame"]).any()
    assigned = st.det_id[st.det_id >= 0]
    assert not assigned.duplicated().any()
    assert set(st.state) <= {"tentative", "confirmed", "coasted"}
    assert (st[st.state == "coasted"].det_id == -1).all()
    assert sm.track_id.is_unique
    for _, g in st.groupby("track_id"):
        assert np.all(np.diff(g.t.to_numpy()) > 0)


def test_one_track_per_object_no_id_switch(scenario):
    dets, truth, trk, st, sm = scenario
    owner = obj_of_det(dets, truth)
    hits = st[st.det_id >= 0].copy()
    hits["obj"] = hits.det_id.map(owner)
    conf = set(sm.track_id[sm.confirmed])
    for obj in ["A1", "A2", "B1", "C"]:
        ids = hits[hits.obj == obj].track_id.value_counts()
        assert len(ids) == 1, f"{obj} split over tracks {dict(ids)}"
        assert ids.index[0] in conf
    # every confirmed track is pure (one object)
    for tid, g in hits[hits.track_id.isin(conf)].groupby("track_id"):
        assert g.obj.nunique() == 1, f"track {tid} mixes {g.obj.unique()}"
    assert sm.confirmed.sum() == 4


def test_missed_detection_coasts_and_keeps_id(scenario):
    dets, truth, trk, st, sm = scenario
    owner = obj_of_det(dets, truth)
    hits = st[st.det_id >= 0]
    tid = hits[hits.det_id.map(owner) == "A1"].track_id.iloc[0]
    g = st[st.track_id == tid].set_index("frame")
    for f in (30, 31, 32):
        assert g.loc[f, "state"] == "coasted" and g.loc[f, "det_id"] == -1
    assert g.loc[33, "det_id"] >= 0


def test_velocity_and_heading(scenario):
    dets, truth, trk, st, sm = scenario
    owner = obj_of_det(dets, truth)
    hits = st[st.det_id >= 0].copy()
    hits["obj"] = hits.det_id.map(owner)
    exp = {"A1": (15, U), "A2": (15, U), "B1": (12, -U), "C": (2, N)}
    for obj, (spd, u) in exp.items():
        g = hits[(hits.obj == obj) & (hits.n_hits >= 5)]
        assert abs(g.speed.median() - spd) < 1.0, (obj, g.speed.median())
        v = np.array([g.vx.median(), g.vy.median()])
        assert v @ u / np.linalg.norm(v) > 0.95


def test_size_compensation_reduces_visible_side_bias():
    """Cars: centre error clearly reduced; the long truck (seen end-on at first, so its
    length estimate lags) must at least not get worse."""
    dets, truth = synth(seed=3)
    owner = obj_of_det(dets, truth)
    tr = truth.rename(columns={"x": "tx", "y": "ty", "t": "tt"})
    errs = {}
    for mode in ("centre", "size_compensated"):
        _, st, _ = run(dets, {"reference_point": {"mode": mode}})
        h = st[(st.det_id >= 0) & (st.n_hits >= 5)].copy()
        h["obj"] = h.det_id.map(owner)
        m = h.merge(tr, on=["obj", "frame"])
        m["e2"] = (m.x - m.tx) ** 2 + (m.y - m.ty) ** 2
        errs[mode] = {"cars": float(np.sqrt(m[m.obj.isin(["A1", "A2"])].e2.mean())),
                      "truck": float(np.sqrt(m[m.obj == "B1"].e2.mean()))}
    assert errs["size_compensated"]["cars"] < 0.6 * errs["centre"]["cars"], errs
    assert errs["size_compensated"]["truck"] <= errs["centre"]["truck"], errs


def test_uses_actual_detection_time():
    """Irregular readout times: an object detected early in frame f and late in frame f+1
    is 0.19 s apart; the filter must use t, so velocity stays unbiased."""
    rows = []
    for f in range(40):
        t = f * 0.1 + (0.0 if f % 2 == 0 else 0.09)
        x = 5 + 20 * t
        rows.append(dict(frame=f, t=t, wall_ts=0, det_id=f, cx=x, cy=0.0, cz=0.8, l=4.0, w=1.8,
                         h=1.5, yaw=0.0, n_points=50, score=1, cls="car", cls_source="h",
                         min_range_m=x, truncated=False))
    _, st, sm = run(pd.DataFrame(rows, columns=DET_COLS))
    assert sm.confirmed.sum() == 1
    g = st[st.n_hits >= 5]
    assert np.allclose(g.speed, 20, atol=0.5)


def test_gate_rejects_impossible_jump():
    rows = []
    for f in range(20):
        x = 5 + 1.0 * f if f < 10 else 60 + f        # jump of ~45 m in 0.1 s
        rows.append(dict(frame=f, t=f * 0.1, wall_ts=0, det_id=f, cx=float(x), cy=0.0, cz=0.8, l=4,
                         w=1.8, h=1.5, yaw=0, n_points=50, score=1, cls="car", cls_source="h",
                         min_range_m=x, truncated=False))
    _, st, sm = run(pd.DataFrame(rows, columns=DET_COLS))
    assert st[st.det_id >= 0].groupby("track_id").ngroups == 2
    assert (sm[sm.confirmed].median_speed < 45).all()


def test_clutter_not_confirmed():
    dets, truth = synth(seed=5, clutter=3)
    owner = obj_of_det(dets, truth)
    _, st, sm = run(dets)
    hits = st[st.det_id >= 0].copy()
    hits["obj"] = hits.det_id.map(owner)
    conf = set(sm.track_id[sm.confirmed])
    clutter_conf = hits[hits.track_id.isin(conf) & (hits.obj == "clutter")]
    assert len(clutter_conf) <= 2           # random isolated points almost never confirm
    assert sm.confirmed.sum() <= 5


def test_resume_equals_full_run():
    import pickle
    dets, _ = synth(seed=7)
    full, st_full, _ = run(dets)
    a = T.Tracker()
    frames = list(range(int(dets.frame.min()), int(dets.frame.max()) + 1))
    T.run_tracker(dets, frames=frames[:40], tracker=a)
    b = pickle.loads(pickle.dumps(a))
    T.run_tracker(dets, frames=frames, tracker=b)
    b.finish()
    st_b = b.states_table()
    pd.testing.assert_frame_equal(st_full.reset_index(drop=True), st_b.reset_index(drop=True))


def _row(f, t, did, x, y, cls, l=4.2, w=1.7, h=1.5, yaw=0.0, trunc=False):
    return dict(frame=f, t=t, wall_ts=0, det_id=did, cx=x, cy=y, cz=h / 2, l=l, w=w, h=h, yaw=yaw,
                n_points=50, score=1, cls=cls, cls_source="heuristic_size", min_range_m=x,
                truncated=trunc)


def _ped_beside_car():
    """Slow car (3 m/s) occluded for frames 20-30; a pedestrian walks 1 m beside the car's
    predicted path from frame 20 on.  The pedestrian must not be merged into the car track."""
    rows, did = [], 0
    for f in range(45):
        t = f * 0.1 + 0.03
        if not (20 <= f <= 30):
            rows.append(_row(f, t, did, 5 + 3 * t, 2.0, "car")); did += 1
        if f >= 20:
            rows.append(_row(f, t, did, 5 + 3 * 2.03 + 1.5 * (t - 2.03), 3.0, "pedestrian",
                             l=0.5, w=0.4, h=1.7)); did += 1
    return pd.DataFrame(rows, columns=DET_COLS)


def test_pedestrian_beside_vehicle_not_merged():
    dets = _ped_beside_car()
    mg = {"max_coast_frames": 12}                    # as in configs/tracking.yaml
    _, st, sm = run(dets, {"management": mg})
    hit = st[st.det_id >= 0].merge(dets[["det_id", "cls"]], on="det_id")
    mixed = hit.groupby("track_id").cls.nunique()
    assert (mixed == 1).all(), hit.groupby("track_id").cls.value_counts()
    car_tracks = hit[hit.cls == "car"].track_id.unique()
    assert len(car_tracks) == 1                      # car keeps its ID through the occlusion
    # sanity: without the class gate (and without size compensation, which also shifts the small
    # pedestrian box away) the pedestrian is captured by the coasting car track
    _, st2, _ = run(dets, {"management": mg, "class_gate": {"incompatible": []},
                           "reference_point": {"mode": "centre"}})
    hit2 = st2[st2.det_id >= 0].merge(dets[["det_id", "cls"]], on="det_id")
    assert (hit2.groupby("track_id").cls.nunique() > 1).any()


def test_stopped_vehicle_keeps_track_through_gap():
    """Vehicle decelerates, stands at the gate, is not detected for 2 s, then drives off."""
    rows, did = [], 0
    x = 0.0
    for f in range(90):
        t = f * 0.1 + 0.05
        v = 6.0 if f < 15 else (0.0 if f < 65 else 4.0)
        if f:
            x += v * 0.1
        if not (30 <= f < 50):
            rows.append(_row(f, t, did, 5 + x, -3.0, "car")); did += 1
    dets = pd.DataFrame(rows, columns=DET_COLS)
    _, st, sm = run(dets, {"management": {"max_coast_frames": 12}})
    assert sm.confirmed.sum() == 1 and st[st.det_id >= 0].track_id.nunique() == 1


def test_cls_votes_and_group_hint():
    import json
    dets, _ = synth(seed=1)
    dets.loc[dets.l < 1, "cls"] = "pedestrian"          # object C is pedestrian-sized
    _, st, sm = run(dets)
    for _, r in sm.iterrows():
        v = json.loads(r.cls_votes)
        assert sum(v.values()) == r.n_hits
    conf = sm[sm.confirmed]
    assert set(conf.group_hint) == {"motor_vehicle", "non_motorized"}
    assert T.group_hint({"pedestrian": 5, "two_wheeler": 5}) == "unknown"
    assert T.group_hint({"two_wheeler": 7, "unknown": 3}) == "motor_vehicle"
    assert T.group_hint({}) == "unknown"
