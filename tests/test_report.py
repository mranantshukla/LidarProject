"""Tests for A7 report / visualization helpers (synthetic data)."""
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lidartg import report as rp  # noqa: E402
from lidartg import report_viz as rv  # noqa: E402


def test_box_corners_axis_aligned_and_rotated():
    c = rv.box_corners_xy(10, 2, 4, 2, 0.0)
    assert np.allclose(c[:, 0].min(), 8) and np.allclose(c[:, 0].max(), 12)
    assert np.allclose(c[:, 1].min(), 1) and np.allclose(c[:, 1].max(), 3)
    r = rv.box_corners_xy(0, 0, 4, 2, math.pi / 2)
    assert np.allclose(np.abs(r[:, 1]).max(), 2) and np.allclose(np.abs(r[:, 0]).max(), 1)


def test_match_crossings_one_to_one():
    pairs, um, ua = rp.match_crossings([1.0, 5.0, 9.0], [1.4, 5.2, 5.6, 20.0], tol=1.0)
    assert pairs == [(0, 0), (1, 1)]
    assert um == [2] and ua == [2, 3]


def test_compare_interval_counts_and_scope():
    auto = pd.DataFrame({"t_cross": [100 + 2.0, 100 + 4.1, 100 + 7.0, 100 + 50.0],
                         "direction": ["A", "B", "A", "A"]})
    man = {"id": "I1", "t_start_s": 0, "t_end_s": 30, "manual_counts": {"A": 3, "B": 1},
           "crossings": [{"t_s": 2.2, "direction": "A"}, {"t_s": 7.3, "direction": "A"},
                         {"t_s": 12.0, "direction": "A", "certain": False}, {"t_s": 4.0, "direction": "B"}]}
    r = rp.compare_interval(man, auto, t0=100.0)
    a = r["per_direction"]["A"]
    assert a["manual"] == 3 and a["automatic"] == 2 and a["matched"] == 2
    assert a["missed_by_auto"] == [12.0] and a["manual_uncertain"] == 1
    s = rp.summarize_comparison([r])
    assert s["manual"] == 4 and s["automatic"] == 3 and s["matched"] == 3
    assert abs(s["count_accuracy_pct"] - 75.0) < 1e-9
    assert "ONLY" in s["scope"]


def test_missing_inputs_render_as_not_available():
    m = rp.load("outputs/__does_not_exist__.json")
    assert not m and "not available" in str(m)
    assert rp.fmt(m).startswith("not available")
    assert rp.fmt(float("nan")) == "not available"
    assert rp.get(m, "a", "b", default=None) is None
    t = rp.md_table([{"a": 1, "b": 2.345}])
    assert "| 1 | 2.35 |" in t


def test_md_to_html_embeds_images(tmp_path):
    import matplotlib.pyplot as plt
    fig = plt.figure(figsize=(1, 1))
    fig.savefig(tmp_path / "x.png")
    plt.close(fig)
    html = rp.md_to_html("# T\n\n![a](x.png)\n\n| a |\n|---|\n| 1 |\n", tmp_path)
    assert "data:image/png;base64," in html and "<table>" in html


def test_outputs_tolerates_missing_and_gaps(monkeypatch):
    o = rv.Outputs()
    monkeypatch.setattr(rv, "read_csv_opt", lambda rel: None)
    monkeypatch.setattr(rv, "read_json_opt", lambda rel: None)
    o2 = rv.Outputs()
    assert o2.detections_at(5) == [] and o2.tracks_at(5) == []
    # computed gaps along a road axis (no A6 gap file)
    o2._c["road_model"] = {"axis": [1.0, 0.0], "origin": [0, 0]}
    trk = [dict(id=1, x=0.0, y=0.0, l=4.0, direction="A", category="Car"),
           dict(id=2, x=10.0, y=0.0, l=4.0, direction="A", category="Car"),
           dict(id=4, x=5.0, y=0.0, l=0.5, direction="A", category="Pedestrian"),
           dict(id=3, x=5.0, y=3.0, l=4.0, direction="B", category="Car")]
    g = o2.gaps_at(5, trk)
    assert len(g) == 1 and abs(g[0]["gap"] - 6.0) < 1e-9 and g[0]["src"] == "viz"
    assert o is not None


def test_bev_render_synthetic(tmp_path):
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots()
    rv.setup_bev_axes(ax, {"x_lim": [0, 20], "y_lim": [-10, 10]}, "t")
    rv.draw_points(ax, np.random.default_rng(0).uniform(0, 5, (100, 3)))
    rv.draw_boxes(ax, [dict(kind="trk", id=3, x=5, y=1, l=4, w=2, yaw=0.3, label="#3 car A 30 km/h")])
    rv.draw_road(ax, {"axis": [0.94, -0.34], "origin": [0, 0], "counting_line_s": 5.0,
                      "observation_zone": {"s_min": -5, "s_max": 30, "d_min": -4, "d_max": 4}})
    fig.savefig(tmp_path / "b.png")
    plt.close(fig)
    assert (tmp_path / "b.png").stat().st_size > 1000


def test_groups_and_direction_labels():
    cfg = {"road_user_groups": {"motor_vehicle": ["Car", "Two-wheeler"], "non_motorized": ["Bicycle", "Pedestrian"],
                                "unknown": ["Uncertain"]}}
    assert rp.group_of("Car", cfg) == "motor_vehicle" and rp.group_of("Bicycle", cfg) == "non_motorized"
    assert rp.group_of("Spaceship", cfg) == "unknown"
    assert rp.direction_label("A", {}) == "Direction A (entry/exit mapping unconfirmed)"
    rm = {"entry_exit": {"entry_direction": "B", "exit_direction": "A", "status": "confirmed"}}
    assert rp.direction_label("A", rm) == "Direction A (exit, confirmed)"


def test_compare_interval_by_group():
    auto = pd.DataFrame({"t_cross": [2.0, 5.0], "direction": ["B", "B"],
                         "road_user_group": ["motor_vehicle", "non_motorized"]})
    man = {"id": "I", "t_start_s": 0, "t_end_s": 10, "manual_counts": {"A": 0, "B": 2},
           "crossings": [{"t_s": 2.1, "direction": "B", "group": "motor_vehicle"},
                         {"t_s": 5.2, "direction": "B", "group": "motor_vehicle"}]}
    r = rp.compare_interval(man, auto)["per_direction"]["B"]
    assert r["by_group"]["motor_vehicle"] == {"manual": 2, "automatic": 1}
    assert r["matched_group_agreement"] == {"n_compared": 2, "same_group": 1}
