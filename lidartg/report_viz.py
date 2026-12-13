"""Report / review visualizations (agent A7).

* level transform: ``ground_calibration.json`` when present, else a provisional
  plane from ``04_decode_validation.json`` (clearly labelled), else sensor frame.
* :class:`Outputs` loads every upstream product lazily and tolerates missing files.
* BEV rendering of a frame with boxes, track IDs, category, direction, speed,
  inter-vehicle gaps, road axis and counting line.
* BEV animations (GIF via pillow / MP4 via OpenCV) for a time window.
* Temporal-median background model to show moving objects only (used for the
  manual-verification image sequences, which deliberately show NO automated boxes).
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib import animation  # noqa: E402
from matplotlib.patches import Polygon  # noqa: E402

from . import geometry, paths  # noqa: E402
from .common import load_config  # noqa: E402

CFG_NAME = "report_viz"


def cfg() -> dict:
    try:
        return load_config(CFG_NAME)
    except FileNotFoundError:
        return {}


# ------------------------------------------------------------------ frames
def level_transform() -> tuple[np.ndarray, np.ndarray, str]:
    """(R, t, label) mapping sensor points to the frame used for plotting."""
    if geometry.CALIB_PATH.exists():
        c = geometry.load_calibration()
        return c["R"], c["t"], "level frame (ground_calibration.json)"
    p = paths.REP / "04_decode_validation.json"
    try:
        g = json.loads(p.read_text(encoding="utf-8"))["ground_plane_sensor_frame"]
        R, t = geometry.level_from_plane(g["normal"], g["height_m"])
        return R, t, "provisional level frame (RANSAC plane of 04_decode_validation; no ground_calibration.json yet)"
    except Exception:
        return np.eye(3), np.zeros(3), "sensor frame (no ground calibration available)"


def apply(R, t, xyz) -> np.ndarray:
    return (np.asarray(xyz, np.float64) @ np.asarray(R).T + np.asarray(t)).astype(np.float32)


def box_corners_xy(cx, cy, l, w, yaw) -> np.ndarray:
    """4 BEV corners (x, y) of a box with long axis at angle yaw (level XY)."""
    c, s = math.cos(yaw), math.sin(yaw)
    ax = np.array([c, s]) * l / 2
    lat = np.array([-s, c]) * w / 2
    ctr = np.array([cx, cy])
    return np.stack([ctr + ax + lat, ctr + ax - lat, ctr - ax - lat, ctr - ax + lat])


# ------------------------------------------------------------- outputs I/O
def read_csv_opt(rel) -> pd.DataFrame | None:
    p = paths.resolve(rel)
    if not p.exists() or p.stat().st_size == 0:
        return None
    try:
        return pd.read_csv(p)
    except Exception:
        return None


def read_json_opt(rel):
    p = paths.resolve(rel)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def first_col(df: pd.DataFrame, *names):
    for n in names:
        if df is not None and n in df.columns:
            return n
    return None


class Outputs:
    """Lazy, missing-tolerant access to upstream pipeline outputs."""

    FILES = {
        "detections": "outputs/detections/detections.csv",
        "track_states": "outputs/tracking/track_states.csv",
        "tracks_summary": "outputs/tracking/tracks_summary.csv",
        "track_direction": "outputs/traffic_analytics/track_direction.csv",
        "vehicle_classes": "outputs/traffic_analytics/vehicle_classes.csv",
        "crossing_events": "outputs/traffic_analytics/crossing_events.csv",
        "gap_timeseries": "outputs/tailgating_events/gap_timeseries.csv",
        "tg_pairs": "outputs/tailgating_events/pairs.csv",
        "tg_events": "outputs/tailgating_events/events.csv",
    }
    JSONS = {
        "road_model": "outputs/traffic_analytics/road_model.json",
        "tg_summary": "outputs/tailgating_events/summary.json",
        "counts": "outputs/traffic_analytics/counts_direction_category.json",
    }

    def __init__(self):
        self._c = {}

    def __getattr__(self, k):
        if k.startswith("_"):
            raise AttributeError(k)
        if k not in self._c:
            if k in self.FILES:
                self._c[k] = read_csv_opt(self.FILES[k])
            elif k in self.JSONS:
                self._c[k] = read_json_opt(self.JSONS[k])
            else:
                raise AttributeError(k)
        return self._c[k]

    def available(self) -> dict:
        return {k: getattr(self, k) is not None for k in list(self.FILES) + list(self.JSONS)}

    # -------- per-frame annotations
    def detections_at(self, frame: int) -> list[dict]:
        d = self.detections
        if d is None:
            return []
        r = d[d["frame"] == frame]
        out = []
        for row in r.itertuples(index=False):
            out.append(dict(kind="det", id=int(row.det_id), x=row.cx, y=row.cy, z=row.cz, l=row.l, w=row.w,
                            h=row.h, yaw=row.yaw, label=f"d{int(row.det_id)} {getattr(row, 'cls', '')}"))
        return out

    def _maps(self):
        if "_maps" not in self._c:
            cat, dirn = {}, {}
            if self.vehicle_classes is not None and "category" in self.vehicle_classes:
                cat = dict(zip(self.vehicle_classes.track_id, self.vehicle_classes.category))
            if self.track_direction is not None and "direction" in self.track_direction:
                dirn = dict(zip(self.track_direction.track_id, self.track_direction.direction))
            dyaw = {}
            if self.detections is not None:
                dyaw = dict(zip(self.detections.det_id, self.detections.yaw))
            self._c["_maps"] = (cat, dirn, dyaw)
        return self._c["_maps"]

    def tracks_at(self, frame: int, confirmed_only=True) -> list[dict]:
        ts = self.track_states
        if ts is None:
            return []
        r = ts[ts["frame"] == frame]
        if confirmed_only and "state" in r:
            r = r[r["state"] != "tentative"]
        cat, dirn, dyaw = self._maps()
        out = []
        for row in r.itertuples(index=False):
            tid = int(row.track_id)
            det = int(getattr(row, "det_id", -1))
            yaw = dyaw.get(det, getattr(row, "heading", 0.0)) if det >= 0 else getattr(row, "heading", 0.0)
            spd = float(getattr(row, "speed", float("nan")))
            out.append(dict(kind="trk", id=tid, x=row.x, y=row.y, z=row.z, l=row.l, w=row.w, h=row.h,
                            yaw=float(yaw) if np.isfinite(yaw) else 0.0, speed=spd,
                            category=cat.get(tid, "?"), direction=dirn.get(tid, "?"),
                            state=getattr(row, "state", ""),
                            label=f"#{tid} {cat.get(tid, '?')} {dirn.get(tid, '?')} "
                                  f"{spd * 3.6:.0f} km/h" if np.isfinite(spd) else f"#{tid}"))
        return out

    def track_trail(self, tid: int, frame: int, n=20) -> np.ndarray:
        ts = self.track_states
        if ts is None:
            return np.zeros((0, 2))
        r = ts[(ts.track_id == tid) & (ts.frame <= frame) & (ts.frame > frame - n)]
        return r[["x", "y"]].to_numpy()

    def gaps_at(self, frame: int, tracks: list[dict]) -> list[dict]:
        """Lead/follow gaps for this frame: from gap_timeseries.csv if present, else computed
        here (same direction, consecutive along the road axis; bumper-to-bumper approx.)."""
        g = self.gap_timeseries
        pos = {t["id"]: t for t in tracks}
        out = []
        if g is not None and "frame" in g:
            lc = first_col(g, "lead_id", "lead", "leader", "lead_track")
            fc = first_col(g, "follow_id", "follow", "follower", "follow_track")
            gc = first_col(g, "gap_m", "spacing_m", "gap", "distance_m")
            hc = first_col(g, "headway_s", "time_headway_s", "headway")
            if lc and fc and gc:
                for row in g[g["frame"] == frame].itertuples(index=False):
                    a, b = pos.get(int(getattr(row, lc))), pos.get(int(getattr(row, fc)))
                    if a and b:
                        out.append(dict(a=a, b=b, gap=float(getattr(row, gc)),
                                        headway=float(getattr(row, hc)) if hc else float("nan"), src="A6"))
                return out
        rm = self.road_model
        if not rm or len(tracks) < 2:
            return out
        ax = np.asarray(rm["axis"], float)
        org = np.asarray(rm.get("origin", [0, 0]), float)
        for d in ("A", "B"):
            from .report import group_of
            vs = [t for t in tracks if t.get("direction") == d and group_of(t.get("category")) == "motor_vehicle"]
            vs.sort(key=lambda t: (np.array([t["x"], t["y"]]) - org) @ ax)
            for a, b in zip(vs[:-1], vs[1:]):
                s = (np.array([b["x"], b["y"]]) - np.array([a["x"], a["y"]])) @ ax
                gap = abs(s) - (a["l"] + b["l"]) / 2
                if abs(s) < 60:
                    out.append(dict(a=a, b=b, gap=float(gap), headway=float("nan"), src="viz"))
        return out


# ----------------------------------------------------------- background
class Foreground:
    """Per-pixel temporal median background (flash LiDAR: pixel directions are fixed)."""

    def __init__(self, store, n_frames=300, drop_m=0.6, frames=None):
        idx = store.usable() if frames is None else np.asarray(frames)
        sel = idx[np.linspace(0, len(idx) - 1, min(n_frames, len(idx))).astype(int)]
        stack = np.stack([store.range_m(i) for i in sel]).astype(np.float32)
        stack[stack <= 0] = np.nan
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            self.bg = np.nanmedian(stack, axis=0)
        self.bg = np.nan_to_num(self.bg, nan=np.inf)   # never-return pixels: anything is foreground
        self.drop = drop_m
        self.store = store

    def mask(self, frame) -> np.ndarray:
        """Boolean over frame.pixel: point is closer than the background by > drop."""
        r = self.store.range_m(frame.idx)[frame.pixel]
        return r < self.bg[frame.pixel] - self.drop


# --------------------------------------------------------------- drawing
def setup_bev_axes(ax, c=None, title=""):
    c = c or cfg().get("bev", {})
    ax.set_facecolor("#101010")
    ax.set_xlim(*reversed(c.get("y_lim", [-35, 20])))   # y positive (left) drawn on the left
    ax.set_ylim(*c.get("x_lim", [0, 45]))
    ax.set_aspect("equal")
    ax.set_xlabel("y (m, left +)")
    ax.set_ylabel("x (m, forward)")
    ax.set_title(title, fontsize=9)
    ax.plot([0], [0], marker="^", color="w", ms=7)
    return ax


def draw_points(ax, xyz, values=None, vmin=-0.3, vmax=4.0, cmap="turbo", s=0.6, max_points=30000,
                color=None, alpha=1.0):
    xyz = np.asarray(xyz)
    if len(xyz) > max_points:
        sel = np.random.default_rng(0).choice(len(xyz), max_points, replace=False)
        xyz = xyz[sel]
        values = None if values is None else np.asarray(values)[sel]
    if color is not None:
        return ax.scatter(xyz[:, 1], xyz[:, 0], s=s, c=color, lw=0, alpha=alpha)
    v = xyz[:, 2] if values is None else values
    return ax.scatter(xyz[:, 1], xyz[:, 0], s=s, c=v, cmap=cmap, vmin=vmin, vmax=vmax, lw=0, alpha=alpha)


def track_color(tid: int):
    return plt.get_cmap("tab20")(int(tid) % 20)


def draw_road(ax, rm: dict | None):
    """Road axis, observation zone, lanes and counting line (from road_model.json)."""
    if not rm:
        return
    ax_ = np.asarray(rm["axis"], float)
    lat = np.asarray(rm.get("lateral", [-ax_[1], ax_[0]]), float)
    org = np.asarray(rm.get("origin", [0, 0]), float)
    z = rm.get("observation_zone") or {}
    smin, smax = z.get("s_min", -40), z.get("s_max", 40)
    dmin, dmax = z.get("d_min", -8), z.get("d_max", 8)

    def P(s, d):
        p = org + s * ax_ + d * lat
        return p[1], p[0]
    xs, ys = zip(*[P(smin, 0), P(smax, 0)])
    ax.plot(xs, ys, "--", color="#888888", lw=0.8)
    # arrow for direction A (+axis)
    a0, a1 = P(smax - 6, 0), P(smax - 1, 0)
    ax.annotate("", xy=a1, xytext=a0, arrowprops=dict(arrowstyle="->", color="#cccccc"))
    lbl = (rm.get("direction_labels") or {})
    ax.text(*a1, " A", color="#cccccc", fontsize=6)
    if z:
        poly = [P(smin, dmin), P(smax, dmin), P(smax, dmax), P(smin, dmax)]
        ax.add_patch(Polygon(poly, closed=True, fill=False, ec="#555555", lw=0.6, ls=":"))
    for ln in rm.get("lanes") or []:
        for dd in (ln.get("d_min"), ln.get("d_max")):
            if dd is not None:
                xs, ys = zip(*[P(smin, dd), P(smax, dd)])
                ax.plot(xs, ys, color="#3a3a3a", lw=0.5)
    s0 = rm.get("counting_line_s")
    if s0 is not None:
        xs, ys = zip(*[P(s0, dmin), P(s0, dmax)])
        ax.plot(xs, ys, color="#ff00ff", lw=1.6)
        ax.text(xs[1], ys[1], " count", color="#ff00ff", fontsize=6)


def draw_boxes(ax, objs: list[dict], trails=None, show_labels=True, fontsize=6):
    for o in objs:
        col = track_color(o["id"]) if o["kind"] == "trk" else (1.0, 0.3, 0.3, 1.0)
        cs = box_corners_xy(o["x"], o["y"], o["l"], o["w"], o["yaw"])
        ax.add_patch(Polygon(cs[:, ::-1], closed=True, fill=False, ec=col, lw=1.2))
        if show_labels:
            ax.text(o["y"], o["x"] + o["l"] / 2 + 0.6, o["label"], color=col, fontsize=fontsize,
                    ha="center", va="bottom", clip_on=True)
        if trails is not None and o["kind"] == "trk":
            tr = trails.get(o["id"])
            if tr is not None and len(tr) > 1:
                ax.plot(tr[:, 1], tr[:, 0], "-", color=col, lw=0.8, alpha=0.7)


def draw_gaps(ax, gaps: list[dict], fontsize=6):
    for g in gaps:
        a, b = g["a"], g["b"]
        ax.plot([a["y"], b["y"]], [a["x"], b["x"]], color="yellow", lw=0.8, ls="--")
        txt = f"{g['gap']:.1f} m" + (f" / {g['headway']:.1f} s" if np.isfinite(g["headway"]) else "")
        ax.text((a["y"] + b["y"]) / 2, (a["x"] + b["x"]) / 2, txt, color="yellow", fontsize=fontsize)


def render_bev_frame(ax, store, out: Outputs, i: int, R, t, frame_label: str, layers=("points", "tracks"),
                     fg: Foreground | None = None, c=None, trail_n=20):
    """Draw one frame into ax. layers ⊂ {points, foreground, detections, tracks, gaps, road}."""
    c = c or cfg()
    b = c.get("bev", {})
    fr = store.frame(i)
    xyz = apply(R, t, fr.xyz)
    m = store.meta.iloc[i]
    wall = str(m.get("wall_time", ""))[:23]
    title = f"frame {i}  t={fr.sensor_ts - store.meta.sensor_ts.iloc[0]:.1f} s  ({wall} IST)\n{frame_label}"
    setup_bev_axes(ax, b, title)
    if "points" in layers:
        draw_points(ax, xyz, vmin=b.get("z_color_range", [-0.3, 4])[0], vmax=b.get("z_color_range", [-0.3, 4])[1],
                    s=b.get("point_size", 0.6), max_points=b.get("max_points", 30000))
    if "foreground" in layers and fg is not None:
        mk = fg.mask(fr)
        fc = c.get("foreground", {})
        mk &= (xyz[:, 2] > fc.get("z_min_m", 0.3)) & (xyz[:, 2] < fc.get("z_max_m", 5.0))
        draw_points(ax, xyz[mk], color="#00ffff", s=1.5)
    if "road" in layers:
        draw_road(ax, out.road_model)
    objs = []
    if "detections" in layers:
        objs += out.detections_at(i)
    trks = out.tracks_at(i) if ("tracks" in layers or "gaps" in layers) else []
    if "tracks" in layers:
        trails = {o["id"]: out.track_trail(o["id"], i, trail_n) for o in trks}
        draw_boxes(ax, trks, trails)
    draw_boxes(ax, objs, show_labels=False)
    if "gaps" in layers:
        draw_gaps(ax, out.gaps_at(i, trks))
    return objs + trks


def bev_png(store, i, path, layers=("points", "road", "tracks", "gaps"), fg=None, out=None, figsize=(9, 8)):
    R, t, lbl = level_transform()
    out = out or Outputs()
    fig, ax = plt.subplots(figsize=figsize)
    objs = render_bev_frame(ax, store, out, i, R, t, lbl, layers, fg)
    fig.tight_layout()
    fig.savefig(paths.out_path(path), dpi=cfg().get("bev", {}).get("dpi", 110), facecolor="white")
    plt.close(fig)
    return objs


def animate_bev(store, frames, path, layers=("points", "road", "tracks", "gaps"), fps=5, fg=None,
                out=None, figsize=(8, 7), dpi=90, progress=None) -> Path:
    """Animated BEV over the given frame indices -> .gif (pillow) or .mp4 (OpenCV)."""
    R, t, lbl = level_transform()
    out = out or Outputs()
    frames = list(frames)
    fig, ax = plt.subplots(figsize=figsize)
    p = paths.out_path(path)

    def draw(k):
        ax.clear()
        render_bev_frame(ax, store, out, frames[k], R, t, lbl, layers, fg)
        if progress:
            progress(k + 1, len(frames))
        return []

    if p.suffix.lower() == ".mp4":
        import cv2
        vw = None
        for k in range(len(frames)):
            draw(k)
            fig.canvas.draw()
            img = np.asarray(fig.canvas.buffer_rgba())[:, :, :3]
            if vw is None:
                vw = cv2.VideoWriter(str(p), cv2.VideoWriter_fourcc(*"mp4v"), fps, (img.shape[1], img.shape[0]))
            vw.write(img[:, :, ::-1].copy())
        vw.release()
    else:
        ani = animation.FuncAnimation(fig, draw, frames=len(frames), blit=False)
        ani.save(str(p), writer=animation.PillowWriter(fps=fps), dpi=dpi)
    plt.close(fig)
    return p


def contact_sheet(store, frames, path, fg: Foreground, rm: dict | None, ncols=6, c=None,
                  x_lim=None, y_lim=None, title=""):
    """Grid of small BEV foreground panels (moving points only; NO automated boxes) with the
    counting line, for manual vehicle counting."""
    c = c or cfg()
    R, t, lbl = level_transform()
    frames = list(frames)
    nrows = math.ceil(len(frames) / ncols)
    fig, axs = plt.subplots(nrows, ncols, figsize=(3.1 * ncols, 2.9 * nrows))
    axs = np.atleast_1d(axs).ravel()
    fc = c.get("foreground", {})
    t0 = store.meta.sensor_ts.iloc[0]
    for ax, i in zip(axs, frames):
        fr = store.frame(i)
        xyz = apply(R, t, fr.xyz)
        mk = fg.mask(fr) & (xyz[:, 2] > fc.get("z_min_m", 0.3)) & (xyz[:, 2] < fc.get("z_max_m", 5.0))
        bb = dict(c.get("bev", {}))
        if x_lim:
            bb["x_lim"] = x_lim
        if y_lim:
            bb["y_lim"] = y_lim
        setup_bev_axes(ax, bb, f"f{i}  t={fr.sensor_ts - t0:.1f}s")
        draw_points(ax, xyz[~mk], color="#3a3a3a", s=0.3, max_points=8000)
        draw_points(ax, xyz[mk], values=xyz[mk, 2], vmin=0, vmax=4, s=1.6)
        draw_road(ax, rm)
        ax.tick_params(labelsize=5)
        ax.set_xlabel("")
        ax.set_ylabel("")
    for ax in axs[len(frames):]:
        ax.axis("off")
    fig.suptitle(title + f"\n{lbl}; cyan/colour = moving points (range < background - "
                 f"{fg.drop} m), grey = static scene, magenta = counting line", fontsize=9)
    fig.tight_layout()
    fig.savefig(paths.out_path(path), dpi=95)
    plt.close(fig)
    return path


def time_space(store, frames, fg: Foreground, rm: dict, c=None):
    """Foreground points projected on the road axis: arrays (t_rel, s, d, z) for a time-space plot."""
    c = c or cfg()
    R, t, _ = level_transform()
    fc = c.get("foreground", {})
    ax_ = np.asarray(rm["axis"], float)
    lat = np.asarray(rm.get("lateral", [-ax_[1], ax_[0]]), float)
    org = np.asarray(rm.get("origin", [0, 0]), float)
    z = rm.get("observation_zone") or {}
    t0 = store.meta.sensor_ts.iloc[0]
    T, S, D = [], [], []
    for i in frames:
        fr = store.frame(i)
        xyz = apply(R, t, fr.xyz)
        mk = fg.mask(fr) & (xyz[:, 2] > fc.get("z_min_m", 0.3)) & (xyz[:, 2] < fc.get("z_max_m", 5.0))
        p = xyz[mk, :2] - org
        s, d = p @ ax_, p @ lat
        k = np.ones(len(s), bool)
        if z:
            k = (s > z.get("s_min", -1e9)) & (s < z.get("s_max", 1e9)) & (d > z.get("d_min", -1e9)) & (d < z.get("d_max", 1e9))
        T.append(fr.t[mk][k] - t0)
        S.append(s[k])
        D.append(d[k])
    return np.concatenate(T) if T else np.zeros(0), np.concatenate(S) if S else np.zeros(0), \
        np.concatenate(D) if D else np.zeros(0)


# ----------------------------------------------------------------- views
VIEWS_DIR = "outputs/visualizations/views"


def pick_busy_frame(store, fg: Foreground, out: Outputs, step=10) -> int:
    """Frame with the most confirmed tracks (if tracks exist) else the most moving points."""
    ts = out.track_states
    if ts is not None and len(ts):
        r = ts[ts.get("state", pd.Series("confirmed", index=ts.index)) != "tentative"]
        if len(r):
            return int(r.groupby("frame").size().idxmax())
    R, t, _ = level_transform()
    best, bi = -1, int(store.usable()[0])
    for i in store.usable()[::step]:
        fr = store.frame(i)
        z = apply(R, t, fr.xyz)[:, 2]
        n = int((fg.mask(fr) & (z > 0.3)).sum())
        if n > best:
            best, bi = n, int(i)
    return bi


def occupancy(store, fg: Foreground, step=5, c=None):
    c = c or cfg()
    b = c.get("bev", {})
    xl, yl = b.get("x_lim", [0, 45]), b.get("y_lim", [-35, 20])
    R, t, _ = level_transform()
    H = np.zeros((int((xl[1] - xl[0]) * 4), int((yl[1] - yl[0]) * 4)))
    for i in store.usable()[::step]:
        fr = store.frame(i)
        xyz = apply(R, t, fr.xyz)
        m = fg.mask(fr) & (xyz[:, 2] > 0.3) & (xyz[:, 2] < 5)
        h, _, _ = np.histogram2d(xyz[m, 0], xyz[m, 1], bins=H.shape, range=[xl, yl])
        H += h
    return H, xl, yl


def make_views(store, out: Outputs | None = None, log=None, which=None) -> dict:
    """Render spec views 1-9 (+ occupancy) into outputs/visualizations/views/.
    Returns a manifest {view: {"status": "ok"|"not available", "files": [...], "reason": ...}}."""
    import open3d as o3d
    from . import viz
    out = out or Outputs()
    c = cfg()
    fc = c.get("foreground", {})
    fg = Foreground(store, fc.get("n_background_frames", 300), fc.get("min_range_drop_m", 0.6))
    R, t, lbl = level_transform()
    o = c.get("o3d", {})
    gc = c.get("ground_removed", {})
    zc = c.get("bev", {}).get("z_color_range", [-0.3, 4.0])
    man = {}
    V = VIEWS_DIR

    def o3d_png(geoms, path):
        viz.render_o3d(geoms, paths.out_path(path), o.get("front"), o.get("lookat"), o.get("up"),
                       o.get("zoom", 0.3), tuple(o.get("size", [1400, 900])), o.get("point_size", 2.0))
        return path

    def run(name, fn):
        if which and name not in which:
            return
        try:
            r = fn()
            man[name] = r if isinstance(r, dict) else {"status": "ok", "files": r}
        except Exception as e:  # a view failing must not stop the others
            man[name] = {"status": "error", "reason": f"{type(e).__name__}: {e}"}
        if log:
            log.info("view %s: %s", name, man[name])

    fi = pick_busy_frame(store, fg, out)
    fr = store.frame(fi)
    xyz = apply(R, t, fr.xyz)
    man["_frame"] = {"frame": fi, "frame_label": lbl}

    def v1():
        col = viz.colormap(xyz[:, 2], zc[0], zc[1])
        a = o3d_png([viz.make_pcd(xyz, col), o3d.geometry.TriangleMesh.create_coordinate_frame(2.0)],
                    f"{V}/01_raw_o3d.png")
        b = f"{V}/01_raw_bev.png"
        bev_png(store, fi, b, layers=("points",), out=out)
        return [a, b]

    def v2():
        roi = (xyz[:, 0] > 0) & (xyz[:, 0] < c["bev"]["x_lim"][1]) & (xyz[:, 1] > c["bev"]["y_lim"][0]) & \
              (xyz[:, 1] < c["bev"]["y_lim"][1]) & (xyz[:, 2] > -1) & (xyz[:, 2] < 8)
        pc = viz.make_pcd(xyz[roi])
        pc = pc.voxel_down_sample(0.1)
        pc, _ = pc.remove_statistical_outlier(16, 2.0)
        p = np.asarray(pc.points)
        pc.colors = o3d.utility.Vector3dVector(viz.colormap(p[:, 2], zc[0], zc[1]))
        a = o3d_png([pc], f"{V}/02_preprocessed_o3d.png")
        return {"status": "ok", "files": [a], "note": f"visualization-level preprocessing (ROI crop, 0.1 m voxel, "
                f"statistical outlier removal): {roi.sum()} -> {len(p)} points; pipeline preprocessing is A2's 07_preprocess"}

    def v3():
        ng = (xyz[:, 2] > gc.get("z_min_m", 0.25)) & (xyz[:, 2] < gc.get("z_max_m", 6))
        col = viz.colormap(xyz[:, 2], zc[0], zc[1])
        col[~ng] = 0.3
        a = o3d_png([viz.make_pcd(xyz, col)], f"{V}/03_ground_removed_o3d.png")
        fig, axs = plt.subplots(1, 2, figsize=(15, 7))
        for ax, m, tt in [(axs[0], xyz[:, 2] <= gc.get("z_min_m", 0.25), "ground (z <= %.2f m)" % gc.get("z_min_m", 0.25)), (axs[1], ng, "non-ground")]:
            setup_bev_axes(ax, c["bev"], f"frame {fi}: {tt}\n{lbl}")
            draw_points(ax, xyz[m], vmin=zc[0], vmax=zc[1])
        fig.tight_layout()
        b = f"{V}/03_ground_removed_bev.png"
        fig.savefig(paths.out_path(b), dpi=90)
        plt.close(fig)
        return {"status": "ok", "files": [a, b], "note": f"height threshold in {lbl} (visualization re-implementation)"}

    def v4():
        if out.detections is None:
            return {"status": "not available", "reason": "outputs/detections/detections.csv missing"}
        dets = out.detections_at(fi)
        g = [viz.make_pcd(xyz, viz.colormap(xyz[:, 2], zc[0], zc[1]))]
        g += [viz.box_lineset([d["x"], d["y"], d["z"]], [d["l"], d["w"], d["h"]], d["yaw"]) for d in dets]
        a = o3d_png(g, f"{V}/04_detections_o3d.png")
        b = f"{V}/04_detections_bev.png"
        bev_png(store, fi, b, layers=("points", "detections"), out=out)
        return [a, b]

    def v5():
        if out.track_states is None:
            return {"status": "not available", "reason": "outputs/tracking/track_states.csv missing"}
        b = f"{V}/05_tracking_bev.png"
        bev_png(store, fi, b, layers=("points", "tracks", "road"), out=out)
        trks = out.tracks_at(fi)
        g = [viz.make_pcd(xyz, viz.colormap(xyz[:, 2], zc[0], zc[1]))]
        g += [viz.box_lineset([d["x"], d["y"], d["z"]], [d["l"], d["w"], d["h"]], d["yaw"], track_color(d["id"])[:3])
              for d in trks]
        a = o3d_png(g, f"{V}/05_tracking_o3d.png")
        return [b, a]

    H, xl, yl = occupancy(store, fg)

    def v0():
        fig, ax = plt.subplots(figsize=(9, 8))
        ax.imshow(np.log1p(H), origin="lower", extent=[yl[0], yl[1], xl[0], xl[1]], cmap="magma", aspect="equal")
        ax.set_xlim(yl[1], yl[0])
        draw_road(ax, out.road_model)
        ax.set_title(f"Moving-point occupancy over the capture (log counts, every 5th frame)\n{lbl}", fontsize=9)
        ax.set_xlabel("y (m, left +)")
        ax.set_ylabel("x (m, forward)")
        p = f"{V}/00_occupancy_heatmap.png"
        fig.savefig(paths.out_path(p), dpi=100)
        plt.close(fig)
        return [p]

    def traj_plot(color_of, title, path, legend):
        ts = out.track_states
        fig, ax = plt.subplots(figsize=(9, 8))
        ax.imshow(np.log1p(H), origin="lower", extent=[yl[0], yl[1], xl[0], xl[1]], cmap="gray", aspect="equal", alpha=0.6)
        ax.set_xlim(yl[1], yl[0])
        for tid, g in ts[ts.get("state", "confirmed") != "tentative"].groupby("track_id"):
            ax.plot(g.y, g.x, "-", color=color_of(tid), lw=0.7, alpha=0.8)
        draw_road(ax, out.road_model)
        for k, col in legend.items():
            ax.plot([], [], color=col, label=k)
        ax.legend(fontsize=7, loc="upper left")
        ax.set_title(title + f"\n{lbl}", fontsize=9)
        fig.savefig(paths.out_path(path), dpi=100)
        plt.close(fig)
        return path

    def v6():
        ce = out.crossing_events
        if ce is None:
            return {"status": "not available", "reason": "outputs/traffic_analytics/crossing_events.csv missing"}
        fig, axs = plt.subplots(1, 2, figsize=(15, 6))
        tc = first_col(ce, "t_cross", "t")
        t0 = store.meta.sensor_ts.iloc[0]
        for d, g in ce.groupby("direction"):
            tt = np.sort(g[tc].to_numpy() - t0)
            axs[0].step(tt, np.arange(1, len(tt) + 1), where="post", label=f"direction {d} ({len(tt)})")
        axs[0].set_xlabel("time since capture start (s)")
        axs[0].set_ylabel("cumulative crossings")
        axs[0].legend()
        axs[0].set_title("Counting-line crossings (crossing_events.csv)")
        if "category" in ce:
            pd.crosstab(ce["category"], ce["direction"]).plot.bar(ax=axs[1])
            axs[1].set_title("Crossings by category and direction")
        fig.tight_layout()
        p = f"{V}/06_counting.png"
        fig.savefig(paths.out_path(p), dpi=100)
        plt.close(fig)
        b = f"{V}/06_counting_bev.png"
        bev_png(store, fi, b, layers=("points", "road", "tracks"), out=out)
        return [p, b]

    def v7():
        vc = out.vehicle_classes
        if vc is None or out.track_states is None:
            return {"status": "not available", "reason": "vehicle_classes.csv or track_states.csv missing"}
        cats = sorted(vc["category"].astype(str).unique())
        cmap = {k: plt.get_cmap("tab10")(i % 10) for i, k in enumerate(cats)}
        cat = dict(zip(vc.track_id, vc.category.astype(str)))
        a = traj_plot(lambda tid: cmap.get(cat.get(tid), (0.5, 0.5, 0.5, 1)), "Trajectories by size category (heuristic)",
                      f"{V}/07_size_trajectories.png", cmap)
        fig, ax = plt.subplots(figsize=(8, 6))
        lc = first_col(vc, "l", "l_used", "length")
        hc = first_col(vc, "h", "h_used", "height")
        if lc and hc:
            for k in cats:
                g = vc[vc.category.astype(str) == k]
                ax.scatter(g[lc], g[hc], s=12, color=cmap[k], label=f"{k} ({len(g)})")
            ax.set_xlabel(f"{lc} (m)")
            ax.set_ylabel(f"{hc} (m)")
            ax.legend(fontsize=8)
            ax.set_title("Size classification: length vs height per track")
        p = f"{V}/07_size_scatter.png"
        fig.savefig(paths.out_path(p), dpi=100)
        plt.close(fig)
        return [a, p]

    def v8():
        td = out.track_direction
        if td is None or out.track_states is None:
            return {"status": "not available", "reason": "track_direction.csv or track_states.csv missing"}
        cmap = {"A": "tab:red", "B": "tab:blue", "stationary": "tab:gray", "uncertain": "tab:olive"}
        dn = dict(zip(td.track_id, td.direction.astype(str)))
        a = traj_plot(lambda tid: cmap.get(dn.get(tid), "white"), "Trajectories by direction", f"{V}/08_direction.png", cmap)
        return [a]

    def v9():
        ev = out.tg_events
        gt = out.gap_timeseries
        if ev is None and gt is None:
            return {"status": "not available", "reason": "outputs/tailgating_events/events.csv and gap_timeseries.csv missing"}
        files = []
        fcol = first_col(ev, "frame", "frame_start", "start_frame") if ev is not None else None
        tcol = first_col(ev, "t_start", "start_t", "t", "time") if ev is not None else None
        f9 = None
        if ev is not None and len(ev):
            if fcol:
                f9 = int(ev.iloc[0][fcol])
            elif tcol:
                f9 = int(np.argmin(np.abs(store.meta.sensor_ts.to_numpy() - float(ev.iloc[0][tcol]))))
        if f9 is None and gt is not None and "frame" in gt:
            gc_ = first_col(gt, "gap_m", "spacing_m", "gap")
            f9 = int(gt.loc[gt[gc_].idxmin(), "frame"]) if gc_ else int(gt.frame.iloc[0])
        if f9 is not None:
            p = f"{V}/09_tailgating_bev.png"
            bev_png(store, f9, p, layers=("points", "road", "tracks", "gaps"), out=out)
            files.append(p)
        if gt is not None:
            hc = first_col(gt, "headway_s", "time_headway_s", "headway")
            gc_ = first_col(gt, "gap_m", "spacing_m", "gap")
            fig, axs = plt.subplots(1, 2, figsize=(14, 5))
            if hc:
                axs[0].hist(gt[hc].replace([np.inf, -np.inf], np.nan).dropna().clip(upper=10), bins=50)
                axs[0].set_xlabel("time headway (s, clipped at 10)")
                axs[0].set_title("Headway distribution (gap_timeseries.csv; preliminary)")
            if gc_:
                axs[1].hist(gt[gc_].dropna().clip(upper=80), bins=50, color="tab:orange")
                axs[1].set_xlabel("gap (m, clipped at 80)")
                axs[1].set_title("Spacing distribution (preliminary)")
            p = f"{V}/09_tailgating_hist.png"
            fig.tight_layout()
            fig.savefig(paths.out_path(p), dpi=100)
            plt.close(fig)
            files.append(p)
        return files

    for name, fn in [("00_occupancy", v0), ("01_raw", v1), ("02_preprocessed", v2), ("03_ground_removed", v3),
                     ("04_detections", v4), ("05_tracking", v5), ("06_counting", v6), ("07_size", v7),
                     ("08_direction", v8), ("09_tailgating", v9)]:
        run(name, fn)
    from .common import save_json
    save_json(man, f"{V}/manifest.json")
    return man


def make_animation(store, out: Outputs | None = None, t_start_s=None, window_s=None, log=None) -> dict:
    """17_tracking_animation.gif: tracks+gaps if tracks exist, else raw points + moving points."""
    out = out or Outputs()
    c = cfg()
    a = c.get("animation", {})
    window_s = window_s or a.get("default_window_s", 20.0)
    us = store.usable()
    have_trk = out.track_states is not None
    if t_start_s is None:
        if have_trk:   # densest 20 s of confirmed tracks
            ts = out.track_states
            n = ts.groupby("frame").size().reindex(range(len(store)), fill_value=0).to_numpy()
            k = int(window_s * 10)
            s = np.convolve(n, np.ones(k), "valid")
            f0 = int(np.argmax(s))
        else:
            f0 = int(us[0]) + 300   # 30 s in (the briefing notes a large vehicle in early frames)
    else:
        f0 = int(np.searchsorted(store.meta.t_rel_s.to_numpy(), t_start_s))
    f1 = f0 + int(window_s * 10)
    frames = [i for i in range(f0, f1, a.get("step", 2)) if i in set(us)]
    fg = None
    if have_trk:
        layers = ("points", "road", "tracks", "gaps")
    else:
        fc = c.get("foreground", {})
        fg = Foreground(store, fc.get("n_background_frames", 300), fc.get("min_range_drop_m", 0.6))
        layers = ("points", "foreground", "road")
    p = animate_bev(store, frames, a.get("out_gif", "outputs/visualizations/17_tracking_animation.gif"),
                    layers, a.get("fps", 5), fg=fg, out=out)
    info = {"file": p.relative_to(paths.PROJECT_ROOT).as_posix(), "frames": [frames[0], frames[-1]], "n_frames": len(frames),
            "window_s": window_s, "content": "tracks + gaps" if have_trk else "raw points + moving points (no tracks yet)"}
    if log:
        log.info("animation: %s", info)
    from .common import save_json
    save_json(info, "outputs/visualizations/17_tracking_animation.json")
    return info


if __name__ == "__main__":
    import argparse
    import warnings
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    from .frames import FrameStore
    ap = argparse.ArgumentParser(description="Render report views / animation")
    ap.add_argument("--views", action="store_true")
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--animation", action="store_true")
    ap.add_argument("--t-start", type=float)
    ap.add_argument("--window", type=float)
    a = ap.parse_args()
    S = FrameStore()
    if a.views:
        print(json.dumps(make_views(S, which=a.only), indent=1, default=str))
    if a.animation:
        print(make_animation(S, t_start_s=a.t_start, window_s=a.window))
