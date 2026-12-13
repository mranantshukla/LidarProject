"""Open3D / Matplotlib rendering helpers (offscreen, for reports)."""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import open3d as o3d  # noqa: E402


def colormap(values, vmin, vmax, cmap="turbo"):
    v = np.clip((np.asarray(values, float) - vmin) / max(vmax - vmin, 1e-9), 0, 1)
    return plt.get_cmap(cmap)(v)[:, :3]


def make_pcd(xyz, colors=None) -> o3d.geometry.PointCloud:
    pc = o3d.geometry.PointCloud(o3d.utility.Vector3dVector(np.asarray(xyz, np.float64)))
    if colors is not None:
        pc.colors = o3d.utility.Vector3dVector(np.asarray(colors, np.float64))
    return pc


def render_o3d(geoms, path: Path, front, lookat, up, zoom=0.5, size=(1400, 900),
               point_size=2.0, bg=(0.07, 0.07, 0.07)) -> Path:
    """Render geometries with Open3D's (hidden-window) visualizer and save a PNG."""
    vis = o3d.visualization.Visualizer()
    vis.create_window(visible=False, width=size[0], height=size[1])
    for g in geoms:
        vis.add_geometry(g)
    opt = vis.get_render_option()
    opt.point_size = point_size
    opt.background_color = np.asarray(bg)
    ctr = vis.get_view_control()
    ctr.set_front(front)
    ctr.set_lookat(lookat)
    ctr.set_up(up)
    ctr.set_zoom(zoom)
    vis.poll_events()
    vis.update_renderer()
    vis.capture_screen_image(str(path), do_render=True)
    vis.destroy_window()
    return path


def box_lineset(center, size, yaw, color=(1, 0.2, 0.2)) -> o3d.geometry.LineSet:
    R = o3d.geometry.get_rotation_matrix_from_xyz((0, 0, yaw))
    ob = o3d.geometry.OrientedBoundingBox(np.asarray(center, float), R, np.asarray(size, float))
    ls = o3d.geometry.LineSet.create_from_oriented_bounding_box(ob)
    ls.paint_uniform_color(color)
    return ls
