"""Phase 10: derive the road model from confirmed tracks and classify each track's direction.

Inputs : outputs/tracking/track_states.csv, outputs/tracking/tracks_summary.csv
Outputs: outputs/traffic_analytics/road_model.json, track_direction.csv,
         outputs/visualizations/11_*.png, outputs/reports/11_road_model.md
Usage  : python scripts/11_direction_classification.py
"""
import _bootstrap  # noqa: F401

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from lidartg import geometry, paths, road, status
from lidartg.common import load_config, save_json, setup_logging

SCRIPT = "11_direction_classification.py"
COL = {"A": "tab:red", "B": "tab:blue", "stationary": "0.4", "uncertain": "tab:orange"}


def plot_trajectories(states, dirs, model, path, title):
    fig, ax = plt.subplots(1, 2, figsize=(17, 8))
    obs = road.observed(states)
    dmap = dirs[dirs.track_id.isin(set(obs.track_id))].set_index("track_id")["direction"].to_dict()
    u, lat, o = (np.asarray(model[k]) for k in ("axis", "lateral", "origin"))
    for dname in ("uncertain", "stationary", "B", "A"):
        ids = [k for k, v in dmap.items() if v == dname]
        g = obs[obs.track_id.isin(ids)]
        for i, (tid, gg) in enumerate(g.groupby("track_id")):
            ax[0].plot(gg.y, gg.x, "-", color=COL[dname], lw=0.6, alpha=0.6,
                       label=f"{dname} ({len(ids)})" if i == 0 else None)
            s, d = road.project(gg[["x", "y"]].to_numpy(), model)
            ax[1].plot(s, d, "-", color=COL[dname], lw=0.6, alpha=0.6)
    z = model["observation_zone"]
    # zone polygon and lanes in level XY
    for a in ax[:1]:
        corners = [o + s * u + d * lat for s, d in ((z["s_min"], z["d_min"]), (z["s_max"], z["d_min"]),
                                                    (z["s_max"], z["d_max"]), (z["s_min"], z["d_max"]),
                                                    (z["s_min"], z["d_min"]))]
        c = np.array(corners)
        a.plot(c[:, 1], c[:, 0], "g--", lw=1.2, label="observation zone")
        cl = np.array(model["counting_line_xy"])
        a.plot(cl[:, 1], cl[:, 0], "k-", lw=2.5, label=f"counting line s={model['counting_line_s']:.1f} m")
        for ln in model["lanes"]:
            for dv in (ln["d_min"], ln["d_max"]):
                p = np.array([o + s * u + dv * lat for s in (z["s_min"] - 10, z["s_max"] + 10)])
                a.plot(p[:, 1], p[:, 0], ":", color=COL[ln["direction"]], lw=0.8)
            pc = o + (z["s_max"] + 3) * u + ln["d_center"] * lat
            a.text(pc[1], pc[0], ln["id"], color=COL[ln["direction"]], fontsize=10, weight="bold")
        a.arrow(o[1], o[0], 6 * u[1], 6 * u[0], width=0.25, color="tab:red")
        a.text(o[1] + 7 * u[1], o[0] + 7 * u[0], "+axis (A)", color="tab:red")
        a.plot(0, 0, "k^", ms=10, label="sensor")
        a.set_xlabel("y_level [m] (left +)")
        a.set_ylabel("x_level [m] (forward)")
        a.invert_xaxis()
        a.set_aspect("equal")
        a.grid(alpha=0.3)
        a.legend(loc="upper left", fontsize=8)
        a.set_title(title + " — level frame BEV (y axis flipped: as seen from behind the sensor)")
    ax[1].axvline(model["counting_line_s"], color="k", lw=2)
    ax[1].axvspan(z["s_min"], z["s_max"], color="g", alpha=0.07)
    for ln in model["lanes"]:
        ax[1].axhspan(ln["d_min"], ln["d_max"], color=COL[ln["direction"]], alpha=0.06)
        ax[1].text(z["s_min"], ln["d_center"], ln["id"], color=COL[ln["direction"]], weight="bold")
    ax[1].set_xlabel("s along road axis [m]")
    ax[1].set_ylabel("d lateral [m]")
    ax[1].grid(alpha=0.3)
    ax[1].set_title("road coordinates (s, d)")
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def plot_evidence(diag, model, path):
    fig, ax = plt.subplots(1, 3, figsize=(17, 4.8))
    m = diag["moving"]
    th = np.degrees(np.arctan2(m.dy, m.dx))
    ax[0].hist(th, bins=72, range=(-180, 180), weights=m.disp, color="0.4")
    for sgn, c in ((1, "tab:red"), (-1, "tab:blue")):
        ax[0].axvline(np.degrees(np.arctan2(sgn * model["axis"][1], sgn * model["axis"][0])), color=c)
    ax[0].set_xlabel("net displacement heading [deg] (level XY)")
    ax[0].set_ylabel("sum of displacement [m]")
    ax[0].set_title(f"heading mode (R={model['axis_concentration_R']:.2f}); red=A, blue=B")
    for dname, c in (("A", "tab:red"), ("B", "tab:blue")):
        vals = diag["lanes"][dname]["d_values"]
        if vals:
            ax[1].hist(vals, bins=np.arange(-15, 15.25, 0.25), color=c, alpha=0.6, label=f"{dname} (n={len(vals)})")
    for ln in model["lanes"]:
        ax[1].axvline(ln["d_center"], color=COL[ln["direction"]], ls="--")
        ax[1].axvline(ln["d_min"], color="k", lw=0.5)
        ax[1].axvline(ln["d_max"], color="k", lw=0.5)
    ax[1].set_xlabel("per-track median lateral offset d [m]")
    ax[1].set_title("lane evidence (GMM centres dashed)")
    ax[1].legend()
    c, n, sm = diag["coverage"]
    ax[2].bar(c, n, width=0.9, color="0.6", label="moving tracks observed per 1 m bin")
    ax[2].plot(c, sm, "k-", label="smoothed")
    ax[2].axvline(model["counting_line_s"], color="k", lw=2, label="counting line")
    z = model["observation_zone"]
    ax[2].axvspan(z["s_min"], z["s_max"], color="g", alpha=0.1, label="zone")
    ax[2].set_xlabel("s [m]")
    ax[2].legend(fontsize=8)
    ax[2].set_title("coverage along the road")
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def static_background_level(log):
    """Static scene (per-pixel background range) as level-frame points; None if unavailable."""
    try:
        from lidartg import frames as fs
        S = fs.FrameStore()
        bg = np.load(paths.PROCESSED / "background_range.npy")
        vf = np.load(paths.PROCESSED / "background_validfrac.npy")
        ok = (bg > 0) & (vf > 0.2)
        return geometry.to_level(S.dirs[ok] * bg[ok, None])
    except Exception as e:  # evidence source missing -> recorded, not fatal
        log.warning("static background unavailable: %s", e)
        return None


