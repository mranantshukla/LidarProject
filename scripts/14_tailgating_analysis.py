"""Phase 14: headway & tailgating analysis (PRELIMINARY measurements).

Inputs : outputs/tracking/{track_states,tracks_summary}.csv (A4),
         outputs/traffic_analytics/{road_model.json,track_direction.csv,vehicle_classes.csv,
         crossing_events.csv} (A5); optional outputs/detections/detections.csv (truncation flags).
Outputs: outputs/tailgating_events/{pairs,gap_timeseries,events}.csv, events.json, summary.json,
         vehicles.csv, lane_changes.csv, crossings.csv, sequential_pairs.csv, sensitivity.json,
         outputs/visualizations/14_*.png, outputs/reports/14_tailgating_report.md

Method (details in lidartg/tailgating.py and the report):
  road coords (s,d) -> direction-signed progress p -> robust class-bounded lengths -> lanes (+ lane
  changes) -> interpolation of every track onto a common 0.1 s grid (per-object timestamps) ->
  nearest vehicle ahead in the same direction+lane -> front-to-front distance, bumper gap
  (f2f - L_lead), relative speed, time gap, TTC -> crossing-based time headway (front point,
  counting line) -> sustained-event flagging with thresholds from configs/tailgating.yaml.

Usage: python scripts/14_tailgating_analysis.py
"""
import _bootstrap  # noqa: F401
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from lidartg import paths, status  # noqa: E402
from lidartg import tailgating as tg  # noqa: E402
from lidartg.common import load_config, save_json, setup_logging  # noqa: E402

SCRIPT = "14_tailgating_analysis.py"
OUT = "outputs/tailgating_events"
VIS = "outputs/visualizations"


def _truthy(s: pd.Series) -> pd.Series:
    return s.astype(str).str.lower().isin(["true", "1", "yes", "confirmed"])


def _col(df, names, default=None):
    for n in names:
        if n in df.columns:
            return df[n]
    return pd.Series([default] * len(df), index=df.index)


def load_inputs(cfg, log):
    I = cfg["inputs"]
    rd = lambda k: pd.read_csv(paths.resolve(I[k]))  # noqa: E731
    states, summary = rd("track_states"), rd("tracks_summary")
    with open(paths.resolve(I["road_model"]), encoding="utf-8") as f:
        road_raw = json.load(f)
    tdir, vcls, xev = rd("track_direction"), rd("vehicle_classes"), rd("crossing_events")
    det = None
    if paths.resolve(I["detections"]).exists():
        det = pd.read_csv(paths.resolve(I["detections"]), usecols=lambda c: c in ("det_id", "truncated"))
    meta = pd.read_csv(paths.resolve(I["frame_meta"])) if paths.resolve(I["frame_meta"]).exists() else None
    log.info("inputs: %d states, %d tracks, %d dir rows, %d class rows, %d crossings, detections=%s",
             len(states), len(summary), len(tdir), len(vcls), len(xev), None if det is None else len(det))
    return states, summary, road_raw, tdir, vcls, xev, det, meta


def load_queue_intervals(cfg, log):
    """Optional A5 queue output -> {track_id: [(t0, t1), ...]} (sensor clock)."""
    out = {}
    for key in ("queue_events",):
        p = paths.resolve(cfg["inputs"].get(key, ""))
        if not cfg["inputs"].get(key) or not p.exists():
            continue
        q = pd.read_csv(p)
        cols = set(q.columns)
        t0c = next((c for c in ("t_start", "t0", "t_first") if c in cols), None)
        t1c = next((c for c in ("t_end", "t1", "t_last") if c in cols), None)
        idc = next((c for c in ("track_id", "track_ids", "tracks") if c in cols), None)
        if not (t0c and t1c and idc):
            log.warning("queue file %s: unrecognised columns %s -> not used (own speed rule only)", p.name, sorted(cols))
            continue
        for _, r in q.iterrows():
            ids = r[idc]
            ids = json.loads(ids) if isinstance(ids, str) and ids.strip().startswith("[") else \
                [int(x) for x in str(ids).replace(";", ",").replace(" ", ",").split(",") if x.strip().lstrip("-").isdigit()]
            for i in ids:
                out.setdefault(int(i), []).append((float(r[t0c]), float(r[t1c])))
        log.info("queue intervals from %s: %d tracks", p.name, len(out))
    return out


def resolve_gate(road_raw, site):
    """Gate zone in road coords: A5 road_model zones.gate (data/manual) else site config manual values."""
    z = (road_raw.get("zones") or {}).get("gate") or {}
    if isinstance(z, dict) and z.get("source") in ("data", "manual") and z.get("s_min") is not None:
        return z, f"road_model ({z.get('source')})"
    zs = ((site.get("zones") or {}).get("gate") or {})
    if zs.get("s_min") is not None and zs.get("s_max") is not None:
        return zs, "site_gate5.yaml (manual)"
    return None, "unavailable (no gate zone in road_model or site config) -> gate-zone exclusion inactive"


def entry_exit_labels(road_raw, site):
    """Direction -> {'role','status','label'} applying the user rule toward gate = EXIT."""
    ee = road_raw.get("entry_exit") or {}
    dm = site.get("direction_mapping") or {}
    entry = ee.get("entry_direction") or dm.get("entry_direction")
    gate_side = ee.get("gate_side") or dm.get("gate_side")
    status_ = ee.get("status") or ("confirmed" if (entry or gate_side) and dm.get("entry_direction") else "unconfirmed")
    if not entry and gate_side in ("+s", "-s"):
        # toward gate = exit; direction A moves toward +s
        exit_dir = "A" if gate_side == "+s" else "B"
        entry = "B" if exit_dir == "A" else "A"
    out = {}
    for d in ("A", "B"):
        role = None if not entry else ("entry" if d == entry else "exit")
        if role is None:
            lab = f"Direction {d} (entry/exit mapping unconfirmed)"
            st_ = "unconfirmed"
        else:
            st_ = status_ if status_ in ("confirmed", "unconfirmed") else "unconfirmed"
            lab = f"Direction {d} ({role.upper()}{'' if st_ == 'confirmed' else ', unconfirmed'})"
        out[d] = {"role": role, "status": st_, "label": lab}
    return out, {"source_entry_exit": ee or None, "rule": "toward gate = EXIT (user)"}


def run_pipeline(states, road, direction, categories, confirmed, M, EV, gate_zone=None, queued=None):  # noqa: C901
    st = tg.vehicle_states(states, road, direction, M)
    if st.empty:
        e = pd.DataFrame()
        return st, pd.DataFrame(columns=["track_id", "length_source"]), e, e, e, tg.flag_events(None, EV, 0.1), {}
    nobs = st.groupby("track_id")["observed"].sum()
    keep = set(nobs[nobs >= int(M["min_track_observations"])].index)
    st = st[st["track_id"].isin(keep)].reset_index(drop=True)
    lens = tg.robust_lengths(st, categories, M)
    st, changes = tg.add_front_and_lanes(st, lens, road, M)
    grid = tg.resample(st, float(M["grid_dt_s"]), float(M["max_interp_gap_s"]))
    ts = tg.pair_timeseries(grid, road, M, confirmed=confirmed)
    ts = tg.tag_traffic_state(ts, float(M["slow_speed_mps"]), gate_zone, queued)
    src = dict(zip(lens["track_id"], lens["length_source"]))
    ev = tg.flag_events(ts, EV, float(M["grid_dt_s"]), src)
    return st, lens, changes, grid, ts, ev, src


