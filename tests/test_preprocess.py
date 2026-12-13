import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lidartg import preprocess as PP  # noqa: E402
from lidartg.ground import GroundGrid  # noqa: E402


def test_valid_and_roi():
    xyz = np.array([[0, 0, 0], [1, 0, 0], [np.nan, 0, 0], [300, 0, 0], [5, 1, 1]], float)
    assert PP.valid_mask(xyz, 0.5, 200).tolist() == [False, True, False, False, True]
    P = np.array([[1, 0, 0.5], [1, 0, 5.0], [50, 0, 0.5], [1, -3, 0.5]])
    m = PP.roi_mask(P, (-1, 10), (-2, 2), (-0.5, 4.5))
    assert m.tolist() == [True, False, False, False]
    # h overrides z
    assert PP.roi_mask(P, (-1, 10), (-2, 2), (-0.5, 4.5), h=np.array([5.0, 1, 1, 1])).tolist() == [False, True, False, False]


def test_voxel_downsample_centroids_and_attrs():
    P = np.array([[0.01, 0.01, 0.01], [0.03, 0.03, 0.03], [1.0, 1.0, 1.0]])
    Pd, a, inv = PP.voxel_downsample(P, 0.1, np.array([10.0, 20.0, 30.0]))
    assert len(Pd) == 2
    k = inv[0]
    assert inv[1] == k and np.allclose(Pd[k], [0.02, 0.02, 0.02]) and a[k] == 15.0


def test_outlier_filters_keep_dense_object_remove_isolated():
    rng = np.random.default_rng(0)
    car = rng.uniform([10, -1, 0.3], [14.5, 1, 1.6], (800, 3))
    far = rng.uniform([40, -1, 0.3], [44.5, 1, 1.6], (60, 3))       # sparse but genuine distant car
    iso = np.array([[20.0, 10.0, 1.0], [5.0, -8.0, 2.0], [30.0, 5.0, 3.0]])
    P = np.r_[car, far, iso]
    sor = PP.statistical_outlier_mask(P, 8, 3.0, True)
    ror = PP.radius_outlier_mask(P, 0.25, 2, 0.02)
    assert sor[:800].mean() > 0.99 and ror[:800].mean() > 0.99
    assert ror[800:860].mean() > 0.9           # range-scaled radius keeps the distant sparse car
    assert not ror[-3:].any()


def test_radius_mask_matches_ball_query():
    from scipy.spatial import cKDTree
    rng = np.random.default_rng(3)
    P = rng.uniform(0, 5, (500, 3))
    m = PP.radius_outlier_mask(P, 0.3, 3, 0.05)
    rad = 0.3 + 0.05 * np.linalg.norm(P, axis=1)
    cnt = np.array([len(x) for x in cKDTree(P).query_ball_point(P, rad)]) - 1
    assert np.array_equal(m, cnt >= 3)


def test_foreground_and_bev_components():
    bg = np.array([10.0, 10.0, 0.0, 50.0, 10.0])
    r = np.array([10.1, 8.0, 5.0, 49.0, 0.0])
    assert PP.foreground_mask(r, bg, 0.5, 0.03).tolist() == [False, True, True, False, False]
    P = np.r_[np.c_[np.linspace(5, 7, 50), np.zeros(50), np.ones(50)],
              np.c_[np.linspace(20, 21, 40), np.full(40, 5.0), np.ones(40)],
              [[30.0, -5.0, 1.0]]]
    lab = PP.bev_components(P, 0.4, (-5, 70), (-60, 60), min_points=10)
    assert lab.max() == 1 and lab[-1] == -1 and len(set(lab[:50])) == 1 and lab[0] != lab[60]
    cl = PP.cluster_summary(P, P[:, 2], lab)
    assert abs(cl[0]["length"] - 2.0) < 1e-6 and abs(abs(cl[0]["yaw"])) < 1e-6


def test_preprocess_frame_counts():
    rng = np.random.default_rng(1)
    ground = np.c_[rng.uniform(0, 20, 3000), rng.uniform(-5, 5, 3000), np.zeros(3000)]
    car = rng.uniform([8, -1, 0.3], [12, 1, 1.5], (500, 3))
    xyz = np.r_[ground, car, [[0, 0, 0]]]  # last = invalid (no return)
    calib = {"R": np.eye(3), "t": np.zeros(3)}
    cfg = {"min_range_m": 0.01, "roi": {"x_range": [-1, 15], "y_range": [-10, 10], "h_range": [-0.5, 4.5]},
           "statistical_outlier": {"k": 8, "std_ratio": 3.0}, "radius_outlier": {"radius_m": 0.3, "min_neighbors": 2},
           "voxel_m": 0.2}
    grid = GroundGrid.build(ground, 0.5)
    o = PP.preprocess_frame(xyz, np.ones(len(xyz)), calib, grid, cfg)
    c = o["counts"]
    seq = [c[k] for k in ["raw", "valid", "roi", "sor", "ror", "voxel"]]
    assert seq == sorted(seq, reverse=True) and c["valid"] == len(xyz) - 1
    assert c["roi"] < c["valid"]  # ground beyond x=15 removed
    assert (o["h"] > 0.3).sum() > 0


def test_pcd_roundtrip(tmp_path):
    xyz = np.random.default_rng(2).normal(size=(100, 3)).astype(np.float32)
    inten = np.arange(100, dtype=np.uint8)
    for binary in (True, False):
        p = tmp_path / f"a_{binary}.pcd"
        PP.write_pcd(p, xyz, {"intensity": inten, "h": xyz[:, 2]}, binary=binary)
        d = PP.read_pcd(p)
        assert np.allclose(d["x"], xyz[:, 0]) and np.array_equal(d["intensity"], inten)


def test_ply_and_kitti(tmp_path):
    import open3d as o3d
    xyz = np.random.default_rng(4).normal(size=(50, 3)).astype(np.float32)
    p = PP.write_ply(tmp_path / "a.ply", xyz, {"intensity": np.arange(50, dtype=np.uint8)})
    pc = o3d.io.read_point_cloud(str(p))
    assert np.allclose(np.asarray(pc.points), xyz, atol=1e-6)
    b = PP.write_kitti_bin(tmp_path / "a.bin", xyz, np.linspace(0, 1, 50))
    a = PP.read_kitti_bin(b)
    assert a.shape == (50, 4) and np.allclose(a[:, :3], xyz) and a[-1, 3] == 1.0