def gate_analysis(states, dirs, model, site, log):
    z = model["observation_zone"]
    edges = np.arange(np.floor(z["s_min"]) - 10, np.ceil(z["s_max"]) + 15, 1.0)
    centers = 0.5 * (edges[:-1] + edges[1:])
    xyz = static_background_level(log)
    span = road.static_span_profile(xyz, model, edges, z["d_min"], z["d_max"]) if xyz is not None \
        else np.zeros(len(centers))
    conf = dirs[dirs.confirmed]
    stops = road.stop_locations(states, model, conf)
    trav = road.traversal_speeds(states, model, conf, np.arange(np.floor(z["s_min"]), z["s_max"] + 0.1, 3.0))
    gate, side, ev = road.infer_gate(span, centers, stops, trav, z)
    if xyz is None:
        ev.insert(0, "static background map unavailable (data/processed/background_range.npy)")
    s_sensor, d_sensor = road.project(np.zeros((1, 2)), model)
    ev.append(f"sensor projects to s = {s_sensor[0]:.1f} m, d = {d_sensor[0]:.1f} m (beside the B lane); the "
              "user note 'sensor on the campus side of the gate' does not by itself fix whether the gate is "
              "at the +s or -s end, so it is not used as evidence")
    dm = (site or {}).get("direction_mapping") or {}
    if dm.get("gate_side") in ("+s", "-s"):
        side_final, src = dm["gate_side"], "manual"
        ev.append(f"gate_side set manually in site config: {dm['gate_side']} ({dm.get('evidence_note', '')})")
    else:
        side_final, src = side, "data"
    ee = road.entry_exit_mapping(side_final, src, ev)
    if dm.get("entry_direction") in ("A", "B") and ee["status"] == "confirmed" \
            and dm["entry_direction"] != ee["entry_direction"]:
        ee["evidence"].append(f"CONFLICT: site config entry_direction={dm['entry_direction']} vs derived "
                              f"{ee['entry_direction']}; manual value used")
        ee["entry_direction"] = dm["entry_direction"]
        ee["exit_direction"] = "B" if dm["entry_direction"] == "A" else "A"
    return gate, ee, {"centers": centers, "span": span, "stops": stops, "trav": trav}