def main():
    log = setup_logging("14_tailgating_analysis")
    cfg = load_config("tailgating")
    M, E, S = cfg["measurement"], cfg["events"], cfg["sensitivity"]
    try:
        site = load_config(cfg["scope"]["site_config"])
    except FileNotFoundError:
        site = {}
    scope = {**cfg["scope"], **(site.get("tailgating_scope") or {})}
    M["slow_speed_mps"] = float((site.get("queue") or {}).get("slow_speed_mps", scope["slow_speed_mps"]))
    E["min_follower_speed_mps"] = float(scope["min_follower_speed_mps"])
    E["exclude_traffic_states"] = ((["queued"] if scope.get("exclude_when_queued", True) else [])
                                   + (["gate_zone"] if scope.get("exclude_in_gate_zone", True) else []))
    EV = {**E, "occlusion_overlap_frac": M["occlusion_overlap_frac"]}
    dt = float(M["grid_dt_s"])
    outs = [f"{OUT}/{n}" for n in ("pairs.csv", "gap_timeseries.csv", "events.csv", "events.json", "summary.json")]
    with status.task(SCRIPT, phase=14, activity="Headway & tailgating analysis (preliminary)",
                     inputs=list(cfg["inputs"].values()), outputs=outs + [f"{VIS}/14_*.png",
                                                                           "outputs/reports/14_tailgating_report.md"]) as t:
        states, summary, road_raw, tdir, vcls, xev, det, meta = load_inputs(cfg, log)
        road = tg.RoadModel.from_dict(road_raw)
        wall = tg.make_wall_clock(meta)
        gate_zone, gate_src = resolve_gate(road_raw, site)
        M["_line_in_gate_zone"] = bool(gate_zone is not None and float(gate_zone["s_min"]) <= road.counting_line_s
                                       <= float(gate_zone["s_max"]))
        queued = load_queue_intervals(cfg, log)
        ee, ee_meta = entry_exit_labels(road_raw, site)
        dlabel = {d: ee[d]["label"] for d in ee}
        road_desc = dict(road.labels)
        road.labels = dict(dlabel)   # all outputs use the entry/exit-aware label
        t.event(f"Scope: {scope['road_user_group']} only; gate zone: {gate_src}; queue intervals for {len(queued)} "
                f"tracks; slow < {M['slow_speed_mps']} m/s = queued; {dlabel}")
        t.event(f"Loaded {len(states)} track states, {len(summary)} tracks; road axis {road.axis.round(3).tolist()}, "
                f"{len(road.lanes)} lanes")
        t.check("road model axis/lateral orthonormal",
                abs(np.linalg.norm(road.axis) - 1) < 1e-6 and abs(float(road.axis @ road.lateral)) < 1e-3,
                f"axis={road.axis.tolist()} lateral={road.lateral.tolist()}")

        # ---------------- per-object timing sanity (frame readout = 95.7 ms)
        if meta is not None and "frame" in states:
            fts = states["frame"].map(meta.set_index("frame")["sensor_ts"])
            dtt = (states["t"] - fts).to_numpy(float)
            frac_in = float(np.mean((dtt > -0.02) & (dtt < 0.2)))
            t.check("track state times lie within their frame's readout window", frac_in >= 0.99,
                    f"{100 * frac_in:.2f}% of states with 0 <= t - frame_ts < 0.2 s; median offset "
                    f"{np.nanmedian(dtt) * 1000:.1f} ms")
        if det is not None and "det_id" in states:
            trmap = det.drop_duplicates("det_id").set_index("det_id")["truncated"]
            states["truncated"] = _truthy(states["det_id"].map(trmap).astype(object).where(lambda x: x.notna(), False))
        else:
            states["truncated"] = False

        direction = dict(zip(tdir["track_id"], tdir["direction"].astype(str)))
        categories = dict(zip(vcls["track_id"], _col(vcls, ["category", "class", "cls"], "").astype(str)))
        conf_col = _col(summary, ["confirmed"], True)
        confirmed = set(summary.loc[_truthy(conf_col), "track_id"])
        if M.get("require_confirmed", True):
            direction = {k: v for k, v in direction.items() if k in confirmed}
        grp = _col(vcls, ["group", "road_user_group"], "unknown").astype(str)
        group = dict(zip(vcls["track_id"], grp))
        motor = {k for k, v in group.items() if v == scope["road_user_group"]}
        ctx_ids = {k for k, c in categories.items() if c in set(cfg["scope"]["context_leader_categories"])}
        dir_all = direction
        direction = {k: v for k, v in dir_all.items() if k in motor}
        n_dir_tracks = sum(v in M["directions"] for v in direction.values())
        n_by_group = pd.Series([group.get(k, "unknown") for k, v in dir_all.items() if v in M["directions"]]).value_counts().to_dict()
        t.event(f"Directional confirmed tracks by group: {n_by_group}; {n_dir_tracks} motor vehicles analysed for headway")

        st, lens, changes, grid, ts, ev, src = run_pipeline(states, road, direction, categories, confirmed, M, EV,
                                                            gate_zone, queued)
        # context only: motor vehicle close behind a bicycle (never in headway/tailgating statistics)
        dctx = {k: v for k, v in dir_all.items() if k in motor or k in ctx_ids}
        _, _, _, _, tsx, _, _ = run_pipeline(states, road, dctx, categories, confirmed, M, EV, gate_zone, queued)
        ctx = context_pairs(tsx, ctx_ids, motor, E, dt)
        nveh = st["track_id"].nunique()
        t.event(f"{nveh} vehicles in road coordinates, {len(grid)} grid states, {len(ts)} pair samples, "
                f"{len(changes)} lane changes")
        t.check("directional confirmed tracks usable for gap analysis", n_dir_tracks > 0 and nveh >= 0.8 * n_dir_tracks,
                f"{nveh}/{n_dir_tracks} tracks with >= {M['min_track_observations']} detections")

        # ---------------- crossings of the counting line (front reference) -> time headway
        cross = tg.front_crossings(st, road.counting_line_s, float(M["max_interp_gap_s"]))
        seq_all = tg.sequential_pairs(cross, M)
        seq_lat = seq_all.attrs.get("lateral_skipped", pd.DataFrame())
        # FOLLOWING = leader ahead (by construction), lateral offset <= tolerance AND positive bumper gap
        seq = seq_all[seq_all["following"].astype(bool)].reset_index(drop=True)
        ts_f = ts[ts["configuration"].isin(["in_line", "staggered"])] if len(ts) else ts
        excluded = excluded_pairs(tg.lateral_skips(grid, M), ts, seq_lat, seq_all, dt)
        t.check("pairs contain motor vehicles only", bool(ts.empty or (ts["lead_id"].isin(motor).all()
                                                                       and ts["follow_id"].isin(motor).all())),
                "leader/follower ids checked against vehicle_classes group")
        pairs = tg.summarise_pairs(ts_f, seq, dt)
        if len(cross) and len(xev):
            frac = float(cross["track_id"].isin(set(xev["track_id"])).mean())
            t.check("front-point crossings agree with A5 crossing_events (same tracks)", frac >= 0.8,
                    f"{100 * frac:.0f}% of {len(cross)} front crossings are in crossing_events ({len(xev)} rows)")
        long_sim = set()
        if len(pairs):
            long_sim = {(int(r.lead_id), int(r.follow_id)) for r in pairs.itertuples()
                        if r.simultaneous and r.sim_duration_s >= float(E["min_duration_s"])}
        cand = tg.crossing_candidates(seq, E, src, long_sim)

        # ---------------- validation of measurements
        if len(ts):
            # in-line (laterally overlapping footprints) vehicles cannot overlap longitudinally; side-by-side
            # riders (lateral offset > stagger_lateral_min_m) legitimately have negative bumper gaps.
            inl = ts["lateral_offset_m"] <= float(M["stagger_lateral_min_m"])
            bad = float(((ts["gap_m"] < -1.0) & inl).mean())
            sbs = float(((ts["gap_m"] < 0) & ~inl).mean())
            t.check("physically plausible gaps (<5% of samples are in-line overlaps with bumper gap < -1 m)", bad < 0.05,
                    f"{100 * bad:.1f}% of {len(ts)} samples are in-line overlaps > 1 m (tracking/occlusion artefacts, "
                    f"never flagged); {100 * sbs:.1f}% side-by-side (offset riders)")
        if len(ev):
            ok = bool((ev["duration_s"] >= float(E["min_duration_s"]) - 1e-9).all()
                      and (ev["n_samples"] >= int(E["min_samples"])).all())
            t.check("every flagged event is sustained (duration and sample count rules)", ok,
                    f"min duration {ev['duration_s'].min():.2f} s, min samples {ev['n_samples'].min()}")
        both = pairs[pairs.get("simultaneous", False).astype(bool) & pairs.get("sequential", False).astype(bool)] if len(pairs) else pairs
        if len(both) >= 3:
            dif = (both["headway_s"] - both["median_inst_headway_s"]).abs()
            t.check("crossing headway consistent with simultaneous f2f/v headway (median |diff| < 0.5 s)",
                    float(dif.median()) < 0.5, f"median |diff| {dif.median():.2f} s over {len(both)} pairs")

        # ---------------- sensitivity
        sens = sensitivity(states, road, direction, categories, confirmed, M, EV, ts, seq, src, meta, S, dt,
                           gate_zone, queued)

        # ---------------- observation-zone limitation
        zone = observation_limits(st, ts, pairs, road, E, M)
        verified = len(ev)
        preliminary = True
        note = (f"PRELIMINARY, motor vehicles only (pedestrians/bicycles excluded; queued and gate-zone pairs measured "
                f"but never flagged; entry/exit {'/'.join(ee[d]['status'] for d in ('A', 'B'))}): no ground truth; ground visible only to ~10-15 m, observation zone ~{zone['zone_length_m']:.0f} m "
                f"along the road -> vehicles are visible ~{zone['median_visible_s']:.1f} s and pairs are rarely seen "
                f"together ({zone['n_pairs_sim_ge_min']} pairs simultaneously tracked >= {E['min_duration_s']} s). "
                f"Lengths are LiDAR lower bounds (gaps = upper bounds). Crossing-only low time gaps are candidates, "
                f"not verified events.")
        if zone["too_short"]:
            t.event("Observation zone too short to establish sustained tailgating reliably: " + zone["reason"], "warning")

        # ---------------- outputs
        add_wall = lambda df, c, n: df.assign(**{n: [tg.ist_str(w) for w in wall(df[c])]}) if len(df) else df.assign(**{n: []})  # noqa: E731
        ts_out = add_wall(ts, "t", "wall_time_ist")
        ts_out.to_csv(paths.out_path(f"{OUT}/gap_timeseries.csv"), index=False, float_format="%.4f")
        if len(pairs):
            for c in ("t_first", "t_cross_lead"):
                if c in pairs:
                    pairs[c.replace("t_", "wall_") + "_ist"] = [tg.ist_str(w) for w in wall(pairs[c].astype(float))]
        pairs.to_csv(paths.out_path(f"{OUT}/pairs.csv"), index=False, float_format="%.4f")
        cross.to_csv(paths.out_path(f"{OUT}/crossings.csv"), index=False, float_format="%.4f")
        seq_all.to_csv(paths.out_path(f"{OUT}/sequential_pairs.csv"), index=False, float_format="%.4f")
        excluded.to_csv(paths.out_path(f"{OUT}/excluded_side_by_side.csv"), index=False, float_format="%.4f")
        changes.to_csv(paths.out_path(f"{OUT}/lane_changes.csv"), index=False, float_format="%.4f")
        veh = vehicle_table(st, lens, changes, cross, road)
        veh.to_csv(paths.out_path(f"{OUT}/vehicles.csv"), index=False, float_format="%.4f")

        hw_seq = {(int(r.lead_id), int(r.follow_id)): r.headway_s for r in seq.itertuples()}
        evs = ev.copy()
        evs["headway_s"] = [hw_seq.get((int(a), int(b)), np.nan) for a, b in zip(evs["lead_id"], evs["follow_id"])]
        evs["headway_source"] = np.where(np.isfinite(evs["headway_s"].astype(float)), "counting_line_crossings",
                                         "mean_f2f_over_follower_speed")
        evs["headway_s"] = evs["headway_s"].astype(float).fillna(evs["mean_inst_headway_s"])
        evs["start_time_ist"] = [tg.ist_str(w) for w in wall(evs["t_start"])] if len(evs) else []
        cnd = cand.copy()
        cnd["start_time_ist"] = [tg.ist_str(w) for w in wall(cnd["t_start"])] if len(cnd) else []
        lbl = road.labels
        parts = [x.assign(direction_label=x["direction"].map(lbl)) for x in (evs, cnd) if len(x)]
        all_ev = pd.concat(parts, ignore_index=True) if parts else evs.assign(direction_label=[])
        all_ev.to_csv(paths.out_path(f"{OUT}/events.csv"), index=False, float_format="%.4f")
        thresholds = {k: E[k] for k in ("time_gap_threshold_s", "min_duration_s", "min_samples", "min_observed_frac",
                                        "min_follower_speed_mps", "require_both_confirmed", "severity")}
        save_json({"preliminary": preliminary, "note": note, "thresholds": thresholds,
                   "n_verified_events": verified, "n_candidates": len(cnd),
                   "events": json.loads(evs.to_json(orient="records")),
                   "candidates": json.loads(cnd.to_json(orient="records"))}, f"{OUT}/events.json")

        stats = spacing_stats(ts, seq, E, M)
        perdir = per_direction(ts_f, seq, evs, cnd, st, E, M, dlabel)
        excl_summary = (excluded.groupby(["source", "direction"]).size().unstack(fill_value=0).to_dict()
                        if len(excluded) else {})
        ctx.to_csv(paths.out_path(f"{OUT}/context_motor_behind_bicycle.csv"), index=False, float_format="%.4f")
        edges = list(map(float, M["headway_hist_edges"]))
        hw = seq["headway_s"].to_numpy(float) if len(seq) else np.array([])
        counts = np.histogram(hw[np.isfinite(hw)], bins=edges)[0].tolist() if len(hw) else [0] * (len(edges) - 1)
        vpd = {lbl.get(k, k): int(v) for k, v in st.drop_duplicates("track_id")["direction"].value_counts().items()}
        summary_out = {
            "preliminary": preliminary, "note": note, "thresholds": thresholds,
            "method": {"coordinates": "road (s,d); direction-signed progress p = sigma*s",
                       "front_reference": M["front_reference"], "gap": "front-to-front - leader robust length",
                       "time_headway": "difference of FRONT-point crossing times of the counting line s0",
                       "timing": f"per-object timestamps interpolated to a common {dt} s grid",
                       "length": f"p{M['length_percentile']} of along-road box extent (non-truncated, detected), "
                                 "clamped to classification-aware bounds (lower-bound bias)"},
            "scope": {"road_user_group": scope["road_user_group"], "tracks_by_group_directional": n_by_group,
                      "excluded_from_flags": E["exclude_traffic_states"], "slow_speed_mps": M["slow_speed_mps"],
                      "min_follower_speed_mps": E["min_follower_speed_mps"], "gate_zone": gate_zone,
                      "gate_zone_source": gate_src, "queue_intervals_tracks": len(queued),
                      "same_lane_lateral_tol_m": M["same_lane_lateral_tol_m"],
                      "stagger_lateral_min_m": M["stagger_lateral_min_m"], "staggered_policy": E["staggered_policy"]},
            "entry_exit": {"labels": ee, **ee_meta}, "direction_descriptions": road_desc,
            "per_direction": perdir,
            "context_motor_behind_bicycle": {"n_pairs": int(len(ctx)), "note": "context only, not in statistics"},
            "tracked_vehicles": int(nveh), "vehicles_per_direction": vpd, "direction_labels": lbl,
            "n_pairs": int(len(pairs)),
            "n_pairs_simultaneous": int(pairs["simultaneous"].sum()) if len(pairs) else 0,
            "n_pairs_sequential": int(len(seq)), "n_crossings": int(len(cross)),
            "excluded_not_following": {"n_pairs": int(len(excluded)), "by_direction_and_source": excl_summary,
                                       "rule": f"following only if leader ahead, bumper gap > 0 and lateral offset <= "
                                               f"{M['same_lane_lateral_tol_m']} m; others listed in excluded_side_by_side.csv"},
            "n_events": int(verified), "n_candidates": int(len(cnd)), "n_lane_changes": int(len(changes)),
            "length_sources": lens["length_source"].value_counts().to_dict(),
            "headway_hist": {"edges": edges, "counts": counts},
            "spacing_stats": stats, "observation_zone": zone, "sensitivity": sens,
        }
        save_json(summary_out, f"{OUT}/summary.json")
        save_json(sens, f"{OUT}/sensitivity.json")

        dash_events = [{"time": r["start_time_ist"], "lead": int(r["lead_id"]), "follow": int(r["follow_id"]),
                        "direction": lbl.get(r["direction"], r["direction"]), "gap_m": round(float(r["mean_gap_m"]), 2),
                        "headway_s": round(float(r["headway_s"]), 2), "duration_s": round(float(r["duration_s"]), 1),
                        "confidence": float(r["confidence"]), "reason": r["reason"]}
                       for _, r in evs.sort_values("median_time_gap_s").head(25).iterrows()]
        t.stat("tailgating", {
            "tracked_vehicles": int(nveh), "n_pairs": int(len(pairs)), "n_events": int(verified),
            "n_candidates": int(len(cnd)), "vehicles_per_direction": vpd, "preliminary": preliminary, "note": note,
            "thresholds": thresholds, "headway_hist": {"edges": edges, "counts": counts},
            "spacing_stats": stats, "events": dash_events})

        plots(ts, ev, seq, st, pairs, road, E, M, sens, cfg["plots"]["top_pairs"])
        report(summary_out, pairs, evs, cnd, lens, changes, zone, sens, stats, M, E, road)
        for n in ("excluded_side_by_side.csv", "context_motor_behind_bicycle.csv", "crossings.csv", "sequential_pairs.csv", "vehicles.csv", "lane_changes.csv", "sensitivity.json"):
            t.output(f"{OUT}/{n}")
        t.event(f"Tailgating (preliminary): {len(pairs)} pairs ({summary_out['n_pairs_simultaneous']} simultaneous, "
                f"{len(seq)} sequential), {verified} sustained events, {len(cnd)} crossing-only candidates")
        log.info("summary: %s", json.dumps({k: summary_out[k] for k in ("tracked_vehicles", "n_pairs", "n_events",
                                                                       "n_candidates")}))


