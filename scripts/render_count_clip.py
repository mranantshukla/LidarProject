"""Render a top-down video clip for an independent human count.

The clip shows raw LiDAR points in road coordinates (s along the road, d across it)
with the counting line drawn. Points that are nearer than the static background are
highlighted as "moving"; nothing from detection, tracking or counting is drawn, so a
person can count crossings without seeing the pipeline's answer.

A separate answer-key file lists the pipeline's crossings in the same window, for
comparison AFTER counting.

Usage:  python scripts/render_count_clip.py --start 120 --dur 60
"""
import argparse

import _bootstrap  # noqa: F401
import cv2
import numpy as np
import pandas as pd

from lidartg import paths
from lidartg.common import load_json, save_json
from lidartg.frames import FrameStore
from lidartg.geometry import load_calibration, to_level

PX_PER_M = 40
S_MIN, S_MAX = -14.0, 14.0
D_MIN, D_MAX = -6.0, 7.0
MARGIN_TOP, MARGIN_BOTTOM = 70, 40


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", type=float, default=120.0, help="window start, s from capture start")
    ap.add_argument("--dur", type=float, default=60.0)
    ap.add_argument("--moving-margin", type=float, default=0.5, help="m nearer than background = moving")
    ap.add_argument("--annotate", action="store_true",
                    help="draw pipeline tracks: box, ID, category, direction, speed, and running counts")
    a = ap.parse_args()
    paths.announce()

    store = FrameStore()
    calib = load_calibration()
    road = load_json(paths.resolve("outputs/traffic_analytics/road_model.json"))
    u, n, o = (np.array(road[k]) for k in ("axis", "lateral", "origin"))
    s_line = road["counting_line_s"]
    bg = np.load(paths.resolve("data/processed/background_range.npy")).astype(np.float32)

    t0 = float(store.meta.sensor_ts.iloc[0])
    rel = store.meta.sensor_ts.to_numpy() - t0
    usable = store.meta["usable"].to_numpy()
    frames = np.flatnonzero((rel >= a.start) & (rel < a.start + a.dur) & usable)

    W = int((S_MAX - S_MIN) * PX_PER_M)
    H = int((D_MAX - D_MIN) * PX_PER_M) + MARGIN_TOP + MARGIN_BOTTOM

    def to_px(s, d):
        x = ((s - S_MIN) * PX_PER_M).astype(np.int32)
        y = (MARGIN_TOP + (D_MAX - d) * PX_PER_M).astype(np.int32)
        return x, y

    tag = f"{int(a.start)}-{int(a.start + a.dur)}s" + ("_annotated" if a.annotate else "")
    if a.annotate:
        states = pd.read_csv(paths.resolve("outputs/tracking/track_states.csv"))
        summ = pd.read_csv(paths.resolve("outputs/tracking/tracks_summary.csv")).set_index("track_id")
        states = states[states.track_id.isin(summ.index[summ.confirmed])]
        states = states[states.frame.isin(frames)]
        by_frame = {f: g for f, g in states.groupby("frame")}
        vc = pd.read_csv(paths.resolve("outputs/traffic_analytics/vehicle_classes.csv")).set_index("track_id")
        cr = pd.read_csv(paths.resolve("outputs/traffic_analytics/crossing_events.csv")).set_index("track_id")
        cr_t = (cr.t_cross).to_dict()
        win_cr = cr[(cr.t_cross - t0 >= a.start) & (cr.t_cross - t0 < a.start + a.dur)].sort_values("t_cross")
        DIR_COL = {"A": (237, 140, 51), "B": (36, 102, 231), "uncertain": (170, 170, 170)}  # BGR
    out_dir = "outputs/visualizations/count_clip"
    video = paths.out_path(f"{out_dir}/count_clip_{tag}.mp4")
    vw = None
    for fourcc in ("avc1", "mp4v"):
        vw = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*fourcc), 10.0, (W, H))
        if vw.isOpened():
            break
    if not vw or not vw.isOpened():
        raise SystemExit("could not open a video writer")

    # static overlay: grid every 5 m, lanes, counting line
    base = np.full((H, W, 3), 20, np.uint8)
    for s in range(int(S_MIN), int(S_MAX) + 1, 5):
        x, _ = to_px(np.array([s]), np.array([0]))
        cv2.line(base, (int(x[0]), MARGIN_TOP), (int(x[0]), H - MARGIN_BOTTOM), (45, 45, 45), 1)
        cv2.putText(base, f"{s} m", (int(x[0]) + 3, H - 15), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (120, 120, 120), 1)
    for ln in road["lanes"]:
        for d in (ln["d_min"], ln["d_max"]):
            _, y = to_px(np.array([0.0]), np.array([d]))
            cv2.line(base, (0, int(y[0])), (W, int(y[0])), (60, 60, 60), 1)
    xl, _ = to_px(np.array([s_line]), np.array([0.0]))
    cv2.line(base, (int(xl[0]), MARGIN_TOP), (int(xl[0]), H - MARGIN_BOTTOM), (0, 200, 255), 2)
    cv2.putText(base, "COUNTING LINE", (int(xl[0]) + 6, MARGIN_TOP + 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 200, 255), 1)
    for ln in road["lanes"]:
        _, y = to_px(np.array([0.0]), np.array([ln["d_center"]]))
        label = "Direction A  -->" if ln["direction"] == "A" else "<--  Direction B"
        cv2.putText(base, label, (W - 190, int(y[0]) + 5), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (150, 150, 150), 1)

    for k, i in enumerate(frames):
        f = store.frame(int(i))
        p = to_level(f.xyz, calib)
        s = (p[:, :2] - o) @ u
        d = (p[:, :2] - o) @ n
        z = p[:, 2]
        r = np.linalg.norm(f.xyz, axis=1)
        b = bg[f.pixel]
        moving = (b > 0) & (r < b - a.moving_margin) & (z > 0.15) & (z < 3.0)
        keep = (s > S_MIN) & (s < S_MAX) & (d > D_MIN) & (d < D_MAX) & (z > -0.3) & (z < 4.0)
        img = base.copy()
        st = keep & ~moving
        x, y = to_px(s[st], d[st])
        img[y, x] = (90, 90, 90)
        mv = keep & moving
        x, y = to_px(s[mv], d[mv])
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                img[np.clip(y + dy, 0, H - 1), np.clip(x + dx, 0, W - 1)] = (80, 255, 120)
        wall = pd.to_datetime(f.wall_ts, unit="s", utc=True).tz_convert("Asia/Kolkata")
        cv2.putText(img, f"t = {rel[i]:6.1f} s   {wall:%H:%M:%S.%f}"[:-3] + " IST   frame " + str(i),
                    (12, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (230, 230, 230), 1)
        cv2.putText(img, "top view, road coordinates; green = moving points, grey = static",
                    (12, 52), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (150, 150, 150), 1)
        if a.annotate:
            t_now = float(store.meta.sensor_ts.iloc[i])
            for _, q in by_frame.get(int(i), pd.DataFrame()).iterrows():
                tid = int(q.track_id)
                c, sn = np.cos(q.heading), np.sin(q.heading)
                hl, hw = max(q.l, 0.3) / 2, max(q.w, 0.3) / 2
                corners = np.array([[q.x + c * dl - sn * dw, q.y + sn * dl + c * dw]
                                    for dl, dw in ((hl, hw), (hl, -hw), (-hl, -hw), (-hl, hw))])
                cs, cd = (corners - o) @ u, (corners - o) @ n
                px, py = to_px(cs, cd)
                direc = vc.direction.get(tid, "uncertain")
                col = DIR_COL.get(direc, DIR_COL["uncertain"])
                counted = tid in cr_t and cr_t[tid] <= t_now
                thick = 2 if pd.notna(q.det_id) else 1
                cv2.polylines(img, [np.stack([px, py], 1)], True, col, thick)
                cat = vc.category.get(tid, "?")
                lbl1 = f"ID {tid} {cat}"
                lbl2 = f"{direc if direc != 'uncertain' else '?'}  {q.speed * 3.6:.0f} km/h" + ("  COUNTED" if counted else "")
                tx, ty = int(px.min()), int(py.min()) - 22
                cv2.putText(img, lbl1, (tx, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.42, col, 1)
                cv2.putText(img, lbl2, (tx, ty + 15), cv2.FONT_HERSHEY_SIMPLEX, 0.42,
                            (0, 200, 255) if counted else col, 1)
            done = win_cr[win_cr.t_cross <= t_now]
            nA, nB = int((done.direction == "A").sum()), int((done.direction == "B").sum())
            cv2.putText(img, f"pipeline count in clip:  A {nA}   B {nB}   total {nA + nB}",
                        (W - 500, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 200, 255), 1)
        vw.write(img)
        if k == len(frames) // 2:
            cv2.imwrite(str(paths.out_path(f"{out_dir}/count_clip_{tag}_preview.png")), img)
    vw.release()

    # answer key: pipeline crossings in the same window (open AFTER counting)
    c = pd.read_csv(paths.resolve("outputs/traffic_analytics/crossing_events.csv"))
    c["t_rel"] = c.t_cross - t0
    w = c[(c.t_rel >= a.start) & (c.t_rel < a.start + a.dur)].sort_values("t_rel")
    key = paths.out_path(f"{out_dir}/ANSWER_KEY_{tag}.csv")
    w[["t_rel", "wall_time", "direction", "group", "category", "speed_kmh", "track_id"]].round(2).to_csv(key, index=False)
    summary = {
        "window_s": [a.start, a.start + a.dur], "frames": int(len(frames)), "video": str(video),
        "pipeline_counts": {d: {g: int(v) for g, v in w[w.direction == d].group.value_counts().items()}
                            for d in ("A", "B")},
        "pipeline_total": int(len(w)),
        "note": "Open only after counting the clip yourself.",
    }
    save_json(summary, paths.out_path(f"{out_dir}/ANSWER_KEY_{tag}.json"))
    print(f"video: {video}  ({len(frames)} frames)")


if __name__ == "__main__":
    main()
