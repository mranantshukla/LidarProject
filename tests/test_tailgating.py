"""Synthetic tests for lidartg.tailgating (headway / gap / event logic)."""
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lidartg import tailgating as tg  # noqa: E402
from lidartg.common import load_config  # noqa: E402

CFG = load_config("tailgating")
M = CFG["measurement"]
EV = {**CFG["events"], "occlusion_overlap_frac": M["occlusion_overlap_frac"]}
ANG = math.radians(30.0)
AX = np.array([math.cos(ANG), math.sin(ANG)])
ROAD = tg.RoadModel.from_dict({
    "axis": AX.tolist(), "lateral": [-AX[1], AX[0]], "origin": (8 * np.array([-AX[1], AX[0]])).tolist(), "counting_line_s": 0.0,
    "lanes": [{"id": "A1", "direction": "A", "d_min": 0.0, "d_max": 3.5},
              {"id": "A2", "direction": "A", "d_min": 3.5, "d_max": 7.0},
              {"id": "B1", "direction": "B", "d_min": -3.5, "d_max": 0.0}],
    "observation_zone": {"s_min": -20, "s_max": 20, "d_min": -4, "d_max": 7}})


def make_track(tid, direction, s_of_t, d_of_t, v_of_t, l, w=1.8, t0=0.0, t1=4.0, toff=0.0, coast=()):
    """States at 10 Hz with per-object time offset `toff` inside the frame (sensor reads 95.7 ms)."""
    rows = []
    sig = 1 if direction == "A" else -1
    for f in range(int(round(t0 * 10)), int(round(t1 * 10)) + 1):
        t = f * 0.1 + toff
        s, d, v = s_of_t(t), d_of_t(t), v_of_t(t)
        x, y = ROAD.to_xy(s, d)
        vx, vy = sig * v * AX
        heading = math.atan2(vy, vx)
        rows.append({"track_id": tid, "frame": f, "t": t, "x": float(x), "y": float(y), "z": 0.8,
                     "vx": vx, "vy": vy, "speed": v, "heading": heading, "l": l, "w": w, "h": 1.5,
                     "det_id": -1 if f in coast else 1000 * tid + f, "state": "confirmed", "n_hits": f})
    return pd.DataFrame(rows)


def run(states, directions, cats=None):
    st = tg.vehicle_states(states, ROAD, directions, M)
    lens = tg.robust_lengths(st, cats or {}, M)
    st, changes = tg.add_front_and_lanes(st, lens, ROAD, M)
    grid = tg.resample(st, M["grid_dt_s"], M["max_interp_gap_s"])
    ts = tg.pair_timeseries(grid, ROAD, M, confirmed=set(directions))
    src = dict(zip(lens["track_id"], lens["length_source"]))
    ev = tg.flag_events(ts, EV, M["grid_dt_s"], src)
    return st, lens, changes, grid, ts, ev


def following(gap, v=15.0, Ll=4.5, Lf=4.4, dur=4.0, toff_l=0.0, toff_f=0.0, d=1.75, vf=None, direction="A"):
    vf = v if vf is None else vf
    sig = 1 if direction == "A" else -1
    # leader front at p = -10 + v t ; follower front = leader front - Ll - gap(t)
    lead = make_track(1, direction, lambda t: sig * (-10 + v * t - Ll / 2), lambda t: d, lambda t: v, Ll, t1=dur, toff=toff_l)
    fol = make_track(2, direction, lambda t: sig * (-10 + v * t - Ll - gap + (vf - v) * t - Lf / 2), lambda t: d,
                     lambda t: vf, Lf, t1=dur, toff=toff_f)
    return pd.concat([lead, fol], ignore_index=True)


def test_road_roundtrip():
    s, d = ROAD.to_sd(*ROAD.to_xy(np.array([3.0, -5.0]), np.array([1.0, 2.0])))
    assert np.allclose(s, [3, -5]) and np.allclose(d, [1, 2])