# ------------------------------------------------------------------ helpers
def context_pairs(tsx, ctx_ids, motor, E, dt):
    """Motor vehicle following a bicycle (CONTEXT ONLY; excluded from headway/tailgating statistics)."""
    cols = ["lead_id", "follow_id", "direction", "lane", "t_first", "duration_s", "min_gap_m", "median_gap_m",
            "median_time_gap_s", "median_follow_speed_mps", "traffic_state", "configuration"]
    if tsx is None or tsx.empty:
        return pd.DataFrame(columns=cols)
    x = tsx[tsx["lead_id"].isin(ctx_ids) & tsx["follow_id"].isin(motor)]
    rows = []
    for (a, b), g in x.groupby(["lead_id", "follow_id"]):
        rows.append({"lead_id": a, "follow_id": b, "direction": g["direction"].iloc[0], "lane": g["lane"].iloc[0],
                     "t_first": g["t"].min(), "duration_s": len(g) * dt, "min_gap_m": g["gap_m"].min(),
                     "median_gap_m": g["gap_m"].median(), "median_time_gap_s": g["time_gap_s"].median(),
                     "median_follow_speed_mps": g["follow_v"].median(),
                     "traffic_state": g["traffic_state"].mode().iloc[0], "configuration": g["configuration"].mode().iloc[0]})
    return pd.DataFrame(rows, columns=cols)


