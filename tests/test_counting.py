import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from lidartg import classify, counting, road  # noqa: E402
import a5_synth as syn  # noqa: E402

CCFG = yaml.safe_load(open(ROOT / "configs" / "counting.yaml", encoding="utf-8"))
KCFG = yaml.safe_load(open(ROOT / "configs" / "classification.yaml", encoding="utf-8"))


def _setup(st, summ=None):
    base, bsum, _ = syn.scene()
    model, _ = road.fit_road_model(base, bsum, {"road": {}})
    dirs = road.classify_directions(st, model, road.DirParams())
    cls = classify.classify_tracks(st, KCFG)
    return model, dirs, cls


def test_counts_match_truth():
    st, summ, truth = syn.scene()
    model, dirs, cls = _setup(st)
    ev, diag = counting.count_crossings(st, model, dirs, cls, CCFG)
    assert len(ev) == 40
    tab = counting.count_table(ev, KCFG["categories"]).set_index("Vehicle Category")
    assert tab.loc["Total", "Direction A"] == 20 and tab.loc["Total", "Direction B"] == 20
    for tid, d, cat in truth:
        if cat:
            r = ev[ev.track_id == tid].iloc[0]
            assert r.direction == d and r.category == cat
    # stationary not counted
    assert not diag[diag.direction == "stationary"].counted.any()


def test_crossing_time_interpolated():
    st = syn.make_vehicle(1, "A", -2, 0.0, 10.0, s_range=(-20, 20), noise=0.0)
    base, bsum, _ = syn.scene()
    model, _ = road.fit_road_model(base, bsum, {"road": {}})
    model = dict(model, counting_line_s=0.33)
    dirs = road.classify_directions(st, model, road.DirParams())
    ev, _ = counting.count_crossings(st, model, dirs, None, CCFG)
    assert len(ev) == 1
    # s(t) = -20 + 10*(t-0.05) relative to the synthetic origin; account for model origin offset
    s, _ = road.project(st[["x", "y"]].to_numpy(), model)
    t_true = np.interp(0.33, s, st.t)
    assert abs(ev.t_cross[0] - t_true) < 1e-6
    assert abs(ev.speed_mps[0] - 10) < 0.2


def test_jitter_at_line_counted_once():
    st = syn.make_vehicle(1, "B", 2, 0.0, 5.0, noise=0.0)
    base, bsum, _ = syn.scene()
    model, _ = road.fit_road_model(base, bsum, {"road": {}})
    s, _ = road.project(st[["x", "y"]].to_numpy(), model)
    # add +-0.4 m oscillation everywhere -> multiple raw sign changes near the line
    u = np.array(model["axis"])
    osc = 0.4 * np.sin(np.arange(len(st)) * 2.5)
    st = st.assign(x=st.x + osc * u[0], y=st.y + osc * u[1])
    dirs = road.classify_directions(st, model, road.DirParams())
    cfg = dict(CCFG, crossing=dict(CCFG["crossing"], smooth_win=1))
    ev, _ = counting.count_crossings(st, model, dirs, None, cfg)
    assert len(ev) == 1


def test_fragment_near_line_merged_and_counted_once():
    base, bsum, _ = syn.scene()
    model, _ = road.fit_road_model(base, bsum, {"road": {}})
    s0 = model["counting_line_s"]
    # same vehicle, ID switch right at the line with a 0.3 s gap (no observed crossing by either)
    a = syn.make_vehicle(1, "A", -2, 0.0, 10.0, s_start=-20, s_end=s0 - 0.3 + 0.0, noise=0.0)
    t_end = a.t.max()
    b = syn.make_vehicle(2, "A", -2, t_end + 0.25, 10.0, s_start=s0 - 0.3 + 3.5, s_end=20, noise=0.0)
    st = pd.concat([a, b], ignore_index=True)
    dirs = road.classify_directions(st, model, road.DirParams())
    ev, diag = counting.count_crossings(st, model, dirs, None, CCFG)
    assert len(ev) == 1 and ev.n_fragments[0] == 2
    # without linking: missed
    ev2, _ = counting.count_crossings(st, model, dirs, None, dict(CCFG, linking={"enabled": False}))
    assert len(ev2) == 0


def test_duplicate_tracks_suppressed_and_opposite_not_linked():
    base, bsum, _ = syn.scene()
    model, _ = road.fit_road_model(base, bsum, {"road": {}})
    a = syn.make_vehicle(1, "A", -2, 0.0, 10.0, noise=0.0)
    dup = syn.make_vehicle(2, "A", -2.3, 0.0, 10.0, noise=0.0)       # over-segmented twin
    other = syn.make_vehicle(3, "B", 2.0, 0.0, 10.0, noise=0.0)      # opposite direction, same time
    st = pd.concat([a, dup, other], ignore_index=True)
    dirs = road.classify_directions(st, model, road.DirParams())
    ev, _ = counting.count_crossings(st, model, dirs, None, CCFG)
    assert sorted(ev.direction) == ["A", "B"]


def test_wall_clock_ist():
    meta = pd.DataFrame({"sensor_ts": [100.0, 100.1], "wall_ts": [1791893100.0, 1791893100.1], "usable": True})
    f = counting.make_wall_clock(meta)
    st = syn.make_vehicle(1, "A", -2, 0.0, 10.0)
    st["t"] += 100
    base, bsum, _ = syn.scene()
    model, _ = road.fit_road_model(base, bsum, {"road": {}})
    dirs = road.classify_directions(st, model, road.DirParams())
    ev, _ = counting.count_crossings(st, model, dirs, None, CCFG, wall_fn=f)
    assert ev.wall_time[0].startswith("2026-10-13 17:35:0") and ev.wall_time[0].endswith("IST")


def test_count_table_format():
    ev = pd.DataFrame({"direction": ["A", "A", "B"], "category": ["Car", "Bus", "Car"]})
    tab = counting.count_table(ev, KCFG["categories"])
    assert list(tab.columns) == ["Vehicle Category", "Direction A", "Direction B", "Total"]
    assert list(tab["Vehicle Category"]) == KCFG["categories"] + ["Total"]
    assert tab.iloc[-1].tolist() == ["Total", 2, 1, 3]


def test_grouped_tables_and_entry_exit():
    G = KCFG["groups"]
    ev = pd.DataFrame({"direction": ["A", "A", "B", "B", "A"],
                       "category": ["Two-wheeler", "Pedestrian", "Car", "Uncertain", "Bicycle"]})
    tab = counting.grouped_count_table(ev, G)
    assert tab.iloc[-1][["Direction A", "Direction B", "Total"]].tolist() == [3, 2, 5]
    sub = tab[tab["Vehicle Category"] == "Subtotal non-motorized"].iloc[0]
    assert (sub["Direction A"], sub["Direction B"]) == (2, 0)
    cbg = counting.counts_by_group(ev, G).set_index("group")
    assert cbg.loc["motor_vehicle", "Total"] == 2 and cbg.loc["unknown", "Total"] == 1
    ee = counting.counts_entry_exit(ev, G, {"status": "unconfirmed"})
    assert (ee.status == "unconfirmed").all() and ee.Entry.isna().all()
    ee = counting.counts_entry_exit(ev, G, {"status": "confirmed", "entry_direction": "B", "exit_direction": "A"})
    r = ee.set_index("group").loc["motor_vehicle"]
    assert (r.Entry, r.Exit) == (1, 1)
