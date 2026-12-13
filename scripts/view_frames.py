"""Interactive Open3D frame viewer (and offscreen PNG renderer using the same code path).

Interactive (needs a display):
    python scripts/view_frames.py --start 100
Keys:  N / ->  next frame     P / <-  previous frame     SPACE play/pause
       1 raw points   2 ground-removed points   3 detections   4 tracks   5 moving (background-subtracted)
       C colour by height <-> intensity     ] / [  step size x2 / /2     Q / ESC quit
Labels (timestamp; track ID, direction, category, speed) are printed to the console, since the
legacy Open3D visualizer cannot draw text.

Offscreen render (testable without a display): Open3D PNG + matplotlib side panel with the labels
    python scripts/view_frames.py --render --frames 100 900 --layers raw,det,trk
    -> outputs/visualizations/views/view_frames_<frame>.png

Points are shown in the level frame (ground_calibration.json) when available, else in a clearly
labelled provisional/sensor frame (see lidartg.report_viz.level_transform).
"""
import _bootstrap  # noqa: F401
import argparse
import sys
import warnings

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import open3d as o3d  # noqa: E402

from lidartg import paths, viz  # noqa: E402
from lidartg import report_viz as rv  # noqa: E402
from lidartg.frames import FrameStore  # noqa: E402

warnings.filterwarnings("ignore", category=RuntimeWarning)
LAYERS = ("raw", "ground", "det", "trk", "moving")


class ViewerState:
    def __init__(self, store, frame, layers, color="height"):
        self.S = store
        self.usable = store.usable()
        self.pos = int(np.searchsorted(self.usable, frame))
        self.pos = min(self.pos, len(self.usable) - 1)
        self.layers = set(layers)
        self.color = color
        self.step = 1
        self.playing = False
        self.R, self.t, self.frame_label = rv.level_transform()
        self.out = rv.Outputs()
        self.c = rv.cfg()
        self._fg = None

    @property
    def frame(self):
        return int(self.usable[self.pos])

    def fg(self):
        if self._fg is None:
            fc = self.c.get("foreground", {})
            self._fg = rv.Foreground(self.S, fc.get("n_background_frames", 300), fc.get("min_range_drop_m", 0.6))
        return self._fg

    def move(self, k):
        self.pos = int(np.clip(self.pos + k * self.step, 0, len(self.usable) - 1))


def build_scene(st: ViewerState):
    """Geometries + text labels for the current frame (shared by interactive and --render)."""
    fr = st.S.frame(st.frame)
    xyz = rv.apply(st.R, st.t, fr.xyz)
    gc = st.c.get("ground_removed", {})
    zc = st.c.get("bev", {}).get("z_color_range", [-0.3, 4.0])
    if st.color == "intensity":
        col = viz.colormap(np.log1p(fr.intensity.astype(float)), 0, np.log1p(120), "viridis")
    else:
        col = viz.colormap(xyz[:, 2], zc[0], zc[1])
    nonground = (xyz[:, 2] > gc.get("z_min_m", 0.25)) & (xyz[:, 2] < gc.get("z_max_m", 6.0))
    geoms, labels = [], []
    t0 = st.S.meta.sensor_ts.iloc[0]
    m = st.S.meta.iloc[st.frame]
    labels.append(f"frame {st.frame}   t = {fr.sensor_ts - t0:.2f} s   wall {str(m.wall_time)[:23]} IST")
    labels.append(f"[{st.frame_label}]")
    labels.append("layers: " + ",".join(sorted(st.layers)) + f"   colour: {st.color}")
    if "raw" in st.layers:
        c = col.copy()
        if "ground" in st.layers:
            c[~nonground] = 0.35
        geoms.append(viz.make_pcd(xyz, c))
    elif "ground" in st.layers:
        geoms.append(viz.make_pcd(xyz[nonground], col[nonground]))
    if "moving" in st.layers:
        mk = st.fg().mask(fr) & (xyz[:, 2] > 0.3)
        geoms.append(viz.make_pcd(xyz[mk], np.tile([0.0, 1.0, 1.0], (mk.sum(), 1))))
        labels.append(f"moving points: {int(mk.sum())}")
    if "det" in st.layers:
        dets = st.out.detections_at(st.frame)
        if st.out.detections is None:
            labels.append("detections: not available (outputs/detections/detections.csv missing)")
        else:
            labels.append(f"detections: {len(dets)}")
        for d in dets:
            geoms.append(viz.box_lineset([d["x"], d["y"], d["z"]], [d["l"], d["w"], d["h"]], d["yaw"], (1, 0.25, 0.25)))
    if "trk" in st.layers:
        trks = st.out.tracks_at(st.frame)
        if st.out.track_states is None:
            labels.append("tracks: not available (outputs/tracking/track_states.csv missing)")
        for o in trks:
            colr = rv.track_color(o["id"])[:3]
            geoms.append(viz.box_lineset([o["x"], o["y"], o["z"]], [o["l"], o["w"], o["h"]], o["yaw"], colr))
            tr = st.out.track_trail(o["id"], st.frame, 30)
            if len(tr) > 1:
                pts = np.c_[tr, np.full(len(tr), 0.05)]
                ls = o3d.geometry.LineSet(o3d.utility.Vector3dVector(pts),
                                          o3d.utility.Vector2iVector([[k, k + 1] for k in range(len(pts) - 1)]))
                ls.paint_uniform_color(colr)
                geoms.append(ls)
            labels.append(f"  {o['label']}  ({o['state']})  @ x={o['x']:.1f} y={o['y']:.1f}")
        for g in st.out.gaps_at(st.frame, trks):
            labels.append(f"  gap #{g['a']['id']}->#{g['b']['id']}: {g['gap']:.1f} m [{g['src']}]")
    geoms.append(o3d.geometry.TriangleMesh.create_coordinate_frame(size=2.0))
    return geoms, labels