def excluded_pairs(lat_sim, ts, lat_seq, seq_all, dt):
    """All leader/follower candidates NOT counted as following, one row per (ahead, behind, source)."""
    rows = []
    if lat_sim is not None and len(lat_sim):
        for (a, b), g in lat_sim.groupby(["ahead_id", "behind_id"]):
            rows.append({"source": "simultaneous_lateral_offset", "direction": g["direction"].iloc[0], "ahead_id": a,
                         "behind_id": b, "t_first": g["t"].min(), "n_samples": len(g), "duration_s": len(g) * dt,
                         "median_lateral_offset_m": g["lateral_offset_m"].median(),
                         "median_ds_centre_m": g["ds_centre_m"].median(), "median_gap_m": np.nan, "headway_s": np.nan})
    if ts is not None and len(ts):
        x = ts[~ts["configuration"].isin(["in_line", "staggered"])]
        for (a, b), g in x.groupby(["lead_id", "follow_id"]):
            rows.append({"source": "simultaneous_negative_gap_" + g["configuration"].mode().iloc[0],
                         "direction": g["direction"].iloc[0], "ahead_id": a, "behind_id": b, "t_first": g["t"].min(),
                         "n_samples": len(g), "duration_s": len(g) * dt,
                         "median_lateral_offset_m": g["lateral_offset_m"].median(),
                         "median_ds_centre_m": (g["lead_p"] - g["follow_p"]).median(),
                         "median_gap_m": g["gap_m"].median(), "headway_s": np.nan})
    if lat_seq is not None and len(lat_seq):
        for _, r in lat_seq.iterrows():
            rows.append({"source": "crossing_lateral_offset", "direction": r["direction"], "ahead_id": r["ahead_id"],
                         "behind_id": r["behind_id"], "t_first": r["t_cross_ahead"], "n_samples": 1, "duration_s": np.nan,
                         "median_lateral_offset_m": r["lateral_offset_m"], "median_ds_centre_m": np.nan,
                         "median_gap_m": np.nan, "headway_s": r["headway_s"]})
    if seq_all is not None and len(seq_all):
        for _, r in seq_all[~seq_all["following"].astype(bool)].iterrows():
            rows.append({"source": "crossing_negative_gap", "direction": r["direction"], "ahead_id": r["lead_id"],
                         "behind_id": r["follow_id"], "t_first": r["t_cross_lead"], "n_samples": 1, "duration_s": np.nan,
                         "median_lateral_offset_m": r["lateral_offset_m"], "median_ds_centre_m": np.nan,
                         "median_gap_m": r["gap_inferred_m"], "headway_s": r["headway_s"]})
    return pd.DataFrame(rows, columns=["source", "direction", "ahead_id", "behind_id", "t_first", "n_samples", "duration_s",
                                       "median_lateral_offset_m", "median_ds_centre_m", "median_gap_m", "headway_s"])


def per_direction(ts, seq, ev, cnd, st, E, M, dlabel):
    out = {}
    for d in M["directions"]:
        f = lambda df: df[df["direction"] == d] if len(df) else df  # noqa: E731
        s_ = spacing_stats(f(ts), f(seq), E, M)
        tsd, seqd = f(ts), f(seq)
        out[d] = {"label": dlabel.get(d, d),
                  "vehicles": int(st.loc[st["direction"] == d, "track_id"].nunique()) if len(st) else 0,
                  "n_pairs_simultaneous": int(tsd["pair_id"].nunique()) if len(tsd) else 0,
                  "n_pairs_sequential": int(len(seqd)),
                  "n_sequential_moving": int((seqd["traffic_state"] == "moving").sum()) if len(seqd) else 0,
                  "n_sequential_queued_or_gate": int((seqd["traffic_state"] != "moving").sum()) if len(seqd) else 0,
                  "frac_samples_moving": float((tsd["traffic_state"] == "moving").mean()) if len(tsd) else None,
                  "n_events": int((ev["direction"] == d).sum()) if len(ev) else 0,
                  "n_candidates": int((cnd["direction"] == d).sum()) if len(cnd) else 0,
                  "spacing_stats": s_}
    return out


