"""Phase 16: final technical report (agent A7).

    python scripts/15_generate_report.py [--dry]

Assembles outputs/reports/FINAL_REPORT.md and FINAL_REPORT.html (images embedded) exclusively from the
JSON/CSV outputs of the pipeline. Nothing is hard-coded: a missing upstream output is shown as
"not available" with the reason. Also aggregates the agent completion reports (agents/agent_reports/).
"""
import _bootstrap  # noqa: F401
import argparse
import contextlib
import glob
import re

import numpy as np
import pandas as pd

from lidartg import paths, status  # noqa: E402
from lidartg import report as rp  # noqa: E402
from lidartg.report import fmt, get, load, md_table, obj_to_md  # noqa: E402

SCRIPT = "15_generate_report.py"
PHASE = 16
OUT_MD = "outputs/reports/FINAL_REPORT.md"
OUT_HTML = "outputs/reports/FINAL_REPORT.html"


def img(rel, caption):
    """Markdown image link relative to outputs/reports/ (only if the file exists)."""
    p = paths.resolve(rel)
    if not p.exists():
        return f"_figure not available: `{rel}` missing_\n"
    return f"![{caption}](../../{rel})\n\n*{caption}* (`{rel}`)\n"


def first_existing(*rels):
    for r in rels:
        if paths.resolve(r).exists():
            return r
    return None


def upstream_reports(prefixes):
    out = []
    for pre in prefixes:
        out += sorted(glob.glob(str(paths.REP / f"{pre}*.md")))
    return [paths.Path(p).relative_to(paths.PROJECT_ROOT).as_posix() for p in out]


def md_excerpt(rel, max_lines=40, section=None):
    t = load(rel)
    if isinstance(t, rp.Missing):
        return f"_{t}_\n"
    lines = t.splitlines()
    if section:
        idx = [i for i, ln in enumerate(lines) if ln.startswith("#") and section.lower() in ln.lower()]
        if idx:
            j = idx[0] + 1
            k = next((m for m in range(j, len(lines)) if lines[m].startswith("## ")), len(lines))
            lines = lines[j:k]
        else:
            return ""
    lines = [re.sub(r"^#", "###", ln) if ln.startswith("#") else ln for ln in lines]
    ex = "\n".join(lines[:max_lines])
    more = f"\n\n_(excerpt; full text in `{rel}`)_" if len(lines) > max_lines else ""
    return ex + more + "\n"


def phase_table():
    st = status.read()
    rows = []
    for k, p in sorted(st["phases"].items(), key=lambda kv: int(kv[0])):
        rows.append({"phase": int(k), "name": p["name"], "status": p["status"],
                     "scripts": ", ".join(p["scripts"]), "message": (p.get("message") or "")[:120]})
    return md_table(rows, ["phase", "name", "status", "scripts", "message"])


def task_table():
    q = load("agents/task_queue.json")
    if not q:
        return f"_{q}_\n"
    rows = [{"task": k, "agent": t.get("agent"), "status": t.get("status"), "title": t.get("title"),
             "error / next": (t.get("error") or t.get("next_action") or "")[:100]} for k, t in q["tasks"].items()]
    return md_table(rows)


def files_section(A, pattern_filter, skip=()):
    """Render analytics files (json tables, csv heads, png figures) whose name passes the filter."""
    fs = sorted(f for f in glob.glob(str(paths.ANA / "*")) if pattern_filter(paths.Path(f).name.lower()))
    for f in fs:
        p = paths.Path(f)
        rel = p.relative_to(paths.PROJECT_ROOT).as_posix()
        if p.name in skip:
            continue
        if p.suffix == ".json":
            A(f"#### `{rel}`\n\n" + obj_to_md(load(rel)))
        elif p.suffix == ".png":
            A(img(rel, p.stem.replace("_", " ")))
    return fs


