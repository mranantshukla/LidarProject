import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from lidartg import classify  # noqa: E402
import a5_synth as syn  # noqa: E402

CFG = yaml.safe_load(open(ROOT / "configs" / "classification.yaml", encoding="utf-8"))


def test_standard_dims_map_to_categories():
    st, _, truth = syn.scene()
    res = classify.classify_tracks(st, CFG).set_index("track_id")
    for tid, d, cat in truth:
        if cat is None:
            continue
        assert res.loc[tid, "category"] == cat, (tid, cat, res.loc[tid].to_dict())
    assert res["heuristic"].all()


def test_uncertain_when_too_few_frames():
    v = syn.make_vehicle(1, "A", 0, 0, 10, dims=syn.DIMS["Car"], s_start=0, s_end=1.5)
    res = classify.classify_tracks(v, CFG)
    assert res.loc[0, "category"] == "Uncertain"


def test_truncated_and_sparse_frames_excluded():
    v = syn.make_vehicle(2, "A", 0, 0, 10, dims=syn.DIMS["Car"])
    dets = pd.DataFrame({"det_id": v.det_id, "n_points": 200, "truncated": False, "min_range_m": 20.0,
                         "l": v.l, "w": v.w, "h": v.h})
    # half the frames truncated with absurd (huge) dims -> must be ignored
    bad = dets.index[::2]
    dets.loc[bad, "truncated"] = True
    dets.loc[bad, "l"] = 12.0
    dets.loc[bad, "h"] = 3.5
    res = classify.classify_tracks(v, CFG, dets)
    assert res.loc[0, "category"] == "Car"
    assert res.loc[0, "dims_basis"] == "good_frames"
    # all truncated -> fall back to all frames with low confidence
    dets["truncated"] = True
    res = classify.classify_tracks(v, CFG, dets)
    assert res.loc[0, "confidence"] == "low"


def test_tiny_object_uncertain():
    cat, conf, why = classify.classify_one(0.3, 0.2, 0.4, 20, 20, "good_frames", CFG)
    assert cat == "Uncertain"


def test_speed_separates_non_motorized():
    tw = (1.8, 0.65, 1.55)
    assert classify.classify_one(*tw, 20, 20, "good_frames", CFG, v=8.0)[0] == "Two-wheeler"
    c, conf, _ = classify.classify_one(*tw, 20, 20, "good_frames", CFG, v=6.0)
    assert c == "Two-wheeler" and conf in ("medium", "low")
    assert classify.classify_one(*tw, 20, 20, "good_frames", CFG, v=4.0)[0] == "Uncertain"
    c, conf, _ = classify.classify_one(*tw, 20, 20, "good_frames", CFG, v=2.0)
    assert c == "Bicycle" and conf == "low"
    assert classify.classify_one(0.7, 0.5, 1.7, 20, 20, "good_frames", CFG, v=1.3)[0] == "Pedestrian"
    assert classify.classify_one(0.7, 0.5, 1.7, 20, 20, "good_frames", CFG, v=6.0)[0] == "Uncertain"
    # no speed information -> speed-gated rules cannot fire
    assert classify.classify_one(*tw, 20, 20, "good_frames", CFG)[0] != "Two-wheeler"