def vehicle_table(st, lens, changes, cross, road):
    g = st.groupby("track_id")
    v = pd.DataFrame({"direction": g["direction"].first(), "t_first": g["t"].min(), "t_last": g["t"].max(),
                      "s_first": g["s"].first(), "s_last": g["s"].last(), "d_median": g["d"].median(),
                      "median_speed_mps": g["v"].median(), "lane_main": g["lane"].agg(lambda x: x.mode().iloc[0]),
                      "n_states": g.size(), "observed_frac": g["observed"].mean(), "truncated_frac": g["truncated"].mean()})
    v["visible_s"] = v["t_last"] - v["t_first"]
    v["n_lane_changes"] = changes.groupby("track_id").size().reindex(v.index).fillna(0).astype(int) if len(changes) else 0
    v = v.join(lens.set_index("track_id"))
    if len(cross):
        v = v.join(cross.set_index("track_id")[["t_cross", "v_cross"]])
    return v.reset_index()


def spacing_stats(ts, seq, E, M):
    out = {}
    if len(ts):
        m = ts["follow_v"] >= float(E["min_follower_speed_mps"])
        if "configuration" in ts:
            m &= ts["configuration"].isin(["in_line", "staggered"]) & (ts["traffic_state"] == "moving")
        x = ts[m]
        for c in ("gap_m", "f2f_m", "time_gap_s", "rel_speed_mps"):
            v = x[c].dropna().to_numpy(float)
            if len(v):
                out[c] = {"n": int(len(v)), "p10": float(np.percentile(v, 10)), "median": float(np.median(v)),
                          "p90": float(np.percentile(v, 90)), "min": float(v.min())}
        out["samples_basis"] = ("simultaneous pair samples (0.1 s grid), moving, in_line or staggered (side-by-side/overlap "
                                "excluded), follower speed >= min_follower_speed")
    if len(seq):
        h = seq["headway_s"].to_numpy(float)
        out["time_headway_s"] = {"n": int(len(h)), "p10": float(np.percentile(h, 10)), "median": float(np.median(h)),
                                 "p90": float(np.percentile(h, 90)), "min": float(h.min()),
                                 "frac_below_1s": float(np.mean(h < 1.0)), "frac_below_2s": float(np.mean(h < 2.0))}
        tgi = seq["time_gap_inferred_s"].dropna().to_numpy(float)
        if len(tgi):
            out["time_gap_inferred_s"] = {"n": int(len(tgi)), "median": float(np.median(tgi)), "min": float(tgi.min()),
                                          "frac_below_threshold": float(np.mean(tgi < float(E["time_gap_threshold_s"])))}
    return out


def observation_limits(st, ts, pairs, road, E, M):
    z = road.zone or {}
    if "s_min" in z and "s_max" in z:
        zl, basis = float(z["s_max"]) - float(z["s_min"]), "road_model.observation_zone"
    else:
        zl, basis = float(np.percentile(st["s"], 95) - np.percentile(st["s"], 5)), "p5-p95 of track s"
    g = st.groupby("track_id")
    vis = (g["t"].max() - g["t"].min())
    span = (g["s"].max() - g["s"].min())
    v_med = float(st.loc[st["v"] > 1, "v"].median()) if (st["v"] > 1).any() else float("nan")
    thr, dmin = float(E["time_gap_threshold_s"]), float(E["min_duration_s"])
    L = 4.5
    need = v_med * thr + L + v_med * dmin + L  # f2f at threshold + distance travelled during min duration + own length
    sim = pairs[pairs["simultaneous"]] if len(pairs) and "simultaneous" in pairs else pd.DataFrame()
    n_ge = int((sim["sim_duration_s"] >= dmin).sum()) if len(sim) else 0
    too_short = bool(np.isfinite(need) and (span.median() < need or n_ge < 3))
    return {"zone_length_m": zl, "zone_basis": basis, "median_track_span_m": float(span.median()),
            "median_visible_s": float(vis.median()), "median_speed_mps": v_med,
            "zone_needed_for_one_event_m": float(need),
            "n_pairs_simultaneous": int(len(sim)), "n_pairs_sim_ge_min": n_ge,
            "max_sim_duration_s": float(sim["sim_duration_s"].max()) if len(sim) else 0.0,
            "too_short": too_short,
            "reason": (f"median track span {span.median():.1f} m vs ~{need:.0f} m needed to see a follower at a "
                       f"{thr:.1f} s time gap for {dmin:.1f} s at the median speed {v_med:.1f} m/s; "
                       f"{n_ge} pairs simultaneously tracked >= {dmin:.1f} s")}


def sensitivity(states, road, direction, categories, confirmed, M, EV, ts, seq, src, meta, S, dt,
                gate_zone=None, queued=None):
    out = {}
    if ts is None or ts.empty:
        return {"note": "no simultaneous pair samples"}
    v = ts["follow_v"].clip(lower=1.0)
    # 1) leader-length uncertainty: gap shifts 1:1, time gap by dL/v
    rows = []
    for dl in [0.0] + list(S["length_deltas_m"]):
        e = tg.flag_events(ts, EV, dt, src, length_delta=dl)
        rows.append({"length_delta_m": dl, "n_events": int(len(e)),
                     "median_time_gap_shift_s": float(np.median(-dl / v))})
    out["leader_length"] = rows
    lens_unc = ts["lead_len"].notna()
    out["leader_length_note"] = ("LiDAR lengths are lower bounds: true gap <= reported gap; +1 m of leader length "
                                 f"reduces the time gap by ~{np.median(1.0 / v):.2f} s at the median follower speed")
    # 2) gap definition / reference point (occlusion, visible-side bias)
    occ = np.maximum(ts["occ_follow_frac"], ts["occ_lead_frac"]) > float(M["occlusion_overlap_frac"])
    dd = (ts["gap_m"] - ts["gap_direct_m"]).abs()
    dc = (ts["gap_m"] - ts["gap_centre_m"]).abs()
    out["reference_point"] = {
        "median_abs_gap_vs_observed_rear_edge_m": float(dd.median()),
        "median_abs_gap_vs_centre_based_m": float(dc.median()),
        "n_events_observed_rear_edge": int(len(tg.flag_events(ts, EV, dt, src, gap_col="gap_direct_m"))),
        "n_events_centre_based": int(len(tg.flag_events(ts, EV, dt, src, gap_col="gap_centre_m")))}
    out["occlusion"] = {
        "frac_samples_occluded": float(occ.mean()),
        "median_abs_gap_diff_occluded_m": float(dd[occ].median()) if occ.any() else None,
        "median_abs_gap_diff_clear_m": float(dd[~occ].median()) if (~occ).any() else None,
        "median_follower_ext_occluded_m": None}
    # 3) tracking noise / coasting
    out["tracking"] = {"gap_jitter_std_m": tg.gap_jitter(ts),
                       "frac_samples_with_coasting": float((~(ts["lead_observed"] & ts["follow_observed"])).mean())}
    # 4) timestamps: frame-level times instead of per-object times
    if meta is not None and "frame" in states:
        alt = states.copy()
        alt["t"] = alt["frame"].map(meta.set_index("frame")["sensor_ts"]) + 0.0479
        try:
            _, _, _, _, ts2, ev2, _ = run_pipeline(alt, road, direction, categories, confirmed, M, EV,
                                                     gate_zone, queued)
            j = ts.merge(ts2, on=["lead_id", "follow_id", "k"], suffixes=("", "_alt"))
            dg = (j["gap_m"] - j["gap_m_alt"]).abs()
            out["timestamps"] = {"basis": "per-object t vs frame mid-readout time", "n_matched": int(len(j)),
                                 "median_abs_gap_diff_m": float(dg.median()) if len(j) else None,
                                 "p95_abs_gap_diff_m": float(dg.quantile(0.95)) if len(j) else None,
                                 "n_events_frame_time": int(len(ev2))}
        except Exception as e:  # sensitivity must never hide the main result
            out["timestamps"] = {"error": str(e)}
    # 5) variable speed: crossing-inferred (constant speed) vs directly measured gap at follower crossing
    if seq is not None and len(seq):
        rows = []
        for r in seq.itertuples():
            g = ts[(ts["lead_id"] == r.lead_id) & (ts["follow_id"] == r.follow_id)]
            if g.empty:
                continue
            i = (g["t"] - r.t_cross_follow).abs().idxmin()
            if abs(g.loc[i, "t"] - r.t_cross_follow) <= 0.15:
                rows.append(abs(g.loc[i, "gap_m"] - r.gap_inferred_m))
        out["variable_speed"] = {"n_pairs_compared": len(rows),
                                 "median_abs_inferred_vs_direct_gap_m": float(np.median(rows)) if rows else None,
                                 "follower_speed_cv_median": float(ts.groupby("pair_id")["follow_v"].agg(
                                     lambda x: x.std() / max(x.mean(), 1e-6)).median())}
    # 6) thresholds x min durations
    grid_rows = []
    for th in S["thresholds_s"]:
        for md in S["min_durations_s"]:
            e = tg.flag_events(ts, {**EV, "time_gap_threshold_s": th, "min_duration_s": md,
                                    "min_samples": max(2, int(round(md / dt)) - 2)}, dt, src)
            grid_rows.append({"threshold_s": th, "min_duration_s": md, "n_events": int(len(e))})
    out["thresholds"] = grid_rows
    return out