def plot_gate_evidence(ga, model, diag, path):
    fig, ax = plt.subplots(3, 1, figsize=(13, 10), sharex=True)
    z = model["observation_zone"]
    ax[0].plot(ga["centers"], ga["span"], "k-")
    ax[0].axhline(0.6, color="r", ls="--", lw=0.8, label="gate threshold")
    ax[0].set_ylabel("fraction of road width\nwith static structure")
    ax[0].set_title("Gate evidence: static structure across the carriageway (background range model)")
    ax[0].legend()
    for dn, c in (("A", "tab:red"), ("B", "tab:blue")):
        tr = ga["trav"][ga["trav"].direction == dn]
        ax[1].step(tr.s_a, tr.median_mps, where="post", color=c, label=f"{dn} traversal speed (crossing times)")
    st = ga["stops"]
    ax[1].scatter(st.s_at_min, st.v_min, s=8, c=np.where(st.direction == "A", "tab:red", "tab:blue"), alpha=0.4,
                  label="per-track minimum 2 s-window speed")
    ax[1].axhline(0.5, color="k", lw=0.6, ls=":")
    ax[1].set_ylabel("m/s")
    ax[1].legend(fontsize=8)
    c, n, _ = diag["coverage"]
    ax[2].plot(c, diag["dwell"], "k-", label="samples per covering track (normalised)")
    ex = diag["dwell_excluded"]
    ax[2].scatter(c[ex], diag["dwell"][ex], color="r", s=15, label="excluded for counting line (stall artefact)")
    ax[2].axvline(model["counting_line_s"], color="g", lw=2, label="counting line")
    ax[2].set_ylabel("dwell ratio")
    ax[2].set_xlabel("s [m]")
    ax[2].legend(fontsize=8)
    for a in ax:
        a.axvspan(z["s_min"], z["s_max"], color="g", alpha=0.05)
        a.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def main():
    log = setup_logging(SCRIPT)
    cfg = load_config("counting")
    inp = ["outputs/tracking/track_states.csv", "outputs/tracking/tracks_summary.csv"]
    outs = ["outputs/traffic_analytics/road_model.json", "outputs/traffic_analytics/track_direction.csv"]
    with status.task(SCRIPT, phase=10, activity="Deriving road axis/lanes and classifying track directions",
                     inputs=inp, outputs=outs) as t:
        states = pd.read_csv(paths.resolve(inp[0]))
        summ = pd.read_csv(paths.resolve(inp[1]))
        log.info("tracks: %d states, %d tracks (%d confirmed)", len(states), len(summ),
                 int(summ.confirmed.astype(bool).sum()))
        conf_ids = set(summ.loc[summ.confirmed.astype(bool), "track_id"])
        model, diag = road.fit_road_model(states, summ, cfg)
        t.event(f"Road axis heading {model['axis_heading_deg']:.1f} deg (R={model['axis_concentration_R']:.2f}, "
                f"{model['n_tracks_used']} tracks); {len(model['lanes'])} lanes; counting line s0="
                f"{model['counting_line_s']:.1f} m")
        p = road.DirParams(**cfg.get("direction", {}))
        dirs = road.classify_directions(states, model, p)
        dirs["confirmed"] = dirs.track_id.isin(conf_ids)
        # unconfirmed tracks are never counted as A/B (kept for transparency)
        unc = ~dirs.confirmed & dirs.direction.isin(["A", "B"])
        dirs.loc[unc, "reason"] = "unconfirmed track (" + dirs.loc[unc, "direction"] + ")"
        dirs.loc[unc, "direction"] = "uncertain"
        site = load_config("site_gate5") if (paths.CONFIGS / "site_gate5.yaml").exists() else {}
        gate, ee, ga = gate_analysis(states, dirs, model, site, log)
        model["zones"] = road.build_zones(model, site)
        if gate is not None and model["zones"]["gate"]["source"] == "unavailable":
            model["zones"]["gate"] = {**gate, "d_min": model["observation_zone"]["d_min"],
                                      "d_max": model["observation_zone"]["d_max"], "source": "data"}
        model["entry_exit"] = ee
        model["direction_display"] = {d: road.direction_display(model, d) for d in "AB"}
        for e in ee["evidence"]:
            log.info("gate evidence: %s", e)
        t.event(f"Gate zone: {model['zones']['gate']['source']}; entry/exit mapping {ee['status']}")
        save_json(model, outs[0])
        dirs.to_csv(paths.out_path(outs[1]), index=False)
        vc = dirs[dirs.confirmed].direction.value_counts().to_dict()
        log.info("confirmed-track directions: %s", vc)
        log.info("uncertain reasons: %s", dirs[dirs.confirmed & (dirs.direction == "uncertain")]
                 .reason.str.split(" \\(").str[0].value_counts().to_dict())
        v1 = paths.out_path("outputs/visualizations/11_trajectories_by_direction.png")
        plot_trajectories(states[states.track_id.isin(conf_ids)], dirs, model, v1, "Confirmed tracks by direction")
        v2 = paths.out_path("outputs/visualizations/11_road_model_evidence.png")
        plot_evidence(diag, model, v2)
        v3 = paths.out_path("outputs/visualizations/11_gate_evidence.png")
        plot_gate_evidence(ga, model, diag, v3)
        for v in (v1, v2, v3):
            t.output(paths.resolve(v).relative_to(paths.PROJECT_ROOT))
        # report
        lines = ["# Road model and direction classification (Phase 10, heuristic, data-derived)", "",
                 f"* Axis (level frame): u = ({model['axis'][0]:.3f}, {model['axis'][1]:.3f}), heading "
                 f"{model['axis_heading_deg']:.1f} deg; axial concentration R = {model['axis_concentration_R']:.3f} "
                 f"from {model['n_tracks_used']} moving confirmed tracks (net displacement >= "
                 f"{cfg['road']['axis_min_disp_m']} m).",
                 f"* Origin (centroid of moving-track positions): ({model['origin'][0]:.2f}, {model['origin'][1]:.2f}).",
                 f"* {model['direction_labels']['A']}", f"* {model['direction_labels']['B']}",
                 f"* Counting line s0 = {model['counting_line_s']:.2f} m; observation zone s in "
                 f"[{model['observation_zone']['s_min']:.1f}, {model['observation_zone']['s_max']:.1f}], d in "
                 f"[{model['observation_zone']['d_min']:.1f}, {model['observation_zone']['d_max']:.1f}] m.", "",
                 "## Lanes (GMM with BIC on per-track median lateral offset)", "",
                 "| lane | direction | d_min | d_max | centre | sd | n tracks |", "|---|---|---|---|---|---|---|"]
        for ln in model["lanes"]:
            lines.append(f"| {ln['id']} | {ln['direction']} | {ln['d_min']:.2f} | {ln['d_max']:.2f} | "
                         f"{ln['d_center']:.2f} | {ln['d_sd']:.2f} | {ln['n_tracks']} |")
        lines += ["", "## Zones (road coordinates)", "", "| zone | values | source |", "|---|---|---|"]
        for k, v in model["zones"].items():
            vals = {kk: (round(vv, 2) if isinstance(vv, float) else vv) for kk, vv in v.items()
                    if kk not in ("source", "method")}
            lines.append(f"| {k} | {vals} | {v['source']} |")
        lines += ["", f"## Entry / exit mapping: **{ee['status']}**", "",
                  f"Rule (user-confirmed): {ee['rule']}. gate_side = {ee['gate_side']}, entry direction = "
                  f"{ee['entry_direction']}.", "", "Evidence examined:", ""] + [f"* {e}" for e in ee["evidence"]]
        if diag["dwell_excluded"].any():
            lines += ["", f"Counting-line placement excluded s-bins with anomalous dwell (box-centre stall, likely "
                          f"an occlusion shadow): s = {model['counting_line_excluded_s']}."]
        lines += ["", "## Direction classes (confirmed tracks)", ""] + \
                 [f"* {k}: {v}" for k, v in vc.items()] + \
                 ["", "Uncertain reasons: " + str(dirs[dirs.confirmed & (dirs.direction == "uncertain")]
                                                  .reason.value_counts().head(10).to_dict()),
                  "", "Figures: `outputs/visualizations/11_trajectories_by_direction.png`, "
                      "`outputs/visualizations/11_road_model_evidence.png`.",
                  "Lanes are statistical clusters of lateral position (no lane markings are observed)."]
        rp = paths.out_path("outputs/reports/11_road_model.md")
        rp.write_text("\n".join(lines), encoding="utf-8")
        t.output("outputs/reports/11_road_model.md")
        # checks
        t.check("road axis is well defined (axial concentration R >= 0.8)", model["axis_concentration_R"] >= 0.8,
                f"R={model['axis_concentration_R']:.3f}")
        z = model["observation_zone"]
        t.check("counting line lies inside the observation zone", z["s_min"] < model["counting_line_s"] < z["s_max"],
                f"s0={model['counting_line_s']:.1f}, zone=[{z['s_min']:.1f},{z['s_max']:.1f}]")
        n_mov = int((diag["moving"].track_id.isin(conf_ids)).sum())
        n_ab = int(dirs[dirs.confirmed].direction.isin(["A", "B"]).sum())
        t.check("most clearly-moving confirmed tracks get a direction (>= 90%)",
                n_ab >= 0.9 * n_mov, f"{n_ab} A/B vs {n_mov} moving (>= {cfg['road']['axis_min_disp_m']} m)")
        t.stat("direction_labels", {d: model["direction_display"][d] + " — " + model["direction_labels"][d][3:]
                                    for d in "AB"})
        t.stat("entry_exit_status", ee["status"])
        t.stat("road_axis_heading_deg", round(model["axis_heading_deg"], 1))
        t.stat("tracks_direction", vc)
        log.info("road model: %s", {k: model[k] for k in ("axis", "origin", "counting_line_s", "observation_zone")})
        log.info("labels: %s", model["direction_labels"])


if __name__ == "__main__":
    main()