def test_known_gap_and_event():
    states = following(gap=10.0)
    st, lens, _, grid, ts, ev = run(states, {1: "A", 2: "A"}, {1: "car", 2: "car"})
    assert set(ts["lead_id"]) == {1} and set(ts["follow_id"]) == {2}
    assert np.allclose(ts["gap_m"], 10.0, atol=0.05)
    assert np.allclose(ts["f2f_m"], 14.5, atol=0.05)
    assert np.allclose(ts["time_gap_s"], 10 / 15, atol=0.01)
    assert np.allclose(ts["rel_speed_mps"], 0.0, atol=1e-6)
    assert ts["ttc_s"].isna().all()                       # no closing -> no TTC
    assert len(ev) == 1
    e = ev.iloc[0]
    assert e["lead_id"] == 1 and e["follow_id"] == 2 and e["severity"] == "high"
    assert e["duration_s"] >= 3.9 and e["confidence"] > 0.9


def test_large_gap_no_event():
    _, _, _, _, ts, ev = run(following(gap=30.0), {1: "A", 2: "A"}, {1: "car", 2: "car"})
    assert np.allclose(ts["time_gap_s"], 2.0, atol=0.02)
    assert ev.empty


def test_short_overlap_never_flagged():
    # tailgating gap but only 0.5 s observed together -> must not be flagged
    _, _, _, _, ts, ev = run(following(gap=5.0, dur=0.5), {1: "A", 2: "A"}, {1: "car", 2: "car"})
    assert len(ts) >= 3 and (ts["time_gap_s"] < 1.0).all()
    assert ev.empty


def test_queue_excluded():
    _, _, _, _, _, ev = run(following(gap=2.0, v=2.0), {1: "A", 2: "A"}, {1: "car", 2: "car"})
    assert ev.empty


def test_per_object_timestamps_are_aligned():
    # leader read 50 ms later than the follower in every frame: naive frame pairing would be off
    # by v*0.05 = 0.75 m; grid interpolation must remove it.
    states = following(gap=10.0, toff_l=0.06, toff_f=0.01)
    _, _, _, _, ts, _ = run(states, {1: "A", 2: "A"}, {1: "car", 2: "car"})
    assert np.allclose(ts["gap_m"], 10.0, atol=0.05)
    naive = states.pivot_table(index="frame", columns="track_id", values=["x", "y"])
    s1, _ = ROAD.to_sd(naive["x"][1], naive["y"][1])
    s2, _ = ROAD.to_sd(naive["x"][2], naive["y"][2])
    naive_gap = (s1 + 2.25) - (s2 + 2.2) - 4.5
    assert abs(np.nanmedian(naive_gap) - 10.0) > 0.5   # confirms the effect is real


def test_direction_b_signs():
    states = following(gap=8.0, direction="B", d=-1.75)
    _, _, _, _, ts, ev = run(states, {1: "B", 2: "B"}, {1: "car", 2: "car"})
    assert set(ts["lead_id"]) == {1}
    assert (ts["follow_v"] > 0).all()
    assert np.allclose(ts["gap_m"], 8.0, atol=0.05)
    assert len(ev) == 1 and ev.iloc[0]["direction"] == "B"


def test_closing_scenario_ttc():
    states = following(gap=30.0, v=12.0, vf=20.0, dur=2.0)
    _, _, _, _, ts, ev = run(states, {1: "A", 2: "A"}, {1: "car", 2: "car"})
    assert np.allclose(ts["rel_speed_mps"], 8.0, atol=1e-6)
    exp = (30 - 8 * ts["t"]) / 8.0
    ok = ts["ttc_s"].notna()
    assert ok.all()
    assert np.allclose(ts.loc[ok, "ttc_s"], exp[ok], atol=0.02)
    # gap shrinks 30 -> 14 m at 20 m/s: time gap < 1 s only for the last 0.75 s -> no sustained event
    assert ev.empty


def test_lane_change_breaks_pair():
    lead = make_track(1, "A", lambda t: -10 + 15 * t, lambda t: 1.75 if t < 2.0 else 5.25, lambda t: 15.0, 4.5, t1=4.0)
    fol = make_track(2, "A", lambda t: -10 + 15 * t - 4.5 - 8.0, lambda t: 1.75, lambda t: 15.0, 4.5, t1=4.0)
    st, _, changes, _, ts, _ = run(pd.concat([lead, fol]), {1: "A", 2: "A"}, {1: "car", 2: "car"})
    assert len(changes) == 1 and changes.iloc[0]["track_id"] == 1
    assert changes.iloc[0]["from"] == "A1" and changes.iloc[0]["to"] == "A2"
    assert abs(changes.iloc[0]["t"] - 2.0) < 0.15
    assert ts["t"].max() < 2.05                       # paired only while in the same lane