def plots(ts, ev, seq, st, pairs, road, E, M, sens, top_n):
    thr = float(E["time_gap_threshold_s"])
    lbl = road.labels
    # 1) gap vs time, top pairs (by lowest median time gap with >= 1 s of data)
    fig, axes = plt.subplots(2, 1, figsize=(12, 8), sharex=False)
    if len(ts):
        ok = ts[ts["configuration"].isin(["in_line", "staggered"])] if "configuration" in ts else ts
        cand = ok.groupby("pair_id").agg(n=("k", "size"), tg=("time_gap_s", "median")).query("n >= 10 and tg > 0")
        flagged = [p for p in ev.sort_values("median_time_gap_s")["pair_id"].unique() if p in cand.index] if len(ev) else []
        top = (flagged + [p for p in cand.sort_values("tg").index if p not in flagged])[:top_n]
        for ip, pid in enumerate(top):
            g = ts[ts["pair_id"] == pid].sort_values("k")
            t0 = g["t"].min()
            l0, = axes[0].plot(g["t"] - t0, g["gap_m"], ".-", ms=3,
                               label=f"{pid} dir {g['direction'].iloc[0]} @ {t0 - ts['t'].min():.0f} s, {g['configuration'].mode().iloc[0]}")
            axes[1].plot(g["t"] - t0, g["time_gap_s"], ".-", ms=3, color=l0.get_color())
            for _, e in ev[ev["pair_id"] == pid].iterrows():
                for a in axes:
                    a.axvspan(e["t_start"] - t0, e["t_end"] - t0, ymin=0.005 + 0.03 * ip, ymax=0.03 + 0.03 * ip,
                              color=l0.get_color(), alpha=0.9)
        axes[1].axhline(thr, color="r", ls="--", label=f"threshold {thr} s")
        axes[0].legend(fontsize=7, ncol=2)
        axes[1].legend(fontsize=8)
        axes[1].set_xlabel("time since the pair was first seen together (s); legend: pair id, direction, start (s from first pair)")
    else:
        axes[0].text(0.5, 0.5, "no simultaneous pairs", ha="center", transform=axes[0].transAxes)
    axes[0].set_ylabel("bumper gap (m)  [upper bound]")
    axes[1].set_ylabel("time gap (s)")
    axes[0].set_title("Motor-vehicle leader-follower gap vs time, lowest-time-gap pairs (PRELIMINARY; coloured bars at bottom = flagged event spans)")
    fig.tight_layout()
    fig.savefig(paths.out_path(f"{VIS}/14_gap_timeseries_top_pairs.png"), dpi=110)
    plt.close(fig)

    # 2) headway distribution
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.5))
    edges = list(map(float, M["headway_hist_edges"]))
    if len(seq):
        for dr, g in seq.groupby("direction"):
            axes[0].hist(g["headway_s"].clip(upper=29.9), bins=np.arange(0, 30.5, 0.5), alpha=0.6, label=f"{dr}: {lbl.get(dr, '')} (n={len(g)})")
        axes[0].axvline(thr, color="r", ls="--")
        axes[0].legend(fontsize=8)
    axes[0].set_xlim(0, 30)
    axes[0].set_xlabel("time headway at counting line (s), front-to-front crossing (>30 s in last bin)")
    axes[0].set_ylabel("pairs")
    axes[0].set_title("Consecutive-vehicle time headway (same direction & lane)")
    if len(ts):
        mm = (ts["follow_v"] >= float(E["min_follower_speed_mps"])) & ts["configuration"].isin(["in_line", "staggered"]) \
            & (ts["traffic_state"] == "moving")
        x = ts.loc[mm, "time_gap_s"].dropna()
        axes[1].hist(x.clip(-1, 6), bins=np.arange(-1, 6.25, 0.25), color="tab:purple")
        axes[1].axvline(thr, color="r", ls="--", label=f"threshold {thr} s")
        axes[1].legend()
    axes[1].set_xlabel("bumper time gap (s), simultaneous moving in-line/staggered samples (0.1 s grid)")
    axes[1].set_ylabel("samples")
    axes[1].set_title("Time gap of simultaneously tracked pairs")
    fig.suptitle("Headway distributions (PRELIMINARY)")
    fig.tight_layout()
    fig.savefig(paths.out_path(f"{VIS}/14_headway_distribution.png"), dpi=110)
    plt.close(fig)

    # 3) spatial: time-space diagram per direction + BEV of paired positions
    fig, axes = plt.subplots(1, 3, figsize=(17, 5.5))
    t0 = st["t"].min()
    for ax, dr in zip(axes[:2], ("A", "B")):
        g = st[st["direction"] == dr]
        for tid, h in g.groupby("track_id"):
            ax.plot(h["t"] - t0, h["s"], lw=0.8, color="0.6")
        pt = ts[ts["direction"] == dr] if len(ts) else ts
        if len(pt):
            sc = ax.scatter(pt["t"] - t0, road_s(pt, dr), c=pt["time_gap_s"].clip(0, 4), cmap="RdYlGn", s=4, vmin=0, vmax=4)
            plt.colorbar(sc, ax=ax, label="time gap (s)")
        ax.axhline(road.counting_line_s, color="k", ls=":", lw=0.8)
        ax.set_title(f"{lbl.get(dr, dr)}\ns-t trajectories (grey), followers coloured by time gap", fontsize=9)
        ax.set_xlabel("t (s)")
        ax.set_ylabel("s along road axis (m)")
    ax = axes[2]
    ax.scatter(st["x"], st["y"], s=1, c="0.8")
    if len(ts):
        sub = ts.groupby("pair_id").head(1)
        for _, r in sub.iterrows():
            xl, yl = road.to_xy(r["lead_p"] * tg.sigma_of(r["direction"]), r["lead_d"])
            xf, yf = road.to_xy(r["follow_p"] * tg.sigma_of(r["direction"]), r["follow_d"])
            ax.plot([xf, xl], [yf, yl], "-", color="tab:red" if r["direction"] == "A" else "tab:blue", lw=0.8)
    s_ = np.array([st["s"].min(), st["s"].max()])
    for ln in road.lanes:
        for dv in (ln["d_min"], ln["d_max"]):
            x, y = road.to_xy(s_, np.array([dv, dv]))
            ax.plot(x, y, "k--", lw=0.6)
    xc, yc = road.to_xy(np.array([road.counting_line_s] * 2), np.array([st["d"].min(), st["d"].max()]))
    ax.plot(xc, yc, "m-", lw=1.5, label="counting line")
    ax.plot(0, 0, "k^", ms=8, label="sensor")
    ax.set_aspect("equal")
    ax.legend(fontsize=8)
    ax.set_title("BEV (level frame): motor-vehicle track points, lanes,\nfirst sample of each pair (follower->leader; red A, blue B)", fontsize=9)
    ax.set_xlabel("x (m)")
    ax.set_ylabel("y (m)")
    fig.tight_layout()
    fig.savefig(paths.out_path(f"{VIS}/14_pairs_spatial.png"), dpi=110)
    plt.close(fig)

    # 4) sensitivity
    if isinstance(sens.get("thresholds"), list):
        fig, axes = plt.subplots(1, 2, figsize=(12, 4))
        d = pd.DataFrame(sens["thresholds"])
        for md, g in d.groupby("min_duration_s"):
            axes[0].plot(g["threshold_s"], g["n_events"], "o-", label=f"min duration {md} s")
        axes[0].set_xlabel("time-gap threshold (s)")
        axes[0].set_ylabel("sustained events")
        axes[0].legend(fontsize=8)
        axes[0].set_title("Event count vs thresholds")
        L = pd.DataFrame(sens["leader_length"]).sort_values("length_delta_m")
        axes[1].plot(L["length_delta_m"], L["n_events"], "o-")
        axes[1].set_xlabel("added leader length (m)  (LiDAR lengths are lower bounds)")
        axes[1].set_ylabel("sustained events")
        axes[1].set_title("Event count vs leader-length correction")
        fig.tight_layout()
        fig.savefig(paths.out_path(f"{VIS}/14_sensitivity.png"), dpi=110)
        plt.close(fig)