def build(missing):
    M = []
    A = M.append
    meta = load("data/extracted/frames/frame_meta.csv")
    insp = load("outputs/reports/01_file_inspection.json")
    dec = load("outputs/reports/04_decode_summary.json")
    val = load("outputs/reports/04_decode_validation.json")
    sid = load("outputs/reports/03_sensor_identification.json")
    gnd = load("outputs/reports/08_ground_segmentation.json")
    cal = load("data/processed/ground_calibration.json")
    det = load("outputs/detections/detections.csv")
    tsum = load("outputs/tracking/tracks_summary.csv")
    rm = load("outputs/traffic_analytics/road_model.json")
    ce = load("outputs/traffic_analytics/crossing_events.csv")
    cnt = load("outputs/traffic_analytics/counts_direction_category.json")
    cnt_csv = load("outputs/traffic_analytics/counts_direction_category.csv")
    vcls = load("outputs/traffic_analytics/vehicle_classes.csv")
    tdir = load("outputs/traffic_analytics/track_direction.csv")
    tgs = load("outputs/tailgating_events/summary.json")
    tge = load("outputs/tailgating_events/events.csv")
    vrep = load("outputs/reports/16_validation_report.json")
    man = load("data/processed/manual_counts.json")
    site = rp.site_cfg()
    rmd = rm if rm else None
    for name, o in [("detections", det), ("tracks", tsum), ("road model", rm), ("crossing events", ce),
                    ("counts", cnt), ("tailgating summary", tgs), ("validation", vrep)]:
        if isinstance(o, rp.Missing):
            missing.append(name)

    A("# LiDAR Vehicle Detection, Tracking, Counting and Tailgating Analysis — Final Technical Report\n")
    A(f"_Site: {get(site, 'site', 'name', default='not available')}. Generated automatically by "
      f"`scripts/15_generate_report.py` on {status.now_iso()} from the pipeline outputs. Every number below is read from "
      "an output file (cited); items whose inputs are missing are marked **not available** with the reason._\n")
    A("[TOC]\n")

    # ------------------------------------------------------------ summary
    A("## 1. Executive summary\n")
    s = []
    if not isinstance(meta, rp.Missing):
        us = meta[meta.usable]
        s.append(f"* Capture: {len(meta):,} frames ({fmt(len(us))} usable) over "
                 f"{fmt(float(meta.sensor_ts.iloc[-1] - meta.sensor_ts.iloc[0]), 1)} s, start {meta.wall_time.iloc[0]} IST "
                 "(`frame_meta.csv` wall_time, pcap clock in IST = UTC+5:30).")
    s.append(f"* Sensor: {get(sid, 'conclusion', default=str(sid))} (confidence {get(sid, 'confidence', default='n/a')}).")
    s.append(f"* Mount (from data): height {fmt(get(cal, 'height_m'), 2, ' m')}, pitch {fmt(get(cal, 'pitch_deg'), 2, '°')}, "
             f"roll {fmt(get(cal, 'roll_deg'), 2, '°')} (`ground_calibration.json`).")
    s.append(f"* Detections: {fmt(len(det)) if not isinstance(det, rp.Missing) else det}.")
    if not isinstance(tsum, rp.Missing):
        s.append(f"* Tracks: {len(tsum):,} total, {int(tsum.confirmed.astype(bool).sum()):,} confirmed (`tracks_summary.csv`).")
    else:
        s.append(f"* Tracks: {tsum}.")
    if not isinstance(ce, rp.Missing):
        bd = ce.direction.astype(str).value_counts().to_dict()
        s.append("* Counting-line crossings (all road users): " +
                 ", ".join(f"{rp.direction_label(k, rmd)}: {v}" for k, v in sorted(bd.items())) +
                 f"; total {len(ce)} (`crossing_events.csv`; per road-user group in section 6.0).")
    else:
        s.append(f"* Counts: {ce}.")
    if tgs:
        s.append(f"* Tailgating (PRELIMINARY, motor vehicles only): {fmt(get(tgs, 'n_events'))} events among "
                 f"{fmt(get(tgs, 'n_pairs'))} leader–follower pairs (`summary.json`).")
    else:
        s.append(f"* Tailgating: {tgs}.")
    mv = get(vrep, "manual", "summary")
    if mv:
        s.append(f"* Manual verification ({len(get(vrep, 'manual', 'intervals', default=[]))} intervals only): manual "
                 f"{mv['manual']} vs automatic {mv['automatic']} crossings, {mv['matched']} matched; count accuracy "
                 f"{fmt(mv.get('count_accuracy_pct'), 1)} % on those intervals.")
    else:
        s.append(f"* Manual verification: {get(vrep, 'manual', 'reason', default=str(vrep))}.")
    A("\n".join(s) + "\n")
    A("### Pipeline phase status (project_status.json)\n")
    A(phase_table())

    # ------------------------------------------------------------ site
    A("## 2. Site: " + str(get(site, "site", "name", default="not available (configs/site_gate5.yaml missing)")) + "\n")
    if site:
        st_ = site.get("site", {})
        A(md_table([
            {"item": "environment", "value": st_.get("environment")},
            {"item": "traffic", "value": st_.get("traffic")},
            {"item": "capture", "value": st_.get("capture")},
            {"item": "sensor mounting", "value": f"from data: height {fmt(get(cal, 'height_m'), 2, ' m')}, pitch "
                                                 f"{fmt(get(cal, 'pitch_deg'), 1, '°')}; surveyed position: "
                                                 f"{get(st_, 'sensor_mounting', 'surveyed_position') or 'not surveyed'}"},
            {"item": "road-user groups", "value": "; ".join(f"{k}: {', '.join(v)}" for k, v in
                                                          (site.get('road_user_groups') or {}).items())},
            {"item": "direction rule (user-confirmed)", "value": f"moving toward the gate = "
                                                                 f"{get(site, 'direction_mapping', 'toward_gate_is')}; "
                                                                 f"{get(site, 'direction_mapping', 'evidence_note')}"}]))
        ee = get(rm, "entry_exit", default=None)
        if ee:
            A(f"\nEntry/exit mapping (`road_model.json` → `entry_exit`): status **{ee.get('status')}**; entry direction "
              f"{ee.get('entry_direction')}, exit direction {ee.get('exit_direction')}, gate side {ee.get('gate_side')} "
              f"(source: {ee.get('source')}).\n\nEvidence:\n\n" + "\n".join(f"* {e}" for e in ee.get("evidence", [])) + "\n")
        else:
            A("\nEntry/exit mapping: not available ("
              + (str(rm) if not rm else "no `entry_exit` field in road_model.json")
              + ") → directions are reported as A/B with the mapping **unconfirmed**.\n")
        A(f"\nGate zone (road coordinates): {get(rm, 'zones', 'gate', default='not available')}.\n")
        A("\n> The site photograph is **context only** (user-annotated). Image coordinates are not LiDAR coordinates; "
          "no geometry, lane, line or direction in this report was taken from it.\n\n")
        A(img(st_.get("site_photo", "data/raw/site_photo_gate5.png"), "Gate No. 5 site photograph (context only; user annotations)"))
    A(img("outputs/visualizations/views/00_occupancy_heatmap.png",
          "Moving-point occupancy over 300 s with the data-derived road model (level frame)"))

    # ------------------------------------------------------------ dataset
    A("## 3. Dataset characteristics\n")
    if insp:
        A(obj_to_md({k: v for k, v in insp.items() if not isinstance(v, (list,)) or len(v) < 10}))
    else:
        A(f"{insp}\n")
    if not isinstance(meta, rp.Missing):
        us = meta[meta.usable]
        A(md_table([{"quantity": "frames (total / usable)", "value": f"{len(meta)} / {len(us)}"},
                    {"quantity": "frame rate (median dt)", "value": f"{np.median(np.diff(meta.sensor_ts)):.4f} s"},
                    {"quantity": "valid points / usable frame (median, min, max)",
                     "value": f"{us.valid_points.median():.0f}, {us.valid_points.min()}, {us.valid_points.max()}"},
                    {"quantity": "wall-clock start / end (IST, pcap clock)",
                     "value": f"{meta.wall_time.iloc[0]} / {meta.wall_time.iloc[-1]}"},
                    {"quantity": "sensor temperature (°C)", "value": f"{meta.temperature_c.min()}–{meta.temperature_c.max()}"}]))
    if dec:
        A(obj_to_md({k: v for k, v in dec.items() if not isinstance(v, list)}))
    A(img("outputs/visualizations/04_validation_frame_diagnostics.png", "Decoded frame diagnostics (range/intensity image, BEV, side view)"))

    # ------------------------------------------------------------ sensor
    A("## 4. Sensor identification\n")
    if sid:
        A(f"**{sid.get('conclusion')}** — confidence {sid.get('confidence')}.\n")
        A("\n".join(f"* {e}" for e in sid.get("evidence", [])) + "\n")
        if "decoder" in sid:
            A(f"\nDecoder: {sid['decoder']}\n")
    else:
        A(f"{sid}\n")
    if val:
        A("\nCoordinate convention: " + "; ".join(f"{k}: {v}" for k, v in (val.get("coordinate_convention") or {}).items()) + "\n")

    # ------------------------------------------------------------ quality
    A("## 5. Data quality\n")
    if val:
        A(obj_to_md({k: val[k] for k in ("range_percentiles_m", "intensity_percentiles", "xyz_ranges_m") if k in val}))
    A(obj_to_md(get(vrep, "decoded", default=vrep)))
    A("Decoder / timestamp record: " + md_excerpt("outputs/reports/03_decoder_debug_report.md", 25))

    # ------------------------------------------------------------ method
    A("## 6. Processing methodology\n")
    A("### 6.1 Coordinate frames and ground calibration\n")
    A("Sensor frame: x forward, y left, z up. Level frame: `p_level = R·p_sensor + t` (origin on the ground below the "
      "sensor, z = height above the fitted ground plane), see `docs/INTERFACES.md`.\n")
    if gnd:
        A(obj_to_md({"method": get(cal, "method"), "height_m": get(cal, "height_m"), "pitch_deg": get(cal, "pitch_deg"),
                     "roll_deg": get(cal, "roll_deg"), "inlier_rmse_m": get(cal, "inlier_rmse_m"),
                     "IMU pitch difference (deg)": get(gnd, "imu_pitch_diff_deg"),
                     "segmentation params": get(gnd, "segmentation", "params"),
                     "background ground recall": get(gnd, "segmentation", "bg_ground_recall"),
                     "median ground fraction / frame": get(gnd, "segmentation", "ground_frac", "median")}, 3))
    else:
        A(f"{gnd}\n")
    A(img("outputs/visualizations/views/03_ground_removed_bev.png", "Ground / non-ground split of a busy frame (level frame)"))
    sections = [("6.2 Preprocessing and frame analysis", ["05_", "06_", "07_"]), ("6.3 Detection", ["09_"]),
                ("6.4 Tracking", ["10_"]), ("6.5 Road model and direction classification", ["11_"]),
                ("6.6 Road-user classification", ["12_"]), ("6.7 Counting and traffic analytics", ["13"]),
                ("6.8 Headway / tailgating", ["14_"])]
    for title, pre in sections:
        A(f"### {title}\n")
        reps = upstream_reports(pre)
        if not reps:
            A(f"_not available: no `outputs/reports/{pre[0]}*.md` report written by the responsible agent yet._\n")
        for r in reps:
            A(f"From `{r}`:\n\n" + md_excerpt(r, 35))
    cfgs = sorted(glob.glob(str(paths.CONFIGS / "*.yaml")))
    A("### 6.9 Configuration files (all thresholds)\n")
    A("\n".join(f"* `configs/{paths.Path(c).name}`" for c in cfgs) + "\n")

    # ------------------------------------------------------------ counts
    A("## 7. Counts\n")
    if rm:
        A(f"Counting line at s = {fmt(get(rm, 'counting_line_s'), 2)} m along the data-derived road axis {get(rm, 'axis')} "
          f"(origin {get(rm, 'origin')}). Direction A = +axis. " +
          "; ".join(f"{rp.direction_label(k, rmd)} = {v}" for k, v in (get(rm, 'direction_labels', default={}) or {}).items()) +
          f". Observation zone: {get(rm, 'observation_zone')}.\n")
    else:
        A(f"Road model: {rm}\n")
    A("### 7.1 Counts by road-user group and direction (entry/exit status from road_model.json)\n")
    if not isinstance(ce, rp.Missing):
        cg = ce.copy()
        if "road_user_group" not in cg and "group" in cg:
            cg["road_user_group"] = cg["group"]
        if "road_user_group" not in cg:
            cg["road_user_group"] = cg["category"].map(rp.group_of) if "category" in cg else "unknown"
            A("_`road_user_group` derived from `category` via configs/site_gate5.yaml (column missing in crossing_events.csv)._\n\n")
        tab = pd.crosstab(cg.road_user_group.astype(str), cg.direction.astype(str)).reindex(list(rp.GROUPS), fill_value=0)
        tab.columns = [rp.direction_label(c, rmd) for c in tab.columns]
        tab["total"] = tab.sum(axis=1)
        tab.loc["all groups"] = tab.sum(axis=0)
        A(md_table(tab.reset_index().rename(columns={"road_user_group": "group", "index": "group"})))
        A("\nGroups are kept separate: motor_vehicle (Two-wheeler, Car, SUV/MUV, LCV, Bus, Truck, Other-motor), "
          "non_motorized (Bicycle, Pedestrian), unknown (Uncertain). Classification is **heuristic** (size + speed).\n")
    else:
        A(f"{ce}\n")
    ee_csv = load("outputs/traffic_analytics/counts_entry_exit.csv")
    A("\nEntry/exit table as written by the counting step (`counts_entry_exit.csv`; empty Entry/Exit columns = mapping "
      "not confirmed):\n\n" + (md_table(ee_csv) if not isinstance(ee_csv, rp.Missing) else f"{ee_csv}\n"))
    A("### 7.2 Summary table (direction × category)\n")
    if not isinstance(cnt_csv, rp.Missing):
        A(md_table(cnt_csv))
    elif cnt:
        A(obj_to_md(cnt))
    elif not isinstance(ce, rp.Missing) and "category" in ce:
        A("_counts_direction_category.* missing; table derived from crossing_events.csv:_\n\n")
        A(md_table(pd.crosstab(ce.direction.astype(str), ce.category.astype(str), margins=True).reset_index()))
    else:
        A(f"{cnt}\n")
    A("### 7.3 Direction-wise\n")
    if not isinstance(ce, rp.Missing):
        rows = []
        for d, g in ce.groupby(ce.direction.astype(str)):
            r = {"direction": rp.direction_label(d, rmd), "crossings": len(g)}
            if "speed_mps" in g:
                r.update({"median speed (km/h)": 3.6 * g.speed_mps.median(), "p85 speed (km/h)": 3.6 * g.speed_mps.quantile(0.85)})
            rows.append(r)
        A(md_table(rows, nd=1))
    else:
        A(f"{ce}\n")
    if not isinstance(tdir, rp.Missing):
        A("Tracks by direction class (`track_direction.csv`, includes non-crossing tracks): " +
          ", ".join(f"{k}: {v}" for k, v in tdir.direction.astype(str).value_counts().items()) + "\n")
    A(img("outputs/visualizations/views/08_direction.png", "Confirmed trajectories coloured by direction"))
    A(img("outputs/visualizations/views/06_counting.png", "Cumulative crossings and category × direction"))
    A("### 7.4 Category-wise (size + speed, heuristic)\n")
    if not isinstance(vcls, rp.Missing):
        A("Track categories (`vehicle_classes.csv`; heuristic):\n\n")
        if "road_user_group" in vcls:
            A(md_table(vcls.groupby([vcls.road_user_group.astype(str), vcls.category.astype(str)]).size()
                       .rename("tracks").reset_index().rename(columns={"road_user_group": "group"})))
        else:
            A(md_table(vcls.category.astype(str).value_counts().rename_axis("category").reset_index(name="tracks")))
    else:
        A(f"{vcls}\n")
    vs = load("outputs/traffic_analytics/vehicle_classes_summary.json")
    if vs:
        A(obj_to_md(vs))
    A(img("outputs/visualizations/views/07_size_scatter.png", "Classification: length vs height per track"))

    # ------------------------------------------------------------ analytics
    A("## 8. Traffic analytics\n")
    fs = files_section(A, lambda n: "queue" not in n, skip=("road_model.json", "counts_direction_category.json",
                                                            "vehicle_classes_summary.json"))
    if not fs:
        A("_not available: outputs/traffic_analytics/ is empty._\n")
    A("CSV outputs: " + ", ".join(f"`{paths.Path(f).name}`" for f in fs if f.endswith(".csv")) + "\n")
    for r in upstream_reports(["13b_"]):
        A(f"From `{r}`:\n\n" + md_excerpt(r, 40))

    # ------------------------------------------------------------ queue
    A("## 9. Queue analysis (gate approach)\n")
    qs = get(load("outputs/traffic_analytics/traffic_analytics_summary.json"), "queues", default=None)
    if qs:
        A("Queue summary (`traffic_analytics_summary.json` → `queues`):\n\n" + obj_to_md(qs, 3))
        if qs.get("n_events") == 0:
            A("\n**No queue was detected** in the 300 s capture with these parameters (no motor vehicle stopped or crawled "
              "in a platoon within an approach zone). The gate zone itself is not identified in the data, so queueing at the "
              "barrier outside the observed road section cannot be assessed.\n")
    qf = sorted(f for f in glob.glob(str(paths.ANA / "*")) if "queue" in paths.Path(f).name.lower())
    if not qf and not qs:
        A("**not available** — no queue output (`outputs/traffic_analytics/*queue*`) was produced by the analytics step.\n")
    for f in qf:
        p = paths.Path(f)
        rel = p.relative_to(paths.PROJECT_ROOT).as_posix()
        d_ = load(rel) if p.suffix in (".csv", ".json") else None
        if p.suffix == ".json":
            A(f"#### `{rel}`\n\n" + obj_to_md(d_))
        elif p.suffix == ".csv" and isinstance(d_, rp.Missing):
            A(f"#### `{rel}`: {d_}\n")
        elif p.suffix == ".csv" and len(d_) == 0:
            A(f"#### `{rel}`: 0 rows (no queue events)\n")
        elif p.suffix == ".csv" and {"direction", "n_slow", "n_stopped"} <= set(d_.columns):
            agg = d_.groupby("direction").agg(frames=("n_slow", "size"), frames_with_slow=("n_slow", lambda x: int((x > 0).sum())),
                                              frames_with_stopped=("n_stopped", lambda x: int((x > 0).sum())),
                                              max_slow=("n_slow", "max"), max_stopped=("n_stopped", "max"))
            if "queue_length_m" in d_:
                agg["max_queue_length_m"] = d_.groupby("direction").queue_length_m.max()
            agg.index = [rp.direction_label(i, rmd) for i in agg.index]
            A(f"#### `{rel}` (summary over {len(d_)} rows)\n\n" + md_table(agg.reset_index().rename(columns={"index": "direction"})))
        elif p.suffix == ".csv":
            A(f"#### `{rel}` (first 15 of {len(d_)} rows)\n\n" + md_table(d_.head(15)))
        elif p.suffix == ".png":
            A(img(rel, p.stem.replace("_", " ")))
    A(f"\nQueue parameters (`configs/site_gate5.yaml`): {get(site, 'queue')}. Gate zone: "
      f"{get(rm, 'zones', 'gate', default='not available')}.\n")

    # ------------------------------------------------------------ tailgating
    A("## 10. Tailgating analysis (PRELIMINARY)\n")
    A("> All headway / tailgating figures are **preliminary**: they rest on LiDAR-derived box extents and tracked "
      "positions of a single roadside flash LiDAR (occlusion, truncated boxes, ~1.4 m intra-frame motion at 15 m/s), "
      "and thresholds that are configuration choices (`configs/tailgating.yaml`), not legal definitions. Scope per "
      f"site config: {get(site, 'tailgating_scope')}.\n")
    if tgs:
        A(obj_to_md({k: v for k, v in tgs.items() if k not in ("events", "headway_hist")}))
    else:
        A(f"{tgs}\n")
    thr = load("configs/tailgating.yaml", "text")
    if not isinstance(thr, rp.Missing):
        A("Thresholds (`configs/tailgating.yaml`):\n\n```yaml\n" + thr.strip() + "\n```\n")
    if not isinstance(tge, rp.Missing):
        A(f"Events (`events.csv`, first 25 of {len(tge)}):\n\n" + md_table(tge.head(25)))
    else:
        A(f"Events: {tge}\n")
    A(img("outputs/visualizations/views/09_tailgating_bev.png", "Frame with leader–follower gaps"))
    A(img("outputs/visualizations/views/09_tailgating_hist.png", "Headway and spacing distributions (preliminary)"))
    for r in upstream_reports(["14_"]):
        A(f"From `{r}`:\n\n" + md_excerpt(r, 30, "limitation"))

    # ------------------------------------------------------------ validation
    A("## 11. Validation\n")
    if vrep:
        ch = vrep.get("checks", [])
        A(f"{sum(c['ok'] for c in ch)}/{len(ch)} automated checks passed (`outputs/reports/16_validation_report.md`).\n\n")
        A(md_table([{"check": c["name"], "result": "PASS" if c["ok"] else "FAIL", "detail": c["detail"]} for c in ch]))
        na_ = [k for k, v in vrep.items() if isinstance(v, dict) and v.get("status") == "not available"]
        if na_:
            A("Sections not available: " + "; ".join(f"{k} ({vrep[k].get('reason')})" for k in na_) + "\n")
        for k, title in [("ground_preservation", "Ground removal vs vehicle points"), ("box_fit", "Box fit residuals"),
                         ("detection_consistency", "Detection consistency"),
                         ("id_stability", "ID stability"), ("road", "Road axis vs trajectories"),
                         ("direction", "Direction sanity"), ("counting", "Duplicate counting"), ("size", "Size plausibility"),
                         ("headway", "Headway reference points")]:
            v = vrep.get(k)
            if isinstance(v, dict) and v.get("status") == "ok":
                A(f"#### {title}\n\n" + obj_to_md({kk: vv for kk, vv in v.items() if kk not in
                                                   ("status", "fragmentation_examples", "summary_keys", "columns",
                                                    "counts_json", "lanes")}, 3))
        A("### 11.1 Manual verification of counts\n")
        m = vrep.get("manual", {})
        if m.get("status") == "ok":
            A(f"Method: {get(man, 'method', default=m.get('method'))}\n\n")
            rows = []
            for r in m["intervals"]:
                for d, v in r["per_direction"].items():
                    rows.append({"interval": r["interval"], "window (s)": f"{r['t_start_s']:.0f}–{r['t_end_s']:.0f}",
                                 "direction": rp.direction_label(d, rmd), "manual": v["manual"],
                                 "manual uncertain": v["manual_uncertain"], "automatic": v["automatic"],
                                 "matched": v["matched"], "missed by auto (t)": str(v["missed_by_auto"]),
                                 "extra in auto (t)": str(v["extra_in_auto"])})
            A(md_table(rows))
            sm = m["summary"]
            A("\nBy road-user group (verified intervals only):\n\n" +
              md_table([{"group": g, **v} for g, v in sm.get("by_group", {}).items()]))
            A(f"\nOver the verified intervals only: count accuracy **{fmt(sm.get('count_accuracy_pct'), 1)} %** "
              f"(1 − |auto − manual| / manual), manual crossings found by the automation "
              f"{fmt(sm.get('event_match_rate_manual_pct'), 1)} %, automatic crossings confirmed "
              f"{fmt(sm.get('auto_events_confirmed_pct'), 1)} %. {m.get('caveat')}. No dataset-wide precision/recall "
              "is claimed (no ground truth outside these intervals).\n")
            for iv in (man.get("intervals", []) if man else [])[:1]:
                for p in iv.get("images", [])[:1]:
                    A(img(p, f"Manual verification image ({iv.get('id')})"))
        else:
            A(f"**not available** — {m.get('reason')}\n")
    else:
        A(f"{vrep}\n")

    # ------------------------------------------------------------ figures
    A("## 12. Visualizations\n")
    vm = load("outputs/visualizations/views/manifest.json")
    if vm:
        for k, v in vm.items():
            if k.startswith("_") or not isinstance(v, dict):
                continue
            if v.get("status") == "ok":
                for f in v.get("files", []):
                    if f.endswith(".png") and "occupancy" not in f:
                        A(img(f, f"{k}: {v.get('note', '')}".strip(": ")))
            else:
                A(f"* {k}: **{v.get('status')}** — {v.get('reason')}\n")
    an = load("outputs/visualizations/17_tracking_animation.json")
    A(f"\nAnimation: `outputs/visualizations/17_tracking_animation.gif` — {get(an, 'content', default=str(an))}, frames "
      f"{get(an, 'frames')} (open the GIF separately; not embedded).\n")
    A("Interactive viewer: `python scripts/view_frames.py --start 100` (keys N/P, SPACE, 1–5 layers, C colour); "
      "offscreen: `--render --frames ...`.\n")

    # ------------------------------------------------------------ limitations
    A("## 13. Limitations\n")
    lim = ["Single static roadside flash LiDAR (FOV ≈ ±70° × ±44°, ground visible only to ~10–15 m): far-lane road "
           "users are partially occluded by near-lane traffic; box dimensions of truncated/occluded objects are unreliable.",
           "Each frame is read out over ~96 ms in row bands; a fast vehicle moves ~1.4 m within one frame (rolling-shutter "
           "distortion of shape and length).",
           "Road-user categories (two-wheeler vs bicycle vs pedestrian etc.) are heuristic (size + speed); bicycles and slow "
           "two-wheelers overlap in both, hence the 'unknown' group.",
           "Entry/exit labels depend on the gate side, which is " +
           str(get(rm, "entry_exit", "status", default="unconfirmed")) + " in road_model.json; A/B are data-derived.",
           "Counting accuracy is only known for the manually verified intervals (single annotator reading point-cloud "
           "images); no dataset-wide precision/recall is reported.",
           "Tailgating results are preliminary measurements, not enforcement-grade evidence."]
    if missing:
        lim.append("Upstream outputs missing at report time: " + ", ".join(missing) + " (see the respective sections).")
    if vrep:
        failed = [c["name"] for c in vrep.get("checks", []) if not c["ok"]]
        if failed:
            lim.append("Failed validation checks: " + "; ".join(failed) + ".")
    A("\n".join(f"* {x}" for x in lim) + "\n")
    A("## 14. Recommendations\n")
    rec = ["Survey the sensor position and the gate location (or mark the gate zone in road coordinates) to confirm the "
           "entry/exit mapping and enable gate-referenced queue analysis.",
           "Collect a short synchronised video for ground truth of detection, counting and road-user classes; extend manual "
           "verification to more intervals and a second annotator.",
           "Fuse with a camera for category confirmation (bicycle vs motorcycle); fine-tune a learned detector on "
           "pseudo-labels from this pipeline.",
           "Correct per-point timestamps (rolling readout) in box fitting and speed estimation.",
           "Calibrate tailgating thresholds against local regulations / speed-dependent safe-distance rules before use."]
    A("\n".join(f"* {x}" for x in rec) + "\n")

    # ------------------------------------------------------------ reproduction
    A("## 15. Reproduction\n")
    scripts = sorted(paths.Path(p).name for p in glob.glob(str(paths.PROJECT_ROOT / "scripts" / "[0-9][0-9]*.py")))
    order = []
    for k, (name, scs) in sorted(status.PHASES.items()):
        for sc in scs:
            order.append((k, sc, sc in scripts))
    A("Run from the project root (`E:\\BTPwork\\lidar_tailgating`), Python 3.13 environment:\n\n```bash\n" +
      "\n".join(f"python scripts/{sc}{'' if ok else '   # (script not present)'}" for _, sc, ok in order) +
      "\npython -m lidartg.report_viz --views --animation   # views + animation\n"
      "python scripts/16_validate.py --prepare-manual      # manual-verification images\n"
      "python -m pytest tests -q -p no:cacheprovider\n```\n")
    rn = first_existing("README.md", "scripts/run_pipeline.py", "run_pipeline.py")
    if rn:
        A(f"See also `{rn}`.\n")

    # ------------------------------------------------------------ agents
    A("## 16. Agent task status and completion reports\n")
    A(task_table())
    reps = rp.agent_reports()
    if not reps:
        A("_not available: no completion reports in agents/agent_reports/ yet._\n")
    seen = {}
    for r in reps:     # keep the newest copy per agent/file name
        key = re.sub(r"_\d{4}-\d{2}-\d{2}T\d{6}", "", paths.Path(r["file"]).name)
        seen[key] = r
    A("\n## Appendix A — Agent completion reports\n")
    for key, r in sorted(seen.items()):
        body = re.sub(r"^(#+)", lambda m_: "###" + m_.group(1), r["text"], flags=re.M)
        A(f"### `{r['file']}`\n\n{body}\n")
    return "\n".join(M)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true", help="do not update project_status.json")
    a = ap.parse_args()
    from lidartg.common import setup_logging
    log = setup_logging("15_generate_report")

    @contextlib.contextmanager
    def dry(*_, **__):
        class T:
            def __getattr__(self, k):
                return lambda *x, **y: None
        yield T()
    task = dry if a.dry else status.task
    with task(SCRIPT, PHASE, "Assembling the final technical report from pipeline outputs",
              inputs=["outputs/", "agents/agent_reports/"], outputs=[OUT_MD, OUT_HTML]) as t:
        missing = []
        md = build(missing)
        p = paths.out_path(OUT_MD)
        p.write_text(md, encoding="utf-8")
        html = rp.md_to_html(md, p.parent, "LiDAR traffic analysis — final report")
        paths.out_path(OUT_HTML).write_text(html, encoding="utf-8")
        n_img = html.count("data:image/")
        log.info("wrote %s (%d chars) and %s (%d embedded images); missing: %s", OUT_MD, len(md), OUT_HTML, n_img, missing)
        t.check("report written with embedded figures", p.exists() and n_img > 0, f"{n_img} images embedded")
        t.stat("report_not_available_items", len(re.findall(r"not available", md)))
        if missing:
            t.incomplete("report generated with missing upstream outputs: " + ", ".join(missing))


if __name__ == "__main__":
    main()
