"""3D multi-object tracker in the LEVEL frame (AB3DMOT-style), owner A4 / phase 9.

Method
------
* State per track: constant-velocity Kalman filter on a *reference point* (x, y, vx, vy).
  Height z is smoothed by an EMA; box sizes are kept as per-track sample lists
  (median / p90 reported, because detector dims are lower bounds of the true size).
* Time: every prediction uses the detection's own acquisition time ``t`` (sensor clock,
  mean time of the object's points), never a fixed 0.1 s, because one frame is read out
  over 95.7 ms (consecutive detections of one object can be 0.0-0.2 s apart).
* Reference point ("visible-side bias"): a roadside sensor sees only the faces turned
  towards it, so the observed box is shrunk towards the sensor and its centre moves as
  the visible face changes.  In ``size_compensated`` mode the observed centre is shifted
  *away from the sensor* along the box's long and short axes by half the size deficit
  ``(track_p90_size - observed_size)/2`` (clipped), i.e. the filter tracks an estimate of
  the full-box centre anchored on the visible near faces.  ``centre`` mode uses raw centres.
* Association: per (track, detection) pair the track is predicted to the detection time;
  cost = Mahalanobis distance^2 (S = HPH^T + R) + size_weight * size dissimilarity
  (height and width).  Gates: Mahalanobis chi2 gate AND a physical gate
  ``|z - x_last| <= gate_base + max_speed * dt`` (dt from the actual timestamps); tentative
  tracks additionally require |dh| + |dw| <= tentative_size_gate_m (their velocity is still
  unknown, so position alone cannot stop static clutter from capturing an entering vehicle).
  A track is only confirmed if its filtered speed is <= max_speed.
  Assignment: Hungarian (scipy.optimize.linear_sum_assignment).
* Management: unmatched detection -> tentative track; confirmed after N hits within the
  last M frames; confirmed tracks coast (prediction only, ``det_id=-1``, state
  ``coasted``) up to K frames, then are deleted; tentative tracks die after a few misses.
  Trailing coasted rows are trimmed when a track terminates (optional).

Row ``state`` is the *online* state at that frame (a track's first hits are ``tentative``
even if it is confirmed later); use ``tracks_summary.confirmed`` to select tracks.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import linear_sum_assignment

BIG = 1e9

STATE_COLS = ["track_id", "frame", "t", "x", "y", "z", "vx", "vy", "speed", "heading",
              "l", "w", "h", "det_id", "state", "n_hits"]
SUMMARY_COLS = ["track_id", "first_frame", "last_frame", "t_first", "t_last", "duration_s",
                "n_hits", "confirmed", "x_first", "y_first", "x_last", "y_last", "disp_m",
                "path_len_m", "mean_speed", "median_speed", "l_med", "w_med", "h_med",
                "l_p90", "w_p90", "h_p90", "n_truncated", "cls_votes", "group_hint"]
MOTOR_CLASSES = ("car", "large_vehicle", "two_wheeler")
NONMOTOR_CLASSES = ("pedestrian",)


def default_config() -> dict:
    return {
        "kalman": {"sigma_accel": 3.0, "sigma_meas": 0.35, "sigma_meas_trunc": 0.8,
                   "sigma_v0": 15.0, "z_alpha": 0.3},
        "reference_point": {"mode": "size_compensated", "min_hits_for_size": 3,
                            "max_shift_m": 2.5, "sensor_xy": [0.0, 0.0]},
        "association": {"max_speed_mps": 40.0, "gate_base_m": 1.5, "maha_gate": 13.8,
                        "size_weight": 0.5, "size_scale_m": 0.6, "min_dt_s": 0.005,
                        "tentative_size_gate_m": 1.6},
        "management": {"confirm_hits": 3, "confirm_window": 5, "max_coast_frames": 8,
                       "max_coast_frames_stationary": 30, "stationary_speed_mps": 0.5,
                       "tentative_max_misses": 2, "trim_trailing_coast": True},
        # per dominant (size-only) class of the track: overrides of sigma_accel / max_speed_mps /
        # gate_base_m.  Gates stay loose enough for misclassified riders ("pedestrian" at 6 m/s).
        "class_params": {},
        "class_gate": {"min_votes": 3, "min_share": 0.6,
                       "incompatible": [["pedestrian", "car"], ["pedestrian", "large_vehicle"]]},
        "group_hint": {"min_share": 0.6},
    }


def merge_config(cfg: dict | None) -> dict:
    out = default_config()
    for k, v in (cfg or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = {**out[k], **v}
        else:
            out[k] = v
    return out


@dataclass
class Detections:
    """Detections of one frame as arrays (columns of the detections.csv contract)."""
    t: np.ndarray
    det_id: np.ndarray
    cx: np.ndarray
    cy: np.ndarray
    cz: np.ndarray
    l: np.ndarray
    w: np.ndarray
    h: np.ndarray
    yaw: np.ndarray
    truncated: np.ndarray
    cls: np.ndarray | None = None

    @classmethod
    def from_frame(cls, df) -> "Detections":
        tr = df["truncated"] if "truncated" in df else np.zeros(len(df), bool)
        tr = np.asarray(tr).astype(str)
        tr = np.isin(np.char.lower(tr), ["true", "1", "1.0", "yes"])
        g = lambda c: np.asarray(df[c], np.float64)  # noqa: E731
        c = (np.asarray(df["cls"]).astype(str) if "cls" in df
             else np.full(len(df), "unknown"))
        return cls(g("t"), np.asarray(df["det_id"], np.int64), g("cx"), g("cy"), g("cz"),
                   g("l"), g("w"), g("h"), g("yaw"), tr, np.char.lower(c))

    def cls_of(self, j):
        return "unknown" if self.cls is None else str(self.cls[j])

    def __len__(self):
        return len(self.t)


@dataclass
class Track:
    id: int
    x: np.ndarray            # [x, y, vx, vy]
    P: np.ndarray
    t_last: float
    z: float
    hits_hist: deque
    n_hits: int = 1
    misses: int = 0
    confirmed: bool = False
    alive: bool = True
    sizes: list = field(default_factory=list)   # (l, w, h, truncated)
    rows: list = field(default_factory=list)
    votes: dict = field(default_factory=dict)   # size-only class -> number of hits

    def dominant(self, min_votes=1, min_share=0.0):
        """Dominant class if it has >= min_votes hits and >= min_share of the votes, else None."""
        n = sum(self.votes.values())
        if not n:
            return None
        c, k = max(self.votes.items(), key=lambda kv: kv[1])
        return c if (k >= min_votes and k / n >= min_share) else None

    def size_est(self, q=90):
        s = np.asarray([r[:3] for r in self.sizes], float)
        nt = np.asarray([not r[3] for r in self.sizes], bool)
        if nt.sum() >= 2:      # prefer non-truncated samples
            s = s[nt]
        return np.percentile(s, q, axis=0)


def _F(dt):
    F = np.eye(4)
    F[0, 2] = F[1, 3] = dt
    return F


def _Q(dt, sa):
    q = sa * sa
    a, b, c = dt ** 4 / 4, dt ** 3 / 2, dt ** 2
    return q * np.array([[a, 0, b, 0], [0, a, 0, b], [b, 0, c, 0], [0, b, 0, c]])


class Tracker:
    def __init__(self, cfg: dict | None = None):
        self.cfg = merge_config(cfg)
        k, r, a, m = (self.cfg[s] for s in ("kalman", "reference_point", "association", "management"))
        self.k, self.r, self.a, self.m = k, r, a, m
        self.sensor_xy = np.asarray(r["sensor_xy"], float)
        self.cg = self.cfg["class_gate"]
        self.incompat = {frozenset(p) for p in self.cg.get("incompatible", [])}
        self.tracks: list[Track] = []      # alive
        self.finished: list[Track] = []
        self.next_id = 1
        self.last_frame = None
        self.n_assigned = 0
        self.n_dets = 0

    # ------------------------------------------------------------ measurement model
    def reference_point(self, trk: Track | None, d: Detections) -> np.ndarray:
        """(n, 2) reference points of all detections w.r.t. a track (size compensation)."""
        z = np.stack([d.cx, d.cy], 1)
        if self.r["mode"] != "size_compensated" or trk is None \
                or len(trk.sizes) < self.r["min_hits_for_size"]:
            return z
        L, W, _ = trk.size_est(90)
        u = np.stack([np.cos(d.yaw), np.sin(d.yaw)], 1)          # long axis
        p = np.stack([-u[:, 1], u[:, 0]], 1)                      # short axis
        away = z - self.sensor_xy
        su = np.sign(np.sum(u * away, 1)); su[su == 0] = 1
        sp = np.sign(np.sum(p * away, 1)); sp[sp == 0] = 1
        mx = self.r["max_shift_m"]
        dl = np.clip((L - d.l) / 2, 0, mx)
        dw = np.clip((W - d.w) / 2, 0, mx)
        return z + (su * dl)[:, None] * u + (sp * dw)[:, None] * p

    def _R(self, truncated: bool):
        s = self.k["sigma_meas_trunc"] if truncated else self.k["sigma_meas"]
        return np.eye(2) * s * s

    def cp(self, trk: Track) -> dict:
        """Class-aware parameters (sigma_accel, max_speed_mps, gate_base_m) of a track."""
        out = {"sigma_accel": self.k["sigma_accel"], "max_speed_mps": self.a["max_speed_mps"],
               "gate_base_m": self.a["gate_base_m"]}
        c = trk.dominant(self.cg["min_votes"], self.cg["min_share"])
        if c is not None:
            out.update(self.cfg["class_params"].get(c) or {})
        return out

    def _predict(self, trk: Track, t: float, sa: float | None = None):
        dt = max(t - trk.t_last, 0.0)
        F = _F(dt)
        sa = self.cp(trk)["sigma_accel"] if sa is None else sa
        return F @ trk.x, F @ trk.P @ F.T + _Q(dt, sa)

    # ------------------------------------------------------------ main step
    def step(self, frame: int, t_frame: float, d: Detections) -> None:
        a = self.a
        nT, nD = len(self.tracks), len(d)
        self.n_dets += nD
        cost = np.full((nT, nD), BIG)
        zs = {}
        for i, trk in enumerate(self.tracks):
            if nD == 0:
                break
            z = self.reference_point(trk, d)
            zs[i] = z
            cp = self.cp(trk)
            dt = np.maximum(d.t - trk.t_last, a["min_dt_s"])
            # physical gate: displacement from last filtered position vs max speed * dt
            disp = np.hypot(z[:, 0] - trk.x[0], z[:, 1] - trk.x[1])
            ok = disp <= cp["gate_base_m"] + cp["max_speed_mps"] * dt
            hs = trk.size_est(50)
            dom = trk.dominant(self.cg["min_votes"], self.cg["min_share"])
            for j in np.nonzero(ok)[0]:
                # class gate: a track that is clearly a pedestrian never takes a (non-truncated)
                # car / large-vehicle detection and vice versa (no ped+vehicle track merging)
                if dom is not None and not d.truncated[j] and \
                        frozenset((dom, d.cls_of(j))) in self.incompat:
                    continue
                xp, Pp = self._predict(trk, d.t[j], cp["sigma_accel"])
                S = Pp[:2, :2] + self._R(bool(d.truncated[j]))
                rr = z[j] - xp[:2]
                d2 = float(rr @ np.linalg.solve(S, rr))
                if d2 > a["maha_gate"]:
                    continue
                dsz = abs(d.h[j] - hs[2]) + abs(d.w[j] - hs[1])
                if not trk.confirmed and dsz > a["tentative_size_gate_m"]:
                    continue    # young track (velocity unknown): don't let clutter grab a vehicle
                sz = dsz / a["size_scale_m"]
                cost[i, j] = d2 + a["size_weight"] * min(sz, 4.0)
        assigned_t, assigned_d = set(), set()
        if nT and nD:
            ri, ci = linear_sum_assignment(cost)
            for i, j in zip(ri, ci):
                if cost[i, j] >= BIG:
                    continue
                self._update(self.tracks[i], frame, d, j, zs[i][j])
                assigned_t.add(i); assigned_d.add(j)
        self.n_assigned += len(assigned_d)
        # unmatched tracks: miss / coast / delete
        for i, trk in enumerate(self.tracks):
            if i in assigned_t:
                continue
            trk.misses += 1
            trk.hits_hist.append(False)
            if trk.confirmed:
                still = math.hypot(trk.x[2], trk.x[3]) < self.m["stationary_speed_mps"]
                kmax = self.m["max_coast_frames_stationary"] if still else self.m["max_coast_frames"]
                if trk.misses > kmax:
                    trk.alive = False
                else:
                    if t_frame > trk.t_last:
                        trk.x, trk.P = self._predict(trk, t_frame)
                        trk.t_last = t_frame
                    self._row(trk, frame, trk.t_last, -1, "coasted")
            elif trk.misses > self.m["tentative_max_misses"] or \
                    sum(trk.hits_hist) + (self.m["confirm_window"] - len(trk.hits_hist)) < self.m["confirm_hits"]:
                trk.alive = False
        # births
        for j in range(nD):
            if j not in assigned_d:
                self._birth(frame, d, j)
        for trk in self.tracks:
            if not trk.alive:
                self._terminate(trk)
        self.tracks = [t for t in self.tracks if t.alive]
        self.last_frame = frame

    def _update(self, trk: Track, frame: int, d: Detections, j: int, z: np.ndarray):
        xp, Pp = self._predict(trk, d.t[j])
        R = self._R(bool(d.truncated[j]))
        S = Pp[:2, :2] + R
        K = Pp[:, :2] @ np.linalg.inv(S)
        trk.x = xp + K @ (z - xp[:2])
        trk.P = (np.eye(4) - K[:, :2] @ np.eye(4)[:2]) @ Pp
        trk.P = 0.5 * (trk.P + trk.P.T)
        trk.t_last = float(d.t[j])
        trk.z = (1 - self.k["z_alpha"]) * trk.z + self.k["z_alpha"] * float(d.cz[j])
        trk.n_hits += 1
        trk.misses = 0
        trk.hits_hist.append(True)
        trk.sizes.append((float(d.l[j]), float(d.w[j]), float(d.h[j]), bool(d.truncated[j])))
        c = d.cls_of(j)
        trk.votes[c] = trk.votes.get(c, 0) + 1
        if not trk.confirmed and sum(trk.hits_hist) >= self.m["confirm_hits"] \
                and math.hypot(trk.x[2], trk.x[3]) <= self.cp(trk)["max_speed_mps"]:
            trk.confirmed = True        # physically implausible speed => stays tentative
        self._row(trk, frame, trk.t_last, int(d.det_id[j]), "confirmed" if trk.confirmed else "tentative")

    def _birth(self, frame: int, d: Detections, j: int):
        P = np.diag([self.k["sigma_meas"] ** 2] * 2 + [self.k["sigma_v0"] ** 2] * 2)
        if d.truncated[j]:
            P[0, 0] = P[1, 1] = self.k["sigma_meas_trunc"] ** 2
        trk = Track(id=self.next_id, x=np.array([d.cx[j], d.cy[j], 0.0, 0.0]), P=P,
                    t_last=float(d.t[j]), z=float(d.cz[j]),
                    hits_hist=deque([True], maxlen=self.m["confirm_window"]))
        trk.sizes.append((float(d.l[j]), float(d.w[j]), float(d.h[j]), bool(d.truncated[j])))
        trk.votes[d.cls_of(j)] = 1
        if self.m["confirm_hits"] <= 1:
            trk.confirmed = True
        self.next_id += 1
        self.tracks.append(trk)
        self._row(trk, frame, trk.t_last, int(d.det_id[j]), "confirmed" if trk.confirmed else "tentative")

    def _row(self, trk: Track, frame: int, t: float, det_id: int, state: str):
        vx, vy = float(trk.x[2]), float(trk.x[3])
        L, W, H = trk.size_est(90)
        trk.rows.append((trk.id, int(frame), float(t), float(trk.x[0]), float(trk.x[1]), float(trk.z),
                         vx, vy, math.hypot(vx, vy), math.atan2(vy, vx), float(L), float(W), float(H),
                         int(det_id), state, int(trk.n_hits)))

    def _terminate(self, trk: Track):
        if self.m["trim_trailing_coast"]:
            while trk.rows and trk.rows[-1][13] == -1:
                trk.rows.pop()
        self.finished.append(trk)

    def finish(self):
        for trk in self.tracks:
            self._terminate(trk)
        self.tracks = []

    # ------------------------------------------------------------ outputs
    def all_tracks(self) -> list[Track]:
        return sorted(self.finished + self.tracks, key=lambda t: t.id)

    def states_table(self):
        import pandas as pd
        rows = [r for trk in self.all_tracks() for r in trk.rows]
        return pd.DataFrame(rows, columns=STATE_COLS)


def group_hint(votes: dict, min_share: float = 0.6) -> str:
    """Size-only group hint from per-frame class votes (A5 assigns the final group with speed)."""
    n = sum(votes.values())
    if not n:
        return "unknown"
    motor = sum(votes.get(c, 0) for c in MOTOR_CLASSES) / n
    nonm = sum(votes.get(c, 0) for c in NONMOTOR_CLASSES) / n
    if motor >= min_share:
        return "motor_vehicle"
    if nonm >= min_share:
        return "non_motorized"
    return "unknown"


def summarize(states, tracks: list[Track], group_min_share: float = 0.6):
    """tracks_summary.csv rows from the state table + per-track size samples."""
    import json
    import pandas as pd
    by = {tid: g for tid, g in states.groupby("track_id", sort=True)}
    out = []
    for trk in tracks:
        g = by.get(trk.id)
        if g is None or g.empty:
            continue
        g = g.sort_values("frame")
        xy = g[["x", "y"]].to_numpy()
        seg = np.hypot(*np.diff(xy, axis=0).T).sum() if len(g) > 1 else 0.0
        sp = g["speed"].to_numpy()[g["n_hits"].to_numpy() >= 2]   # first hit has no velocity
        s = np.asarray([r[:3] for r in trk.sizes], float)
        med, p90 = np.median(s, 0), np.percentile(s, 90, 0)
        out.append({
            "track_id": trk.id, "first_frame": int(g.frame.iloc[0]), "last_frame": int(g.frame.iloc[-1]),
            "t_first": float(g.t.iloc[0]), "t_last": float(g.t.iloc[-1]),
            "duration_s": float(g.t.iloc[-1] - g.t.iloc[0]), "n_hits": int(trk.n_hits),
            "confirmed": bool(trk.confirmed),
            "x_first": xy[0, 0], "y_first": xy[0, 1], "x_last": xy[-1, 0], "y_last": xy[-1, 1],
            "disp_m": float(np.hypot(*(xy[-1] - xy[0]))), "path_len_m": float(seg),
            "mean_speed": float(sp.mean()) if len(sp) else np.nan,
            "median_speed": float(np.median(sp)) if len(sp) else np.nan,
            "l_med": med[0], "w_med": med[1], "h_med": med[2],
            "l_p90": p90[0], "w_p90": p90[1], "h_p90": p90[2],
            "n_truncated": int(sum(r[3] for r in trk.sizes)),
            "cls_votes": json.dumps(dict(sorted(trk.votes.items())), separators=(",", ":")),
            "group_hint": group_hint(trk.votes, group_min_share),
        })
    return pd.DataFrame(out, columns=SUMMARY_COLS)


def run_tracker(det_df, cfg: dict | None = None, frames=None, frame_times: dict | None = None,
                tracker: Tracker | None = None, on_frame=None):
    """Run the tracker over a detections DataFrame (contract columns).

    frames: iterable of frame indices to process (default: all frames between min and max
    in det_df).  frame_times: {frame: t} used for coasting predictions in frames without a
    detection of that track (default: median detection t of the frame, else linear fit).
    on_frame(tracker, frame, k, n) is called after each frame (progress / checkpoints).
    """
    trk = tracker or Tracker(cfg)
    det_df = det_df.sort_values(["frame", "det_id"])
    groups = {f: g for f, g in det_df.groupby("frame", sort=True)}
    if frames is None:
        frames = range(int(det_df.frame.min()), int(det_df.frame.max()) + 1) if len(det_df) else []
    frames = list(frames)
    ft = dict(frame_times or {})
    if len(det_df) >= 2:
        fit = np.polyfit(det_df.frame.to_numpy(float), det_df.t.to_numpy(float), 1)
    else:
        fit = (0.1, float(det_df.t.iloc[0]) if len(det_df) else 0.0)
    empty = Detections(*[np.zeros(0)] * 2, *[np.zeros(0)] * 7, np.zeros(0, bool))
    for k, f in enumerate(frames):
        if trk.last_frame is not None and f <= trk.last_frame:
            continue
        g = groups.get(f)
        d = Detections.from_frame(g) if g is not None else empty
        if f in ft:
            tf = ft[f]
        elif len(d):
            tf = float(np.median(d.t))
        else:
            tf = float(np.polyval(fit, f))
        trk.step(int(f), tf, d)
        if on_frame:
            on_frame(trk, f, k, len(frames))
    return trk
