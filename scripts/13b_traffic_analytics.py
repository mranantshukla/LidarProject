"""Phase 13: traffic analytics — volume, speeds, density, headways, spacing, queues, dimension summaries.
Everything is split by direction (A/B; entry/exit only if the mapping is confirmed) and by road-user group
(motor_vehicle / non_motorized / unknown; heuristic classes).

Inputs : outputs/tracking/track_states.csv, outputs/traffic_analytics/{road_model.json,
         track_direction.csv, vehicle_classes.csv, crossing_events.csv}, data/extracted/frames/frame_meta.csv,
         configs/site_gate5.yaml (queue parameters)
Outputs: outputs/traffic_analytics/{volume_over_time.csv, volume_per_minute.csv, zone_speeds.csv,
         density_per_frame.csv, headways_by_direction.csv, headways_by_lane.csv, spacing_per_frame.csv,
         dimension_summary.csv, queue_timeseries.csv, queue_events.csv, traffic_analytics_summary.json},
         outputs/visualizations/13_*.png, outputs/reports/13_traffic_analytics.md
Usage  : python scripts/13b_traffic_analytics.py
"""
import _bootstrap  # noqa: F401

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from lidartg import analytics as an
from lidartg import classify, paths, road, status
from lidartg.common import load_config, load_json, save_json, setup_logging

SCRIPT = "13b_traffic_analytics.py"
DC = {"A": "tab:red", "B": "tab:blue"}
GT = {"motor_vehicle": "Motor vehicles", "non_motorized": "Non-motorized", "unknown": "Unknown (Uncertain)"}


def savefig(fig, rel, t):
    fig.tight_layout()
    fig.savefig(paths.out_path(rel), dpi=110)
    plt.close(fig)
    t.output(rel)


