import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lidartg import ground as G  # noqa: E402
from lidartg.geometry import level_from_plane  # noqa: E402


def synthetic_scene(pitch_deg=20.5, roll_deg=1.0, h=2.6, seed=0, n=20000, noise=0.01):
    rng = np.random.default_rng(seed)
    # level-frame ground points (denser near the sensor) + a box "vehicle" + a wall
    x = rng.uniform(1, 20, n) ** 1.0
    y = rng.uniform(-10, 10, n)
    g = np.c_[x, y, rng.normal(0, noise, n)]
    veh = np.c_[rng.uniform(8, 12.5, 2000), rng.uniform(-1, 1, 2000), rng.uniform(0.3, 1.6, 2000)]
    wall = np.c_[np.full(1500, 19.0), rng.uniform(-10, 10, 1500), rng.uniform(0.0, 3.0, 1500)]
    Pl = np.r_[g, veh, wall]
    lab = np.r_[np.ones(len(g), bool), np.zeros(len(veh) + len(wall), bool)]
    # level -> sensor: build the true plane normal in sensor frame
    p, r = np.radians(pitch_deg), np.radians(roll_deg)
    nz = np.array([-np.sin(p) * np.cos(r), np.sin(r), np.cos(p) * np.cos(r)])
    R, t = level_from_plane(nz, h)
    Ps = (Pl - t) @ R  # inverse of p_level = R p_s + t
    return Ps, Pl, lab, nz, h


def test_plane_angles_roundtrip():
    _, _, _, n, _ = synthetic_scene()
    p, r = G.plane_angles(n)
    assert abs(p - 20.5) < 1e-6 and abs(r - 1.0) < 1e-6


def test_ransac_and_balanced_recover_plane():
    Ps, Pl, lab, n_true, h = synthetic_scene()
    n0 = np.array([-np.sin(np.radians(19)), 0, np.cos(np.radians(19))])
    n, d, inl = G.ransac_plane(Ps, 0.05, 300, prior_n=n0, max_tilt_deg=10)
    assert np.degrees(np.arccos(abs(n @ n_true))) < 0.3
    assert abs(d - h) < 0.02
    nb, db, info = G.fit_plane_balanced(Ps, n, d)
    assert np.degrees(np.arccos(abs(nb @ n_true))) < 0.2
    assert abs(db - h) < 0.02
    assert info["cell_inlier_frac"] > 0.8


def test_level_frame_ground_at_zero():
    Ps, Pl, lab, n, h = synthetic_scene()
    R, t = level_from_plane(n, h)
    P = Ps @ R.T + t
    assert np.allclose(P, Pl, atol=1e-6)


def test_grid_lookup_and_segmentation():
    rng = np.random.default_rng(1)
    # ground that steps down 0.2 m beyond x = 10 (non-planar)
    x = rng.uniform(0, 20, 30000)
    y = rng.uniform(-5, 5, 30000)
    z = np.where(x > 10, -0.2, 0.0) + rng.normal(0, 0.01, x.size)
    grid = G.GroundGrid.build(np.c_[x, y, z], cell=0.5, extrap_max_m=3.0)
    assert abs(grid.lookup(np.array([5.0]), np.array([0.0]))[0]) < 0.02
    assert abs(grid.lookup(np.array([15.0]), np.array([0.0]))[0] + 0.2) < 0.02
    # extrapolation: 2 m beyond data -> nearest cell; far away -> plane 0
    assert abs(grid.lookup(np.array([21.5]), np.array([0.0]))[0] + 0.2) < 0.02
    assert grid.lookup(np.array([60.0]), np.array([0.0]))[0] == 0.0
    # a point 0.1 m above the lowered ground: plane says -0.1 (ground), grid says 0.1
    P = np.array([[15.0, 0.0, -0.1], [15.0, 0.0, 0.4], [5.0, 0.0, 0.05], [5, 0, -2.0]])
    m = G.segment_ground(P, grid, base=0.15, slope=0.0, max_thr=0.35)
    assert m.tolist() == [True, False, True, False]
    h = G.height_above_ground(P, grid)
    assert abs(h[1] - 0.6) < 0.03


def test_grid_save_load():
    P = np.c_[np.random.default_rng(2).uniform(0, 5, (2000, 2)), np.zeros(2000)]
    g = G.GroundGrid.build(P, 0.5)
    p = g.save("data/processed/_test_tmp_grid.npz")  # save() only writes inside the project
    try:
        g2 = G.GroundGrid.load(p)
    finally:
        p.unlink(missing_ok=True)
    assert np.array_equal(np.isnan(g.z), np.isnan(g2.z)) and g2.cell == 0.5


def test_cell_medians():
    P = np.array([[0.1, 0.1, 1.0], [0.2, 0.2, 2.0], [0.3, 0.3, 3.0], [5.0, 5.0, 9.0]])
    cx, cy, zm, c = G.cell_medians(P, 1.0, 3)
    assert len(zm) == 1 and zm[0] == 2.0 and c[0] == 3
