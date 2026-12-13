"""Phase 12: direction-wise and category-wise vehicle counting at the counting line.

Inputs : outputs/tracking/track_states.csv, outputs/traffic_analytics/{road_model.json,
         track_direction.csv, vehicle_classes.csv}, data/extracted/frames/frame_meta.csv
Outputs: outputs/traffic_analytics/crossing_events.csv, counts_direction_category.csv/.json,
         counting_diagnostics.csv, outputs/reports/13_counts.md, outputs/visualizations/13_counting_*.png
Usage  : python scripts/13_vehicle_counting.py
"""
import _bootstrap  # noqa: F401

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from lidartg import classify, counting, paths, road, status
from lidartg.common import load_config, load_json, save_json, setup_logging

SCRIPT = "13_vehicle_counting.py"


def plot_crossings(states, ev, model, path):
    fig, ax = plt.subplots(figsize=(15, 6))
    obs = road.observed(states)
    s, _ = road.project(obs[["x", "y"]].to_numpy(), model)
    ax.scatter(obs["t"], s, s=0.3, c="0.75", rasterized=True, label="observed track states")
    for dname, c in (("A", "tab:red"), ("B", "tab:blue")):
        e = ev[ev.direction == dname]
        ax.scatter(e.t_cross, np.full(len(e), model["counting_line_s"]), marker="|", s=300, color=c,
                   label=f"crossing {dname} (n={len(e)})")
    ax.axhline(model["counting_line_s"], color="k", lw=1)
    z = model["observation_zone"]
    ax.axhspan(z["s_min"], z["s_max"], color="g", alpha=0.06)
    ax.set_xlabel("sensor time t [s]")
    ax.set_ylabel("s along road axis [m]")
    ax.set_title("Time-space diagram with counted crossings of the counting line")
    ax.legend(loc="upper right", fontsize=8, markerscale=1)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def main():
    log = setup_logging(SCRIPT)
    cfg = load_config("counting")
    kcfg = load_config("classification")
    inp = ["outputs/tracking/track_states.csv", "outputs/traffic_analytics/road_model.json",
           "outputs/traffic_analytics/track_direction.csv", "outputs/traffic_analytics/vehicle_classes.csv",
           "data/extracted/frames/frame_meta.csv"]
    A = "outputs/traffic_analytics/"
    outs = [A + "crossing_events.csv", A + "counts_direction_category.csv", A + "counts_direction_category.json"]
    with status.task(SCRIPT, phase=12, activity="Counting vehicles crossing the counting line by direction/category",
                     inputs=inp, outputs=outs) as t:
        states = pd.read_csv(paths.resolve(inp[0]))
        model = load_json(inp[1])
        dirs = pd.read_csv(paths.resolve(inp[2]))
        classes = pd.read_csv(paths.resolve(inp[3]))
        meta = pd.read_csv(paths.resolve(inp[4]))
        wall = counting.make_wall_clock(meta)
        # only confirmed tracks participate (unconfirmed are already 'uncertain' in track_direction)
        conf = set(dirs.loc[dirs.confirmed.astype(bool), "track_id"])
        st = states[states.track_id.isin(conf)]
        ev, diag = counting.count_crossings(st, model, dirs[dirs.track_id.isin(conf)], classes, cfg, wall,
                                            cfg.get("timezone_offset_h", 5.5))
        ev.to_csv(paths.out_path(outs[0]), index=False)
        diag.to_csv(paths.out_path(A + "counting_diagnostics.csv"), index=False)
        G = kcfg["groups"]
        if len(ev):
            ev["group"] = ev["category"].map(lambda c: classify.group_of(c, G))
            ev.to_csv(paths.out_path(outs[0]), index=False)
        tab = counting.grouped_count_table(ev, G)
        tab.to_csv(paths.out_path(outs[1]), index=False)
        md = counting.to_markdown(tab)
        cbg = counting.counts_by_group(ev, G)
        cbg.to_csv(paths.out_path(A + "counts_by_group.csv"), index=False)
        ee = model.get("entry_exit") or {"status": "unconfirmed"}
        cee = counting.counts_entry_exit(ev, G, ee)
        cee.to_csv(paths.out_path(A + "counts_entry_exit.csv"), index=False)
        md_g, md_ee = counting.to_markdown(cbg), counting.to_markdown(cee.fillna("-"))
        labels = model["direction_labels"]
        n_frag = int((ev.n_fragments > 1).sum()) if len(ev) else 0
        not_counted = diag[~diag.counted & diag.direction.isin(["A", "B"])]
        why = not_counted.reason.value_counts().to_dict()
        save_json({"table": tab.to_dict(orient="records"), "counts_by_group": cbg.to_dict(orient="records"),
                   "counts_entry_exit": cee.to_dict(orient="records"), "entry_exit_status": ee.get("status"),
                   "note": "groups (motor_vehicle / non_motorized / unknown) are kept in separate blocks",
                   "direction_labels": labels,
                   "count_direction_A": int(tab.iloc[-1]["Direction A"]),
                   "count_direction_B": int(tab.iloc[-1]["Direction B"]),
                   "counting_line_s": model["counting_line_s"], "n_events": len(ev),
                   "n_events_from_merged_fragments": n_frag,
                   "ab_chains_not_counted": {"n": int(len(not_counted)), "reasons": why},
                   "categories_heuristic": True}, outs[2])
        log.info("count table:\n%s\nby group:\n%s\nentry/exit:\n%s", md, md_g, md_ee)
        t0, t1 = meta.loc[meta.usable.astype(bool), "wall_time"].iloc[[0, -1]]
        rep = ["# Direction-wise vehicle counts (Phase 12)", "",
               f"Counting line s0 = {model['counting_line_s']:.1f} m along the data-derived road axis "
               f"(see 11_road_model.md). Observation period: {t0} – {t1} IST (frame_meta wall clock).", "",
               f"* {model.get('direction_display', {}).get('A', 'Direction A')} — {labels['A'][3:]}",
               f"* {model.get('direction_display', {}).get('B', 'Direction B')} — {labels['B'][3:]}", "",
               "## Category x direction (groups in separate blocks; HEURISTIC classes)", "", md, "",
               "## By road-user group", "", md_g, "",
               f"## Entry / exit (mapping status: **{ee.get('status')}**)", "", md_ee, "",
               "Entry/exit needs the gate side along the road axis; no data evidence for it was found "
               "(see 11_road_model.md), so only A/B are reported." if ee.get("status") != "confirmed" else
               f"Entry = Direction {ee['entry_direction']} (rule: {ee.get('rule')}).", "",
               "Categories are HEURISTIC size(+speed) classes (see 12_classification_rules.md). 'Uncertain' "
               "includes two-wheeler-sized objects at 11-18 km/h that may be bicycles or motorised two-wheelers.",
               "",
               "## Counting safeguards", "",
               f"* {len(ev)} crossing events; {n_frag} of them come from chains of >1 track fragment merged "
               f"in space-time (ID switches).",
               f"* A/B chains that did not produce a crossing: {len(not_counted)} — {why}.",
               f"* Stationary / uncertain chains are never counted: "
               f"{diag[~diag.counted & ~diag.direction.isin(['A', 'B'])].direction.value_counts().to_dict()}.",
               "* Each chain is counted at most once (first crossing in its own direction after s(t) smoothing);",
               "  simultaneous same-direction events < "
               f"{cfg['crossing']['dup_dt_s']} s and < {cfg['crossing']['dup_dd_m']} m apart are merged.",
               "", "No manual ground truth exists for this recording, so count accuracy is not quantified."]
        paths.out_path("outputs/reports/13_counts.md").write_text("\n".join(rep), encoding="utf-8")
        t.output("outputs/reports/13_counts.md")
        vp = "outputs/visualizations/13_counting_time_space.png"
        plot_crossings(st, ev, model, paths.out_path(vp))
        t.output(vp)
        # checks
        t.check("each track appears in at most one crossing event",
                (ev.track_id.value_counts().max() if len(ev) else 1) <= 1 and
                (pd.Series(";".join(ev.members).split(";")).value_counts().max() if len(ev) else 1) <= 1,
                "no double counting of a track")
        t.check("crossing events have finite times and wall_time", len(ev) == 0 or
                (np.isfinite(ev.t_cross).all() and ev.wall_time.notna().all()), f"{len(ev)} events")
        n_ab = int(dirs[dirs.track_id.isin(conf)].direction.isin(["A", "B"]).sum())
        t.check("crossing events found for A/B tracks", len(ev) > 0, f"{len(ev)} events from {n_ab} A/B tracks")
        cat_counts = {f"{c} ({classify.group_of(c, G).replace('_', '-')})":
                      int((ev.category == c).sum()) if len(ev) else 0 for c in kcfg["categories"]}
        t.stat("count_direction_A", int(tab.iloc[-1]["Direction A"]))
        t.stat("count_direction_B", int(tab.iloc[-1]["Direction B"]))
        t.stat("category_counts", cat_counts)
        t.stat("direction_labels", {d: model.get("direction_display", {}).get(d, f"Direction {d}") + " — "
                                    + labels[d][3:] for d in "AB"})
        t.stat("group_counts", {r["group"]: {"A": r["Direction A"], "B": r["Direction B"], "total": r["Total"]}
                                for r in cbg.to_dict("records")})
        t.stat("entry_exit", {"status": ee.get("status"), "entry_direction": ee.get("entry_direction"),
                              "table": cee.fillna("-").to_dict(orient="records")})
        t.event(f"Counted {len(ev)} vehicles: A={tab.iloc[-1]['Direction A']}, B={tab.iloc[-1]['Direction B']}")


if __name__ == "__main__":
    main()