def main():
    log = setup_logging(SCRIPT)
    cfg = load_config("counting")
    kcfg = load_config("classification")
    site = load_config("site_gate5") if (paths.CONFIGS / "site_gate5.yaml").exists() else {}
    G = kcfg["groups"]
    ac = cfg.get("analytics", {})
    A, V = "outputs/traffic_analytics/", "outputs/visualizations/"
    inp = ["outputs/tracking/track_states.csv", A + "road_model.json", A + "track_direction.csv",
           A + "vehicle_classes.csv", A + "crossing_events.csv", "data/extracted/frames/frame_meta.csv"]
    with status.task(SCRIPT, phase=13, activity="Traffic analytics by direction and road-user group",
                     inputs=inp, outputs=[A + "traffic_analytics_summary.json"]) as t:
        states = pd.read_csv(paths.resolve(inp[0]))
        model = load_json(inp[1])
        dirs = pd.read_csv(paths.resolve(inp[2]))
        dirs = dirs[dirs.confirmed.astype(bool)]
        cls = pd.read_csv(paths.resolve(inp[3]))
        ev = pd.read_csv(paths.resolve(inp[4]))
        meta = pd.read_csv(paths.resolve(inp[5]))
        lab = model["direction_labels"]
        disp = model.get("direction_display", {d: f"Direction {d}" for d in "AB"})
        ee = model.get("entry_exit", {"status": "unconfirmed"})
        um = meta[meta.usable.astype(bool)]
        t_start, t_end = float(um.sensor_ts.iloc[0]), float(um.sensor_ts.iloc[-1])
        dur = t_end - t_start
        if "group" not in ev.columns:
            ev["group"] = ev.category.map(lambda c: classify.group_of(c, G))
        gmap = cls.set_index("track_id")["group"].to_dict()
        # ---------------------------------------------------------- volume
        vols, vol60s = [], []
        for g in list(G) + ["all"]:
            e = ev if g == "all" else ev[ev.group == g]
            v = an.volume_over_time(e, t_start, t_end, ac.get("volume_bin_s", 30)).assign(group=g)
            v["bin_start_rel_s"] = v.bin_start_t - t_start
            vols.append(v)
            vol60s.append(an.volume_over_time(e, t_start, t_end, 60).assign(group=g))
        vol = pd.concat(vols, ignore_index=True)
        vol.to_csv(paths.out_path(A + "volume_over_time.csv"), index=False)
        pd.concat(vol60s, ignore_index=True).to_csv(paths.out_path(A + "volume_per_minute.csv"), index=False)
        # ---------------------------------------------------------- zone states / speeds
        zs = an.zone_states(states, model, dirs)
        zs["group"] = zs.track_id.map(gmap).fillna("unknown")
        zs["v_win"] = an.windowed_speed(zs, 1.0)
        spd = an.track_zone_speeds(zs, ac.get("zone_speed_min_obs", 3), ac.get("max_plausible_speed_mps", 40))
        spd = spd.merge(cls[["track_id", "category", "group"]], on="track_id", how="left")
        spd.to_csv(paths.out_path(A + "zone_speeds.csv"), index=False)
        ok = spd[spd.reliability == "ok"]
        # ---------------------------------------------------------- density
        frames = um.frame.to_numpy()
        dens = []
        for g in list(G) + ["all"]:
            z = zs if g == "all" else zs[zs.group == g]
            dg = an.density_per_frame(z, model["observation_zone"], frames)
            dg["t"] = um.set_index("frame").sensor_ts.reindex(dg.frame).to_numpy()
            dens.append(dg.assign(group=g))
        den = pd.concat(dens, ignore_index=True)
        den.to_csv(paths.out_path(A + "density_per_frame.csv"), index=False)
        den_all = den[den.group == "all"]
        # ---------------------------------------------------------- spacing / headways
        lengths = cls.set_index("track_id").l_used.to_dict()
        spc = an.spacings(zs, lengths)
        if len(spc):
            spc["lead_group"] = spc.lead_track.map(gmap)
            spc["follow_group"] = spc.follow_track.map(gmap)
        spc.to_csv(paths.out_path(A + "spacing_per_frame.csv"), index=False)
        hws = []
        for scope, e in (("all_road_users", ev), ("motor_vehicle", ev[ev.group == "motor_vehicle"])):
            for by in ("direction", "lane"):
                h = an.headways(e, by)
                hws.append(h.assign(scope=scope))
        hw = pd.concat(hws, ignore_index=True)
        hw[hw.group_by == "direction"].to_csv(paths.out_path(A + "headways_by_direction.csv"), index=False)
        hw[hw.group_by == "lane"].to_csv(paths.out_path(A + "headways_by_lane.csv"), index=False)
        hw_mv = hw[(hw.scope == "motor_vehicle") & (hw.group_by == "direction")]
        # ---------------------------------------------------------- queues (motor vehicles only)
        q = site.get("queue", {}) or {}
        zmv = zs[zs.group == "motor_vehicle"]
        qts, qev = an.queue_analysis(zmv, model["zones"], lengths, q, um.set_index("frame").sensor_ts)
        qts.to_csv(paths.out_path(A + "queue_timeseries.csv"), index=False)
        qev.to_csv(paths.out_path(A + "queue_events.csv"), index=False)
        # ---------------------------------------------------------- dimensions
        dims = ev[["track_id", "category", "group", "direction"]].merge(
            cls[["track_id", "l_used", "w_used", "h_used", "confidence"]], on="track_id", how="left")
        dsum = dims.groupby(["group", "category"])[["l_used", "w_used", "h_used"]].agg(["count", "median", "min", "max"])
        dsum.columns = ["_".join(c) for c in dsum.columns]
        dsum.to_csv(paths.out_path(A + "dimension_summary.csv"))
        # ---------------------------------------------------------- summary
        def by_dg(df, col):
            return {d: {g: an.describe(df[(df.direction == d) & (df.group == g)][col]) for g in G} for d in "AB"}
        summary = {
            "observation_s": dur, "direction_labels": lab, "direction_display": disp,
            "entry_exit": {k: ee.get(k) for k in ("status", "entry_direction", "gate_side", "rule")},
            "counts": {d: {g: int(((ev.direction == d) & (ev.group == g)).sum()) for g in G} for d in "AB"},
            "flow_veh_per_h": {d: {g: float(((ev.direction == d) & (ev.group == g)).sum() / dur * 3600) for g in G}
                               for d in "AB"},
            "speed_mps_zone_reliable": by_dg(ok, "speed_filter_med"),
            "speed_mps_at_line": by_dg(ev, "speed_mps"),
            "speed_reliability": {"n_tracks_ok": int(len(ok)), "n_tracks_low": int((spd.reliability == "low").sum()),
                                  "rule": "ok if >=3 obs and >=0.5 s in zone and filter speed agrees with "
                                          "displacement/time within max(1.5 m/s, 20%)"},
            "vehicles_in_zone_per_frame": {g: {d: an.describe(den[den.group == g][f"n_{d}"]) for d in "AB"}
                                           for g in list(G) + ["all"]},
            "zone_length_m": model["observation_zone"]["s_max"] - model["observation_zone"]["s_min"],
            "headway_s_motor_vehicles": {d: an.describe(hw_mv[hw_mv.group == d].headway_s) for d in "AB"},
            "headway_s_all_road_users": {d: an.describe(hw[(hw.scope == "all_road_users") & (hw.group_by == "direction")
                                                          & (hw.group == d)].headway_s) for d in "AB"},
            "gap_m_approx_motor_pairs": {d: an.describe(spc[(spc.direction == d) & (spc.lead_group == "motor_vehicle")
                                                           & (spc.follow_group == "motor_vehicle")].gap_m_approx)
                                         if len(spc) else {} for d in "AB"},
            "queues": {"scope": "motor vehicles in each direction's approach zone (gate zone unavailable)"
                       if model["zones"]["gate"]["source"] == "unavailable" else "motor vehicles, approach zones",
                       "params": q, "n_events": int(len(qev)),
                       "events_per_direction": qev.direction.value_counts().to_dict() if len(qev) else {},
                       "max_queue_length_m": {d: float(qts[qts.direction == d].queue_length_m.max()) for d in "AB"},
                       "frac_time_with_queue": {d: float((qts[qts.direction == d].queue_vehicles > 0).mean())
                                                for d in "AB"}},
            "dimensions_by_category": dsum.reset_index().to_dict(orient="records"),
            "notes": ["categories and groups are HEURISTIC (size + speed)",
                      "speeds: tracker velocity projected on the road axis; queue speeds: +-1 s displacement",
                      "gap_m_approx uses LiDAR box lengths (lower bounds) -> gaps are upper bounds",
                      f"entry/exit mapping {ee.get('status')}: results are per data direction A/B"
                      if ee.get("status") != "confirmed" else "entry/exit mapping confirmed"],
        }
        save_json(summary, A + "traffic_analytics_summary.json")
        # ---------------------------------------------------------- charts
        gl = list(G)
        fig, ax = plt.subplots(figsize=(9, 5))
        x = np.arange(len(gl))
        for k, d in enumerate("AB"):
            b = ax.bar(x + (k - 0.5) * 0.38, [summary["counts"][d][g] for g in gl], 0.38, color=DC[d], label=disp[d])
            ax.bar_label(b)
        ax.set_xticks(x, [GT[g] for g in gl])
        ax.set_ylabel("road users counted at the line")
        ax.set_title(f"Direction-wise counts by road-user group ({dur / 60:.1f} min) — HEURISTIC groups", fontsize=10)
        ax.legend(fontsize=8)
        savefig(fig, V + "13_direction_counts.png", t)
        fig, axs = plt.subplots(1, len(gl), figsize=(15, 5), gridspec_kw={"width_ratios": [len(G[g]) + 0.5 for g in gl]})
        for a, g in zip(axs, gl):
            cats = G[g]
            xx = np.arange(len(cats))
            for k, d in enumerate("AB"):
                vals = [int(((ev.category == c) & (ev.direction == d)).sum()) for c in cats]
                bb = a.bar(xx + (k - 0.5) * 0.4, vals, 0.4, color=DC[d], label=f"Direction {d}")
                a.bar_label(bb, fontsize=8)
            a.set_xticks(xx, cats, rotation=30)
            a.set_title(GT[g])
        axs[0].set_ylabel("road users")
        axs[0].legend()
        fig.suptitle("Category distribution by direction — groups kept separate (HEURISTIC size+speed classes)")
        savefig(fig, V + "13_category_distribution.png", t)
        bs = ac.get("volume_bin_s", 30)
        fig, axs = plt.subplots(len(gl), 1, figsize=(12, 8), sharex=True)
        for a, g in zip(axs, gl):
            vv = vol[vol.group == g]
            for k, d in enumerate("AB"):
                a.bar(vv.bin_start_rel_s + (k + 0.5) * bs / 2, vv[f"count_{d}"], bs / 2.2, color=DC[d], label=f"Direction {d}")
            a.set_ylabel(f"per {bs} s")
            a.set_title(GT[g], fontsize=9)
            a.grid(alpha=0.3)
        axs[0].legend(fontsize=8)
        axs[-1].set_xlabel(f"time since {um.wall_time.iloc[0][:19]} IST [s]")
        fig.suptitle("Traffic volume over time")
        savefig(fig, V + "13_volume_over_time.png", t)
        fig, ax = plt.subplots(1, 2, figsize=(13, 4.5))
        for d in "AB":
            for g, ls in (("motor_vehicle", "-"), ("non_motorized", "--")):
                v = ok[(ok.direction == d) & (ok.group == g)].speed_filter_med * 3.6
                if len(v):
                    ax[0].hist(v, bins=np.arange(0, 60, 2), histtype="step", lw=1.8, ls=ls, color=DC[d],
                               label=f"{d} {GT[g]} (n={len(v)}, med {v.median():.0f})")
        ax[0].set_xlabel("speed in observation zone [km/h] (reliable tracks)")
        ax[0].set_ylabel("tracks")
        ax[0].legend(fontsize=7)
        ax[0].set_title("Speed distribution")
        ax[1].scatter(spd.speed_disp * 3.6, spd.speed_filter_med * 3.6, s=8,
                      c=np.where(spd.reliability == "ok", "tab:green", "tab:orange"))
        ax[1].plot([0, 60], [0, 60], "k--", lw=0.8)
        ax[1].set_xlabel("displacement/time in zone [km/h]")
        ax[1].set_ylabel("filter speed [km/h]")
        ax[1].set_title("Speed consistency (green = reliable)")
        savefig(fig, V + "13_speed_distribution.png", t)
        fig, ax = plt.subplots(1, 2, figsize=(13, 4.5))
        hmax = ac.get("headway_max_s", 60)
        for d in "AB":
            h = hw_mv[hw_mv.group == d].headway_s
            ax[0].hist(h[h <= hmax], bins=np.arange(0, hmax + 1, 1), alpha=0.6, color=DC[d],
                       label=f"{d} (n={len(h)}, med {h.median():.1f} s)")
        ax[0].set_xlabel("time headway at counting line [s] (motor vehicles, same direction)")
        ax[0].set_ylabel("pairs")
        ax[0].legend()
        ax[0].set_title("Headway distribution (motor vehicles)")
        if len(spc):
            for d in "AB":
                gg = spc[(spc.direction == d) & (spc.lead_group == "motor_vehicle") &
                         (spc.follow_group == "motor_vehicle")].gap_m_approx.dropna()
                ax[1].hist(gg, bins=np.arange(-5, 40, 1), alpha=0.6, color=DC[d], label=f"{d} (frame samples={len(gg)})")
        ax[1].set_xlabel("approx. bumper gap in zone, same lane [m] (motor-motor pairs)")
        ax[1].legend()
        ax[1].set_title("Inter-vehicle spacing (per-frame samples)")
        savefig(fig, V + "13_headway_spacing.png", t)
        fig, ax = plt.subplots(figsize=(12, 4))
        tr = den_all.t - t_start
        ax.plot(tr, den_all.n_A, color=DC["A"], lw=0.7, label="A (all road users)")
        ax.plot(tr, -den_all.n_B, color=DC["B"], lw=0.7, label="B (plotted negative)")
        ax.set_xlabel("time since start [s]")
        ax.set_ylabel("road users in zone")
        ax.set_title(f"Density: road users in the observation zone per frame (zone length {summary['zone_length_m']:.0f} m)")
        ax.legend()
        ax.grid(alpha=0.3)
        savefig(fig, V + "13_density_over_time.png", t)
        fig, ax = plt.subplots(2, 1, figsize=(12, 6), sharex=True)
        for a, d in zip(ax, "AB"):
            qq = qts[qts.direction == d]
            a.plot(qq.t - t_start, qq.queue_length_m, color=DC[d], lw=0.8, label="queue length [m]")
            a.plot(qq.t - t_start, qq.n_slow, color="k", lw=0.6, alpha=0.6, label="slow motor vehicles (<2 m/s)")
            for r in qev[qev.direction == d].itertuples():
                a.axvspan(r.t_start - t_start, r.t_end - t_start, color="orange", alpha=0.3)
            a.set_title(f"{disp[d]}: queue in approach zone (orange = queue events >= {q.get('min_stopped_s', 2)} s)",
                        fontsize=9)
            a.legend(fontsize=8)
            a.grid(alpha=0.3)
        ax[-1].set_xlabel("time since start [s]")
        savefig(fig, V + "13_queue.png", t)
        fig, ax = plt.subplots(figsize=(10, 8))
        obs = road.observed(states)
        mem = {int(m): (d, g) for ms, d, g in zip(ev.members, ev.direction, ev.group) for m in str(ms).split(";")}
        for tid, g in obs[obs.track_id.isin(mem)].groupby("track_id"):
            d, grp = mem[tid]
            ax.plot(g.y, g.x, color=DC[d], lw=0.5, alpha=0.5, ls="-" if grp == "motor_vehicle" else ":")
        cl = np.array(model["counting_line_xy"])
        ax.plot(cl[:, 1], cl[:, 0], "k-", lw=2.5, label="counting line")
        ax.plot(0, 0, "k^", ms=10, label="sensor")
        for d in "AB":
            ax.plot([], [], color=DC[d], label=disp[d])
        ax.plot([], [], color="k", ls=":", label="non-motorized / unknown")
        ax.invert_xaxis()
        ax.set_aspect("equal")
        ax.set_xlabel("y_level [m]")
        ax.set_ylabel("x_level [m]")
        ax.legend(fontsize=8)
        ax.grid(alpha=0.3)
        ax.set_title(f"Trajectories of the {len(ev)} counted road users")
        savefig(fig, V + "13_trajectories_counted.png", t)

        # ---------------------------------------------------------- report
        def fmt(dd):
            return ", ".join(f"{k}={v:.2f}" if isinstance(v, float) else f"{k}={v}" for k, v in dd.items()) or "n=0"
        R = ["# Traffic analytics (Phase 13) — Gate 5, IIT Roorkee", "",
             f"Observation period {dur:.0f} s. {disp['A']}: {lab['A'][3:]}. {disp['B']}: {lab['B'][3:]}.",
             f"Entry/exit mapping: **{ee.get('status')}**.", "", "## Flow (veh/h) by group", ""]
        for d in "AB":
            R.append(f"* {d}: " + ", ".join(f"{GT[g]} {summary['flow_veh_per_h'][d][g]:.0f}" for g in G))
        R += ["", "## Zone speeds (m/s, reliable tracks)", ""]
        for d in "AB":
            for g in G:
                R.append(f"* {d} / {GT[g]}: {fmt(summary['speed_mps_zone_reliable'][d][g])}")
        R += ["", f"Speed reliability: {summary['speed_reliability']}", "", "## Headways at the line (motor vehicles)", ""]
        for d in "AB":
            R.append(f"* {d}: {fmt(summary['headway_s_motor_vehicles'][d])}")
        R += ["", "## Density (road users in zone per frame)", ""]
        for g in list(G) + ["all"]:
            R.append(f"* {g}: A {fmt(summary['vehicles_in_zone_per_frame'][g]['A'])}; "
                     f"B {fmt(summary['vehicles_in_zone_per_frame'][g]['B'])}")
        R += ["", "## Spacing (approx. bumper gap, motor-motor same lane, m)", ""]
        for d in "AB":
            R.append(f"* {d}: {fmt(summary['gap_m_approx_motor_pairs'][d])}")
        R += ["", "## Queues", "", f"Scope: {summary['queues']['scope']}; parameters {q}.",
              f"{len(qev)} queue events; max queue length A {summary['queues']['max_queue_length_m']['A']:.1f} m, "
              f"B {summary['queues']['max_queue_length_m']['B']:.1f} m; fraction of time with a queue A "
              f"{summary['queues']['frac_time_with_queue']['A']:.1%}, B {summary['queues']['frac_time_with_queue']['B']:.1%}.",
              "", "Notes: " + "; ".join(summary["notes"]) + ".", "",
              "CSV/JSON: outputs/traffic_analytics/. Charts: outputs/visualizations/13_*.png."]
        paths.out_path("outputs/reports/13_traffic_analytics.md").write_text("\n".join(R), encoding="utf-8")
        t.output("outputs/reports/13_traffic_analytics.md")
        # ---------------------------------------------------------- checks / stats
        va = vol[vol.group == "all"]
        t.check("volume bins sum to the number of crossing events", int(va.count_total.sum()) == len(ev),
                f"{int(va.count_total.sum())} vs {len(ev)}")
        t.check("group volumes add up to the total", int(vol[vol.group != "all"].count_total.sum()) == len(ev), "")
        t.check("headways are non-negative", bool((hw.headway_s >= 0).all()), "")
        mv = ok[ok.group == "motor_vehicle"].speed_filter_med.median()
        t.check("median reliable motor-vehicle zone speed is plausible (1-35 m/s)", bool(1 <= mv <= 35),
                f"median {mv:.2f} m/s")
        t.stat("traffic_flow_veh_per_h", {d: {g: round(v, 1) for g, v in summary["flow_veh_per_h"][d].items()}
                                          for d in "AB"})
        t.stat("median_speed_kmh", {f"{d} {g}": round(summary["speed_mps_zone_reliable"][d][g].get("median", float("nan")) * 3.6, 1)
                                    for d in "AB" for g in ("motor_vehicle", "non_motorized")})
        t.stat("queue_events", int(len(qev)))
        log.info("flow %s; queues %s", summary["flow_veh_per_h"], summary["queues"])


if __name__ == "__main__":
    main()