def test_lane_flicker_suppressed():
    lane = np.array(["A1"] * 10 + ["A2"] * 2 + ["A1"] * 10, dtype=object)
    sm, ch = tg.smooth_lanes(np.arange(22) * 0.1, lane, 0.5)
    assert (sm == "A1").all() and ch == []


def test_nearest_ahead_with_three_vehicles():
    a = make_track(1, "A", lambda t: -5 + 15 * t, lambda t: 1.75, lambda t: 15.0, 4.5)
    b = make_track(2, "A", lambda t: -5 + 15 * t - 15, lambda t: 1.75, lambda t: 15.0, 4.5)
    c = make_track(3, "A", lambda t: -5 + 15 * t - 30, lambda t: 1.75, lambda t: 15.0, 4.5)
    _, _, _, _, ts, _ = run(pd.concat([a, b, c]), {1: "A", 2: "A", 3: "A"})
    assert set(zip(ts["lead_id"], ts["follow_id"])) == {(1, 2), (2, 3)}


def test_lengths_and_bounds():
    states = pd.concat([make_track(1, "A", lambda t: 15 * t, lambda t: 1.75, lambda t: 15.0, 2.0),   # partial view of a car
                        make_track(2, "A", lambda t: 15 * t - 20, lambda t: 1.75, lambda t: 15.0, 4.2)])
    st = tg.vehicle_states(states, ROAD, {1: "A", 2: "A"}, M)
    lens = tg.robust_lengths(st, {1: "car", 2: "car"}, M).set_index("track_id")
    assert lens.loc[1, "length_source"] == "raised_to_class_min" and lens.loc[1, "length_m"] == pytest.approx(3.4)
    assert lens.loc[2, "length_source"] == "measured" and lens.loc[2, "length_m"] == pytest.approx(4.2, abs=1e-6)


def test_crossings_and_sequential_headway():
    states = following(gap=10.0, v=15.0, dur=3.0)
    st = tg.vehicle_states(states, ROAD, {1: "A", 2: "A"}, M)
    lens = tg.robust_lengths(st, {1: "car", 2: "car"}, M)
    st, _ = tg.add_front_and_lanes(st, lens, ROAD, M)
    cr = tg.front_crossings(st, ROAD.counting_line_s, M["max_interp_gap_s"])
    assert len(cr) == 2
    # leader front crosses s=0 at t=10/15; follower front 14.5 m behind -> headway 14.5/15
    seq = tg.sequential_pairs(cr, M)
    assert len(seq) == 1
    r = seq.iloc[0]
    assert r["headway_s"] == pytest.approx(14.5 / 15, abs=0.01)
    assert r["time_gap_inferred_s"] == pytest.approx(10 / 15, abs=0.01)
    assert r["gap_inferred_m"] == pytest.approx(10.0, abs=0.1)
    cand = tg.crossing_candidates(seq, EV, {}, sim_pairs=set())
    assert len(cand) == 1 and cand.iloc[0]["confidence"] <= EV["crossing_candidate_max_confidence"]
    assert tg.crossing_candidates(seq, EV, {}, sim_pairs={(1, 2)}).empty


def test_coasting_lowers_confidence_and_can_block():
    states = following(gap=10.0)
    coast = states["track_id"].eq(2) & states["frame"].between(5, 35)
    states.loc[coast, "det_id"] = -1
    _, _, _, _, _, ev = run(states, {1: "A", 2: "A"}, {1: "car", 2: "car"})
    # most of the run is coasting -> observed fraction below min_observed_frac -> not flagged
    assert ev.empty


def test_occlusion_geometry():
    # B directly behind A along the sensor's line of sight -> fully covered
    f = tg.occlusion_overlap(np.array([5.0]), np.array([0.0]), np.array([1.0]), np.array([2.0]),
                             np.array([10.0]), np.array([0.0]), np.array([1.0]), np.array([1.0]),
                             tg.RoadModel.from_dict({"axis": [1, 0]}))
    assert f[0] == pytest.approx(1.0)