def road_s(pt, dr):
    return pt["follow_p"] * tg.sigma_of(dr)


def fmt(x, n=2):
    try:
        return "n/a" if x is None or not np.isfinite(float(x)) else f"{float(x):.{n}f}"
    except (TypeError, ValueError):
        return str(x)


def report(S_, pairs, evs, cnd, lens, changes, zone, sens, stats, M, E, road):
    lbl = road.labels
    L = []
    L.append("# Phase 14 — Headway & tailgating analysis (PRELIMINARY)\n")
    L.append(f"> {S_['note']}\n")
    L.append("## Method\n")
    L.append("* **Road coordinates**: `s = (p - origin)·axis`, `d = (p - origin)·lateral` from `road_model.json`; "
             "direction-signed progress `p = σ s`, `v = σ v_s` (σ = +1 for A, −1 for B) so that *ahead* = larger `p`.")
    L.append("* **Vehicle length**: p{} of the along-road box extent `l|cosΔψ| + w|sinΔψ|` over detected, non-truncated "
             "states, then clamped to class bounds from `configs/tailgating.yaml` (heuristic classes from A5). The LiDAR "
             "only sees the sensor-facing sides, so measured lengths are **lower bounds**; raising a length to the class "
             "minimum is recorded as `raised_to_class_min`.".format(M["length_percentile"]))
    L.append(f"* **Front reference point**: `{M['front_reference']}` — box centre + half the observed along-road extent in "
             "the direction of travel. Front-to-front distance `f2f = front_lead − front_follow` (= space headway).")
    L.append("* **Bumper gap** = `f2f − L_lead` (orientation correction: extent projected on the road axis; the leader's "
             "rear bumper lies `L_lead` behind its front). Because `L_lead` is a lower bound, the gap is an **upper bound** "
             "(errors make following look safer, not worse). Alternatives (observed rear edge, centre-based) are in the "
             "sensitivity section.")
    L.append(f"* **Timing**: each track state carries its own acquisition time (frame readout 95.7 ms). All tracks are "
             f"interpolated (no extrapolation, gaps ≤ {M['max_interp_gap_s']} s) onto a common {M['grid_dt_s']} s grid before "
             "pairing.")
    L.append("* **Pairing**: at every grid time, the nearest vehicle ahead in the same direction and lane (lanes from lateral "
             f"offset, flickers < {M['lane_change_min_s']} s suppressed, lane changes reported).")
    L.append("* **Time headway**: difference of the crossing times of the counting line `s0` by the FRONT point of both "
             "vehicles (consecutive crossings in the same direction & lane). This does not require the vehicles to be "
             "visible simultaneously. Inferred gap / time gap at the line assume constant speed.")
    L.append("* **Time gap** = bumper gap / follower speed; **TTC** = gap / closing speed only when closing speed > "
             f"{M['ttc_min_closing_mps']} m/s and both states detected & non-truncated.")
    L.append(f"* **Events** (thresholds separate from measurements): time gap < {E['time_gap_threshold_s']} s sustained "
             f"≥ {E['min_duration_s']} s (≥ {E['min_samples']} grid samples), follower ≥ {E['min_follower_speed_mps']} m/s, "
             f"both tracks confirmed, ≥ {E['min_observed_frac']:.0%} of samples with both vehicles detected. Severity by "
             f"median time gap: {E['severity']}. Confidence = observed fraction × (1−½·occluded fraction) × "
             "(1−½·truncated fraction) × continuity × length quality. Pairs never tracked together long enough but with a "
             "low crossing-inferred time gap are listed only as **candidates** (confidence capped at "
             f"{E['crossing_candidate_max_confidence']}).\n")
    sc = S_["scope"]
    L.append("## Site scope (Gate No. 5, IIT Roorkee)\n")
    L.append(f"* **Motor vehicles only** (`group == {sc['road_user_group']}` in A5's vehicle_classes.csv; heuristic classes). "
             f"Directional confirmed tracks by group: {sc['tracks_by_group_directional']}. Pedestrians, bicycles and "
             "Uncertain tracks are excluded from pairs, headway and tailgating statistics. A motor vehicle close behind a "
             f"bicycle is listed separately as context only ({S_['context_motor_behind_bicycle']['n_pairs']} pairs, "
             "`context_motor_behind_bicycle.csv`). Note: a bicycle/pedestrian between two motor vehicles is ignored when "
             "pairing, so the 'leader' is the nearest MOTOR vehicle ahead.")
    L.append(f"* **Traffic state per sample**: `gate_zone` if either vehicle is in the gate zone ({sc['gate_zone_source']}); "
             f"`queued` if either vehicle is slower than {sc['slow_speed_mps']} m/s (site `queue.slow_speed_mps`) or inside an "
             f"A5 queue interval ({sc['queue_intervals_tracks']} tracks); else `moving`. Headway and bumper distance are "
             f"reported for ALL motor-vehicle pairs with this tag; states {sc['excluded_from_flags']} are never flagged. "
             f"Follower must be ≥ {sc['min_follower_speed_mps']} m/s to be flagged.")
    L.append(f"* **Same lane / staggered two-wheelers**: A5 provides one wide lane per direction, so a vehicle ahead is "
             f"the leader only if it is in the same lane AND within ±{sc['same_lane_lateral_tol_m']} m laterally; vehicles "
             "further to the side are skipped (parallel riding) and the follower pairs with the nearest vehicle ahead "
             f"within tolerance. Pairs with lateral offset > {sc['stagger_lateral_min_m']} m are tagged `staggered`; "
             "longitudinally overlapping pairs (gap < 0) are `side_by_side` (offset) or `overlap` (in line, i.e. "
             f"measurement error) and are never flagged. Staggered policy: `{sc['staggered_policy']}` (flagged but tagged, "
             "confidence ×0.7). The same lateral rule is used for consecutive counting-line crossings.")
    L.append(f"* **Entry/exit**: user rule *toward gate = EXIT*; mapping from road_model.json `entry_exit`: "
             + "; ".join(f"{d}: {v['label']}" for d, v in S_["entry_exit"]["labels"].items())
             + ". Data-derived direction descriptions: " + "; ".join(f"{k}: {v}" for k, v in S_["direction_descriptions"].items()) + "\n")
    ex = S_["excluded_not_following"]
    L.append(f"* **Excluded (not following, reported separately)**: {ex['n_pairs']} ahead/behind combinations — "
             f"{ex['rule']}. Counts by source × direction: {ex['by_direction_and_source']}. A5's per-lane headways "
             "include such side-by-side pairs (min 0.07 s, negative gaps); the headways here do not.\n")
    L.append("### Per direction\n")
    L.append("| direction | vehicles | sim. pairs | seq. pairs (moving / queued+gate) | median headway s | median gap m | events | candidates |")
    L.append("|---|---|---|---|---|---|---|---|")
    for d, v in S_["per_direction"].items():
        h = v["spacing_stats"].get("time_headway_s", {}).get("median")
        g = v["spacing_stats"].get("gap_m", {}).get("median")
        L.append(f"| {v['label']} | {v['vehicles']} | {v['n_pairs_simultaneous']} | {v['n_pairs_sequential']} "
                 f"({v['n_sequential_moving']} / {v['n_sequential_queued_or_gate']}) | {fmt(h)} | {fmt(g)} | "
                 f"{v['n_events']} | {v['n_candidates']} |")
    L.append("")
    L.append("## Results\n")
    L.append(f"* Vehicles analysed: **{S_['tracked_vehicles']}** ({', '.join(f'{k}: {v}' for k, v in S_['vehicles_per_direction'].items())}); "
             f"lane changes detected: {S_['n_lane_changes']}; length sources: {S_['length_sources']}")
    L.append(f"* Pairs: **{S_['n_pairs']}** ({S_['n_pairs_simultaneous']} simultaneously tracked, {S_['n_pairs_sequential']} "
             f"consecutive counting-line crossings; {S_['n_crossings']} front crossings)")
    if "time_headway_s" in stats:
        h = stats["time_headway_s"]
        L.append(f"* Time headway (counting line): n={h['n']}, median {fmt(h['median'])} s, p10 {fmt(h['p10'])} s, "
                 f"p90 {fmt(h['p90'])} s, min {fmt(h['min'])} s; {h['frac_below_1s']:.0%} < 1 s, {h['frac_below_2s']:.0%} < 2 s")
    for c, u in (("gap_m", "m"), ("f2f_m", "m"), ("time_gap_s", "s"), ("rel_speed_mps", "m/s")):
        if c in stats:
            x = stats[c]
            L.append(f"* Simultaneous `{c}`: n={x['n']} samples, median {fmt(x['median'])} {u}, p10 {fmt(x['p10'])}, "
                     f"p90 {fmt(x['p90'])}, min {fmt(x['min'])}")
    L.append(f"* **Sustained events: {S_['n_events']}**; crossing-only candidates: {S_['n_candidates']}\n")
    if len(evs):
        L.append(f"In-line events: {int((evs['configuration'] == 'in_line').sum())}; staggered (laterally offset "
                 f"{M['stagger_lateral_min_m']}–{M['same_lane_lateral_tol_m']} m): {int((evs['configuration'] == 'staggered').sum())}.\n")
        L.append("| start (IST) | lead→follow | dir | lane | config | dur s | min/mean gap m | median time gap s | headway s | rel v m/s | conf | severity |")
        L.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
        for _, r in evs.sort_values("t_start").iterrows():
            L.append(f"| {r['start_time_ist']} | {r['lead_id']}→{r['follow_id']} | {r['direction']} | {r['lane']} | "
                     f"{r['configuration']} ({r['mean_lateral_offset_m']:.2f} m) | {r['duration_s']:.1f} | {r['min_gap_m']:.1f}/{r['mean_gap_m']:.1f} | {r['median_time_gap_s']:.2f} | "
                     f"{r['headway_s']:.2f} | {r['mean_rel_speed_mps']:+.1f} | {r['confidence']:.2f} | {r['severity']} |")
        L.append("")
    if len(cnd):
        L.append("Crossing-only candidates (NOT verified, constant-speed inference at the counting line):\n")
        L.append("| time (IST) | lead→follow | dir | headway s | inferred time gap s | inferred gap m | conf |")
        L.append("|---|---|---|---|---|---|---|")
        for _, r in cnd.sort_values("t_start").iterrows():
            L.append(f"| {r['start_time_ist']} | {r['lead_id']}→{r['follow_id']} | {r['direction']} | {r['headway_s']:.2f} | "
                     f"{r['time_gap_inferred_s']:.2f} | {r['gap_inferred_m']:.1f} | {r['confidence']:.2f} |")
        L.append("")
    L.append("## Observation-zone limitation\n")
    L.append(f"* Zone length ≈ {zone['zone_length_m']:.1f} m ({zone['zone_basis']}); median track span "
             f"{zone['median_track_span_m']:.1f} m, median visible time {zone['median_visible_s']:.1f} s, median speed "
             f"{fmt(zone['median_speed_mps'], 1)} m/s.")
    L.append(f"* To observe one follower at the {E['time_gap_threshold_s']} s threshold for {E['min_duration_s']} s needs "
             f"≈ {zone['zone_needed_for_one_event_m']:.0f} m of continuous tracking; simultaneously tracked pairs: "
             f"{zone['n_pairs_simultaneous']} (≥ {E['min_duration_s']} s: {zone['n_pairs_sim_ge_min']}, longest "
             f"{zone['max_sim_duration_s']:.1f} s).")
    L.append(f"* **Verdict**: {'zone TOO SHORT to establish sustained tailgating reliably — ' if zone['too_short'] else ''}"
             "all measurements are preliminary; the crossing-based headway distribution is the most robust output.\n")
    L.append("## Sensitivity\n")
    L.append("```json\n" + json.dumps(sens, indent=1, default=str) + "\n```\n")
    L.append("Interpretation: the bumper gap shifts 1:1 with the leader length (lower-bound bias → gaps over-estimated); "
             "`timestamps` shows the gap error avoided by using per-object times instead of frame times; `reference_point` "
             "compares alternative gap definitions; `variable_speed` compares the constant-speed inferred gap with the "
             "directly measured gap.\n")
    L.append("## Limitations\n")
    L.append("* No ground truth: no accuracy is claimed. Heuristic vehicle classes drive the length bounds.")
    L.append("* Short visible road section (ground visible to ~10–15 m): few vehicle pairs are visible simultaneously; "
             "sustained-gap verification is only possible for slow/close pairs.")
    L.append("* Occlusion of the follower by the leader (and vice versa) truncates boxes; the observed-edge front point can "
             "then be biased; such samples lower the event confidence.")
    L.append("* Speeds are tracker estimates (filter); variable speed between crossings biases inferred gaps.")
    L.append("\nOutputs: `outputs/tailgating_events/` (pairs, gap_timeseries, events, events.json, summary.json, vehicles, "
             "lane_changes, crossings, sequential_pairs, sensitivity.json), `outputs/visualizations/14_*.png`.")
    with open(paths.out_path("outputs/reports/14_tailgating_report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L))


if __name__ == "__main__":
    main()
