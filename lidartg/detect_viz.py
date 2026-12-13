"""Detection visualisation helpers (owned by A3): BEV panels and Open3D renders."""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from . import viz  # noqa: E402

CLS_COLORS = {"car": (0.95, 0.25, 0.2), "large_vehicle": (1.0, 0.6, 0.0),
              "two_wheeler": (0.2, 0.8, 1.0), "pedestrian": (0.3, 1.0, 0.3),
              "unknown": (0.75, 0.75, 0.75)}


def box_corners_xy(cx, cy, l, w, yaw):
    c, s = np.cos(yaw), np.sin(yaw)
    loc = np.array([[l / 2, w / 2], [l / 2, -w / 2], [-l / 2, -w / 2], [-l / 2, w / 2], [l / 2, w / 2]])
    return np.c_[cx + loc[:, 0] * c - loc[:, 1] * s, cy + loc[:, 0] * s + loc[:, 1] * c]


def bev_panel(ax, xyz_bg, xyz_fg, dets, title="", xlim=(-30, 15), ylim=(0, 45), fg_lab=None):
    """BEV with horizontal axis = level y (left positive, drawn to the LEFT) and
    vertical axis = level x (forward)."""
    if xyz_bg is not None and len(xyz_bg):
        ax.scatter(xyz_bg[:, 1], xyz_bg[:, 0], s=0.3, c=np.clip(xyz_bg[:, 2], -0.5, 4),
                   cmap="Greys", vmin=-2, vmax=5, rasterized=True)
    if xyz_fg is not None and len(xyz_fg):
        ax.scatter(xyz_fg[:, 1], xyz_fg[:, 0], s=1.2,
                   c=(fg_lab % 20) if fg_lab is not None else "tab:blue",
                   cmap="tab20", vmin=0, vmax=19, rasterized=True)
    for d in dets:
        col = CLS_COLORS.get(d["cls"], (1, 1, 1))
        xy = box_corners_xy(d["cx"], d["cy"], d["l"], d["w"], d["yaw"])
        ax.plot(xy[:, 1], xy[:, 0], color=col, lw=1.4, ls="--" if d["truncated"] else "-")
        ax.text(d["cy"], d["cx"] + max(d["l"], d["w"]) / 2 + 0.4,
                f"{d['cls'][:5]} {d['l']:.1f}x{d['w']:.1f}x{d['h']:.1f}",
                color=col, fontsize=6, ha="center",
                bbox=dict(facecolor="black", alpha=0.5, lw=0, pad=0.5))
    ax.set_xlim(xlim[1], xlim[0])  # +y (left) drawn on the left
    ax.set_ylim(*ylim)
    ax.set_aspect("equal")
    ax.set_facecolor("black")
    ax.set_xlabel("level y [m] (left +)")
    ax.set_ylabel("level x [m] (forward)")
    ax.set_title(title, fontsize=8)
    ax.plot([0], [0], "w^", ms=6)


def o3d_frame(xyz_all, fg_mask, dets, path: Path, view="oblique"):
    """Open3D render: grey scene, blue foreground (detected) points, class-coloured boxes."""
    import open3d as o3d
    col = viz.colormap(xyz_all[:, 2], -0.5, 4.0, "Greys") * 0.6 + 0.15
    col[fg_mask] = (0.2, 0.6, 1.0)
    geoms = [viz.make_pcd(xyz_all, col)]
    for d in dets:
        geoms.append(viz.box_lineset((d["cx"], d["cy"], d["cz"]), (d["l"], d["w"], d["h"]), d["yaw"],
                                     CLS_COLORS.get(d["cls"], (1, 1, 1))))
    geoms.append(o3d.geometry.TriangleMesh.create_coordinate_frame(2.0))
    if view == "bev":
        return viz.render_o3d(geoms, path, front=(0, 0, 1), lookat=(18, -6, 0), up=(1, 0, 0),
                              zoom=0.35, point_size=2.0)
    return viz.render_o3d(geoms, path, front=(-0.8, 0.35, 0.5), lookat=(7, -3, 1), up=(0, 0, 1),
                          zoom=0.14, point_size=2.5)
