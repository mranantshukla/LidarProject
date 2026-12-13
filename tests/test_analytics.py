import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from lidartg import analytics as an  # noqa: E402
from lidartg import road  # noqa: E402
import a5_synth as syn  # noqa: E402


def test_volume_headway_spacing():
    ev = pd.DataFrame({"track_id": [1, 2, 3, 4], "direction": ["A", "A", "B", "A"], "lane": ["A1", "A1", "B1", "A2"],
                       "category": "Car", "t_cross": [1.0, 4.0, 5.0, 40.0], "speed_mps": 10.0})
    vol = an.volume_over_time(ev, 0, 60, 30)
    assert vol.count_A.tolist() == [2, 1] and vol.count_B.tolist() == [1, 0]
    hw = an.headways(ev, "direction")
    assert hw[hw.group == "A"].headway_s.tolist() == [3.0, 36.0]
    hl = an.headways(ev, "lane")
    assert hl.headway_s.tolist() == [3.0]


def test_zone_speeds_and_density():
    st, summ, _ = syn.scene()
    model, _ = road.fit_road_model(st, summ, {"road": {}})
    dirs = road.classify_directions(st, model, road.DirParams())
    zs = an.zone_states(st, model, dirs)
    sp = an.track_zone_speeds(zs)
    true = st.groupby("track_id").speed.first()
    sp = sp.set_index("track_id")
    assert np.allclose(sp.speed_filter_med, true.loc[sp.index], atol=1e-6)
    assert (sp.reliability == "ok").mean() > 0.9
    den = an.density_per_frame(zs, model["observation_zone"])
    assert den.n_total.max() >= 1
    # two vehicles in the same lane one behind the other -> spacing ~ 30 m
    a = syn.make_vehicle(1, "A", -2, 0.0, 10.0, noise=0.0)
    b = syn.make_vehicle(2, "A", -2, 3.0, 10.0, noise=0.0)
    s2 = pd.concat([a, b], ignore_index=True)
    d2 = road.classify_directions(s2, model, road.DirParams())
    sp2 = an.spacings(an.zone_states(s2, model, d2), {1: 4.0, 2: 4.0})
    assert len(sp2) and np.allclose(sp2.spacing_m.median(), 30.0, atol=0.6)
    assert np.allclose(sp2.gap_m_approx.median(), 26.0, atol=0.6)
    assert (sp2.lead_track == 1).all()


def test_queue_detection():
    # two vehicles of direction A stop one behind the other (gap 3 m) for 4 s, then leave
    zones = {"approach_A": {"s_min": -20, "s_max": 0}, "approach_B": {"s_min": 0, "s_max": 20}}
    rows = []
    for k in range(80):
        t = k * 0.1
        for tid, s0 in ((1, -5.0), (2, -12.0)):
            s = s0 if t < 4 else s0 + 8 * (t - 4)
            rows.append(dict(frame=k, t=t, track_id=tid, direction="A", s=s, d=2.0))
    zs = pd.DataFrame(rows)
    zs["v_win"] = an.windowed_speed(zs, 0.5)
    ts, ev = an.queue_analysis(zs, zones, {1: 4.0, 2: 4.0}, {"max_gap_m": 8, "min_stopped_s": 2.0},
                               zs.groupby("frame").t.first())
    assert len(ev) == 1 and ev.direction[0] == "A"
    assert abs(ev.max_queue_length_m[0] - 11.0) < 0.1          # from -14 to -3
    assert ev.max_queue_vehicles[0] == 2 and 3.3 < ev.duration_s[0] < 4.6
    assert ts[ts.direction == "B"].queue_vehicles.max() == 0