def render_png(st: ViewerState, path):
    """Offscreen render of the current scene + side panel with labels."""
    o = st.c.get("o3d", {})
    geoms, labels = build_scene(st)
    tmp = paths.out_path("outputs/visualizations/views/_o3d_tmp.png")
    viz.render_o3d(geoms, tmp, o.get("front"), o.get("lookat"), o.get("up"), o.get("zoom", 0.45),
                   tuple(o.get("size", [1400, 900])), o.get("point_size", 2.0))
    img = plt.imread(tmp)
    fig = plt.figure(figsize=(18, 8))
    ax = fig.add_axes([0, 0, 0.72, 1])
    ax.imshow(img)
    ax.axis("off")
    tx = fig.add_axes([0.72, 0, 0.28, 1])
    tx.axis("off")
    tx.text(0.02, 0.98, "\n".join(labels[:45]), va="top", ha="left", family="monospace", fontsize=8)
    fig.savefig(paths.out_path(path), dpi=90)
    plt.close(fig)
    tmp.unlink(missing_ok=True)
    return labels


def interactive(st: ViewerState):
    vis = o3d.visualization.VisualizerWithKeyCallback()
    vis.create_window("LiDAR frame viewer (labels in console)", 1400, 900)
    o = st.c.get("o3d", {})
    first = [True]

    def redraw(v):
        geoms, labels = build_scene(st)
        v.clear_geometries()
        for g in geoms:
            v.add_geometry(g, reset_bounding_box=first[0])
        if first[0]:
            ctr = v.get_view_control()
            ctr.set_front(o.get("front")); ctr.set_lookat(o.get("lookat"))
            ctr.set_up(o.get("up")); ctr.set_zoom(o.get("zoom", 0.45))
            v.get_render_option().point_size = o.get("point_size", 2.0)
            v.get_render_option().background_color = np.array([0.07, 0.07, 0.07])
            first[0] = False
        print("\n" + "\n".join(labels), flush=True)
        return True

    def mv(k):
        def f(v):
            st.move(k)
            return redraw(v)
        return f

    def tog(layer):
        def f(v):
            st.layers ^= {layer}
            return redraw(v)
        return f

    def colour(v):
        st.color = "intensity" if st.color == "height" else "height"
        return redraw(v)

    def play(v):
        st.playing = not st.playing
        return False

    def anim(v):
        if st.playing:
            st.move(1)
            return redraw(v)
        return False

    def scale(f):
        def g(v):
            st.step = int(max(1, st.step * f))
            print(f"step = {st.step} frames")
            return False
        return g

    for key, fn in [(ord("N"), mv(1)), (262, mv(1)), (ord("P"), mv(-1)), (263, mv(-1)), (32, play),
                    (ord("1"), tog("raw")), (ord("2"), tog("ground")), (ord("3"), tog("det")),
                    (ord("4"), tog("trk")), (ord("5"), tog("moving")), (ord("C"), colour),
                    (ord("]"), scale(2)), (ord("["), scale(0.5)), (ord("Q"), lambda v: v.close())]:
        vis.register_key_callback(key, fn)
    vis.register_animation_callback(anim)
    redraw(vis)
    vis.run()
    vis.destroy_window()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", type=int, default=1)
    ap.add_argument("--layers", default="raw,det,trk", help=f"comma list of {LAYERS}")
    ap.add_argument("--color", choices=["height", "intensity"], default="height")
    ap.add_argument("--render", action="store_true", help="offscreen PNG render instead of a window")
    ap.add_argument("--frames", type=int, nargs="*", help="frames to render (--render)")
    ap.add_argument("--out", default="outputs/visualizations/views/view_frames_{frame}.png")
    a = ap.parse_args(argv)
    layers = [x for x in a.layers.split(",") if x]
    bad = set(layers) - set(LAYERS)
    if bad:
        ap.error(f"unknown layers {bad}")
    st = ViewerState(FrameStore(), a.start, layers, a.color)
    if a.render:
        outs = []
        for f in (a.frames or [a.start]):
            st.pos = int(min(np.searchsorted(st.usable, f), len(st.usable) - 1))
            p = a.out.format(frame=st.frame)
            labels = render_png(st, p)
            print(p)
            print("\n".join(labels))
            outs.append(p)
        return outs
    interactive(st)


if __name__ == "__main__":
    main()
    sys.exit(0)