# ---------------------------------------------------------------- end-to-end script on synthetic inputs
def test_script_end_to_end_synthetic(tmp_path, monkeypatch):
    import importlib.util
    import json as _json
    from lidartg import paths, status

    root = tmp_path / "proj"
    for name in ("PROJECT_ROOT",):
        monkeypatch.setattr(paths, name, root)
    for name, sub in (("DATA", "data"), ("OUTPUTS", "outputs"), ("LOGS", "logs")):
        monkeypatch.setattr(paths, name, root / sub)
    monkeypatch.setattr(status, "STATUS_FILE", tmp_path / "project_status.json")
    monkeypatch.setattr(status, "LOCK_FILE", tmp_path / "project_status.lock")
    monkeypatch.setattr(status, "ACTIVITY_LOG", tmp_path / "activity.jsonl")
    ta = root / "outputs" / "traffic_analytics"
    tr = root / "outputs" / "tracking"
    ta.mkdir(parents=True)
    tr.mkdir(parents=True)
    rm = {"axis": AX.tolist(), "lateral": [-AX[1], AX[0]], "origin": (8 * np.array([-AX[1], AX[0]])).tolist(),
          "counting_line_s": 0.0, "lanes": [{"id": "A1", "direction": "A", "d_min": 0.0, "d_max": 3.5},
                                            {"id": "B1", "direction": "B", "d_min": -3.5, "d_max": 0.0}],
          "direction_labels": {"A": "northbound", "B": "southbound"},
          "observation_zone": {"s_min": -15, "s_max": 15, "d_min": -4, "d_max": 4}}
    (ta / "road_model.json").write_text(_json.dumps(rm))
    tracks, dirs = [], {}
    tid = 1
    rng = np.random.default_rng(0)
    for k in range(6):   # direction A: platoon with 8 m gaps in pairs, otherwise spaced
        t0 = 2.0 * k
        gap = 8.0 if k % 2 else 40.0
        tracks.append(make_track(tid, "A", lambda t, t0=t0: -15 + 12 * (t - t0) + (0 if True else 0), lambda t: 1.75,
                                 lambda t: 12.0, 4.4, t0=t0, t1=t0 + 2.5, toff=rng.uniform(0, 0.09)))
        dirs[tid] = "A"
        tid += 1
    for k in range(4):   # direction B
        t0 = 3.0 * k
        tracks.append(make_track(tid, "B", lambda t, t0=t0: 15 - 10 * (t - t0), lambda t: -1.75, lambda t: 10.0, 4.4,
                                 t0=t0, t1=t0 + 3.0, toff=rng.uniform(0, 0.09)))
        dirs[tid] = "B"
        tid += 1
    # one tailgating pair in A (gap 6 m at 12 m/s -> 0.5 s) seen together 2.5 s
    tracks.append(make_track(tid, "A", lambda t: -10 + 12 * (t - 20), lambda t: 1.75, lambda t: 12.0, 4.4, t0=20, t1=22.5))
    dirs[tid] = "A"
    tracks.append(make_track(tid + 1, "A", lambda t: -10 + 12 * (t - 20) - 10.4, lambda t: 1.75, lambda t: 12.0, 4.4, t0=20, t1=22.5))
    dirs[tid + 1] = "A"
    # a bicycle with a motor vehicle 3 m behind it (context only) and a pedestrian, both direction A
    bike, car = tid + 2, tid + 3
    tracks.append(make_track(bike, "A", lambda t: -10 + 4 * (t - 30), lambda t: 1.75, lambda t: 4.0, 1.8, t0=30, t1=33))
    tracks.append(make_track(car, "A", lambda t: -10 + 4 * (t - 30) - 5.0, lambda t: 1.75, lambda t: 4.0, 4.4, t0=30, t1=33))
    tracks.append(make_track(car + 1, "A", lambda t: -5 + 1.2 * (t - 30), lambda t: 2.0, lambda t: 1.2, 0.6, t0=30, t1=33))
    dirs.update({bike: "A", car: "A", car + 1: "A"})
    cats = {k: "Car" for k in dirs}
    cats.update({bike: "Bicycle", car + 1: "Pedestrian"})
    groups = {k: ("non_motorized" if cats[k] in ("Bicycle", "Pedestrian") else "motor_vehicle") for k in dirs}
    states = pd.concat(tracks, ignore_index=True)
    states.to_csv(tr / "track_states.csv", index=False)
    pd.DataFrame({"track_id": list(dirs), "confirmed": True}).to_csv(tr / "tracks_summary.csv", index=False)
    pd.DataFrame({"track_id": list(dirs), "direction": list(dirs.values()), "lane": 0}).to_csv(ta / "track_direction.csv", index=False)
    pd.DataFrame({"track_id": list(dirs), "category": [cats[k] for k in dirs],
                  "road_user_group": [groups[k] for k in dirs]}).to_csv(ta / "vehicle_classes.csv", index=False)
    pd.DataFrame({"track_id": list(dirs), "direction": list(dirs.values())}).to_csv(ta / "crossing_events.csv", index=False)

    spec = importlib.util.spec_from_file_location("s14", ROOT / "scripts" / "14_tailgating_analysis.py")
    sys.path.insert(0, str(ROOT / "scripts"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.main()
    out = root / "outputs" / "tailgating_events"
    summ = _json.loads((out / "summary.json").read_text())
    assert summ["preliminary"] is True
    assert summ["n_events"] == 1
    ev = pd.read_csv(out / "events.csv")
    sus = ev[ev["evidence"] == "sustained_tracking"].iloc[0]
    assert (sus["lead_id"], sus["follow_id"]) == (tid, tid + 1)
    assert abs(sus["mean_gap_m"] - 6.0) < 0.1
    for f in ("pairs.csv", "gap_timeseries.csv", "events.json"):
        assert (out / f).exists()
    st = status.read()
    tgs = st["stats"]["tailgating"]
    for key in ("tracked_vehicles", "n_pairs", "n_events", "vehicles_per_direction", "preliminary", "note",
                "thresholds", "headway_hist", "spacing_stats", "events"):
        assert key in tgs
    assert st["phases"]["14"]["status"] == "COMPLETED", st["phases"]["14"]["checks"]
    assert (root / "outputs" / "visualizations" / "14_pairs_spatial.png").exists()
    ts = pd.read_csv(out / "gap_timeseries.csv")
    assert not ts["lead_id"].isin([bike, car + 1]).any() and not ts["follow_id"].isin([bike, car + 1]).any()
    ctx = pd.read_csv(out / "context_motor_behind_bicycle.csv")
    assert list(zip(ctx["lead_id"], ctx["follow_id"])) == [(bike, car)]
    assert summ["entry_exit"]["labels"]["A"]["status"] == "unconfirmed"
    assert "unconfirmed" in summ["vehicles_per_direction"].__repr__()


def _run_tagged(states, directions, gate=None, slow=2.0):
    st = tg.vehicle_states(states, ROAD, directions, M)
    lens = tg.robust_lengths(st, {k: "Two-wheeler" for k in directions}, M)
    st, _ = tg.add_front_and_lanes(st, lens, ROAD, M)
    grid = tg.resample(st, M["grid_dt_s"], M["max_interp_gap_s"])
    ts = tg.pair_timeseries(grid, ROAD, M, confirmed=set(directions))
    ts = tg.tag_traffic_state(ts, slow, gate)
    ev = tg.flag_events(ts, {**EV, "min_follower_speed_mps": 3.0}, M["grid_dt_s"], {})
    return ts, ev


def test_side_by_side_riders_not_paired_and_follower_pairs_within_tolerance():
    # two scooters side by side (lateral 1.8 m apart, same s); a third directly behind rider 2 (in line)
    r1 = make_track(1, "A", lambda t: -10 + 8 * t, lambda t: 0.8, lambda t: 8.0, 1.8)
    r2 = make_track(2, "A", lambda t: -10 + 8 * t + 0.3, lambda t: 2.6, lambda t: 8.0, 1.8)
    r3 = make_track(3, "A", lambda t: -10 + 8 * t - 5.0, lambda t: 0.8, lambda t: 8.0, 1.8)
    ts, ev = _run_tagged(pd.concat([r1, r2, r3]), {1: "A", 2: "A", 3: "A"})
    pairs = set(zip(ts["lead_id"], ts["follow_id"]))
    assert (1, 2) not in pairs and (2, 1) not in pairs          # beyond lateral tolerance
    assert pairs == {(1, 3)}                                    # skips laterally distant rider 2
    assert (ts["configuration"] == "in_line").all()


def test_staggered_pair_tagged_and_overlap_never_flagged():
    a = make_track(1, "A", lambda t: -10 + 8 * t, lambda t: 1.0, lambda t: 8.0, 1.8)
    b = make_track(2, "A", lambda t: -10 + 8 * t - 3.8, lambda t: 1.7, lambda t: 8.0, 1.8)   # 2 m gap, 0.7 m offset
    ts, ev = _run_tagged(pd.concat([a, b]), {1: "A", 2: "A"})
    assert (ts["configuration"] == "staggered").all()
    assert len(ev) == 1 and ev.iloc[0]["configuration"] == "staggered" and "STAGGERED" in ev.iloc[0]["reason"]
    c = make_track(3, "A", lambda t: -10 + 8 * t - 1.0, lambda t: 1.7, lambda t: 8.0, 1.8)   # overlapping
    ts, ev = _run_tagged(pd.concat([a, c]), {1: "A", 3: "A"})
    assert (ts["configuration"] == "side_by_side").all() and ev.empty


def test_queued_and_gate_zone_measured_but_not_flagged():
    st = following(gap=1.5, v=1.5)                          # crawling queue, 1 s time gap
    ts, ev = _run_tagged(st, {1: "A", 2: "A"})
    assert len(ts) > 10 and (ts["traffic_state"] == "queued").all() and ev.empty
    st = following(gap=4.0, v=8.0)                          # 0.5 s time gap, moving, but inside gate zone
    ts, ev = _run_tagged(st, {1: "A", 2: "A"}, gate={"s_min": -100, "s_max": 100})
    assert (ts["traffic_state"] == "gate_zone").all() and ev.empty
    ts, ev = _run_tagged(st, {1: "A", 2: "A"})
    assert (ts["traffic_state"] == "moving").all() and len(ev) == 1


def test_entry_exit_labels():
    import importlib.util
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("s14b", ROOT / "scripts" / "14_tailgating_analysis.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    lab, _ = mod.entry_exit_labels({}, {"direction_mapping": {"entry_direction": None, "gate_side": None}})
    assert lab["A"]["status"] == "unconfirmed" and "unconfirmed" in lab["A"]["label"]
    lab, _ = mod.entry_exit_labels({"entry_exit": {"gate_side": "+s", "status": "unconfirmed"}}, {})
    assert lab["A"]["role"] == "exit" and lab["B"]["role"] == "entry" and "unconfirmed" in lab["A"]["label"]
    lab, _ = mod.entry_exit_labels({"entry_exit": {"entry_direction": "A", "status": "confirmed"}}, {})
    assert lab["A"]["label"] == "Direction A (ENTRY)" and lab["B"]["role"] == "exit"


def test_lateral_skips_and_negative_gap_crossings_reported():
    r1 = make_track(1, "A", lambda t: -10 + 8 * t, lambda t: 0.8, lambda t: 8.0, 1.8)
    r2 = make_track(2, "A", lambda t: -10 + 8 * t - 0.5, lambda t: 2.6, lambda t: 8.0, 1.8)   # side by side, 1.8 m apart
    st = tg.vehicle_states(pd.concat([r1, r2]), ROAD, {1: "A", 2: "A"}, M)
    lens = tg.robust_lengths(st, {}, M)
    st, _ = tg.add_front_and_lanes(st, lens, ROAD, M)
    grid = tg.resample(st, M["grid_dt_s"], M["max_interp_gap_s"])
    sk = tg.lateral_skips(grid, M)
    assert len(sk) > 10 and set(zip(sk["ahead_id"], sk["behind_id"])) == {(1, 2)}
    cr = tg.front_crossings(st, 0.0, M["max_interp_gap_s"])
    seq = tg.sequential_pairs(cr, M)
    assert seq.empty and len(seq.attrs["lateral_skipped"]) == 1
    # in line but overlapping at the line (0.3 m offset, follower 0.5 m behind leader front) -> not following
    r3 = make_track(3, "A", lambda t: -10 + 8 * t - 0.5, lambda t: 1.1, lambda t: 8.0, 1.8)
    st = tg.vehicle_states(pd.concat([r1, r3]), ROAD, {1: "A", 3: "A"}, M)
    lens = tg.robust_lengths(st, {}, M)
    st, _ = tg.add_front_and_lanes(st, lens, ROAD, M)
    seq = tg.sequential_pairs(tg.front_crossings(st, 0.0, M["max_interp_gap_s"]), M)
    assert len(seq) == 1 and not bool(seq.iloc[0]["following"]) and seq.iloc[0]["gap_inferred_m"] < 0
