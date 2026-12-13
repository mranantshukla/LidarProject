import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from lidartg import road  # noqa: E402
import a5_synth as syn  # noqa: E402

CFG = {"road": {}}


def test_axis_recovered_and_sign_convention():
    st, summ, truth = syn.scene()
    model, diag = road.fit_road_model(st, summ, CFG)
    u = np.array(model["axis"])
    true = syn.axis()
    assert abs(abs(u @ true) - 1) < 1e-3
    assert u[1] < 0                       # convention: +axis toward -y (sensor's right)
    assert np.allclose(model["lateral"], [-u[1], u[0]])
    assert "left -> right" in model["direction_labels"]["A"]


def test_lanes_found_per_direction():
    st, summ, _ = syn.scene()
    model, _ = road.fit_road_model(st, summ, CFG)
    sign = 1 if np.array(model["axis"]) @ syn.axis() > 0 else -1
    for dname in "AB":
        ls = [l for l in model["lanes"] if l["direction"] == dname]
        assert len(ls) == 2, ls
    # lanes of the two directions must not overlap
    lanes = sorted(model["lanes"], key=lambda l: l["d_center"])
    for a, b in zip(lanes[:-1], lanes[1:]):
        assert a["d_max"] <= b["d_min"] + 1e-9
    assert sign == 1


def test_counting_line_inside_observed_range_and_zone():
    st, summ, _ = syn.scene()
    model, _ = road.fit_road_model(st, summ, CFG)
    z = model["observation_zone"]
    assert z["s_min"] < model["counting_line_s"] < z["s_max"]
    assert -10 < model["counting_line_s"] < 10


def test_direction_classification_matches_truth():
    st, summ, truth = syn.scene()
    model, _ = road.fit_road_model(st, summ, CFG)
    df = road.classify_directions(st, model, road.DirParams()).set_index("track_id")
    for tid, dirn, _ in truth:
        assert df.loc[tid, "direction"] == dirn, (tid, df.loc[tid].to_dict())
    assert df.loc[df.direction.isin(["A", "B"]), "lane"].notna().all()


def test_safeguards_short_reversal_lateral():
    st, summ, _ = syn.scene()
    model, _ = road.fit_road_model(st, summ, CFG)
    p = road.DirParams()
    # too short: 2 observations
    short = syn.make_vehicle(900, "A", -2, 0, 10, s_start=0, s_end=1.5)
    assert road.classify_track(short, model, p)["direction"] == "uncertain"
    # reversal: forward 10 m then back 6 m
    a = syn.make_vehicle(901, "A", -2, 0, 5, s_start=-5, s_end=5)
    b = syn.make_vehicle(901, "B", -2, 2.1, 5, s_start=5, s_end=-1)
    rev = pd.concat([a, b], ignore_index=True)
    rev["frame"] = np.arange(len(rev))
    rev["t"] = rev["frame"] * 0.1
    r = road.classify_track(rev, model, p)
    assert r["direction"] == "uncertain" and "reversal" in r["reason"]
    # lateral (crossing the road) motion
    u = np.array(model["axis"]); lat = np.array(model["lateral"])
    o = np.array(model["origin"])
    rows = [dict(track_id=902, frame=k, t=k * 0.1, x=(o + lat * (-8 + 0.4 * k) + u * 0.05 * k)[0],
                 y=(o + lat * (-8 + 0.4 * k) + u * 0.05 * k)[1], speed=4.0, det_id=k) for k in range(40)]
    r = road.classify_track(pd.DataFrame(rows), model, p)
    assert r["direction"] == "uncertain"
    # coasted-only frames don't count as observations
    c = syn.make_vehicle(903, "A", -2, 0, 10, s_start=-10, s_end=10, coast=set(range(2, 100)))
    assert road.classify_track(c, model, p)["direction"] == "uncertain"


def test_axis_with_x_aligned_road():
    # rotate the scene so the road is parallel to +x: sign convention -> +x
    st, summ, _ = syn.scene()
    a = np.radians(-syn.HEADING_DEG)
    R = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
    xy = st[["x", "y"]].to_numpy() @ R.T
    st2 = st.assign(x=xy[:, 0], y=xy[:, 1])
    model, _ = road.fit_road_model(st2, summ, CFG)
    assert model["axis"][0] > 0.98


def test_infer_gate_static_span_and_none():
    st, summ, _ = syn.scene()
    model, _ = road.fit_road_model(st, summ, CFG)
    u, lat, o = (np.array(model[k]) for k in ("axis", "lateral", "origin"))
    z = model["observation_zone"]
    edges = np.arange(z["s_min"], z["s_max"] + 1, 1.0)
    c = 0.5 * (edges[:-1] + edges[1:])
    # a barrier across the road at s = 18 (near the +s end), 1.2 m high
    dd = np.arange(z["d_min"], z["d_max"], 0.1)
    bar = np.array([[*(o + 18.0 * u + d * lat), 1.2] for d in dd])
    span = road.static_span_profile(bar, model, edges, z["d_min"], z["d_max"])
    dirs = road.classify_directions(st, model, road.DirParams())
    stops = road.stop_locations(st, model, dirs)
    trav = road.traversal_speeds(st, model, dirs, np.arange(-20, 21, 10))
    assert not stops.stopped.any()
    gate, side, ev = road.infer_gate(span, c, stops, trav, z)
    assert side == "+s" and 16 < gate["s_min"] < 18 < gate["s_max"]
    gate, side, ev = road.infer_gate(np.zeros_like(span), c, stops, trav, z)
    assert gate is None and side is None and "no gate evidence" in ev[-1]
    ee = road.entry_exit_mapping("+s", "data", ev)
    assert ee["entry_direction"] == "B" and ee["exit_direction"] == "A"
    assert road.entry_exit_mapping(None, "data", ev)["status"] == "unconfirmed"
