"""Phase 11: heuristic size classification of tracked vehicles.

Inputs : outputs/tracking/track_states.csv, tracks_summary.csv, outputs/detections/detections.csv
         (optional, for per-frame truncation / point counts), outputs/traffic_analytics/track_direction.csv
Outputs: outputs/traffic_analytics/vehicle_classes.csv, outputs/reports/12_classification_rules.md,
         outputs/visualizations/12_*.png
Usage  : python scripts/12_vehicle_classification.py [--explore]   (--explore: plots only, no labels)
"""
import _bootstrap  # noqa: F401
import argparse

import matplotlib
matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from lidartg import classify, paths, status
from lidartg.common import load_config, save_json, setup_logging

SCRIPT = "12_vehicle_classification.py"
CCOL = {"Two-wheeler": "tab:green", "Car": "tab:blue", "SUV/MUV": "tab:cyan", "LCV": "tab:olive",
        "Bus": "tab:red", "Truck": "tab:brown", "Other-motor": "tab:purple", "Uncertain": "0.6",
        "Bicycle": "tab:pink", "Pedestrian": "gold"}


def plot_distributions(res, path, title):
    fig, ax = plt.subplots(2, 3, figsize=(17, 9))
    for i, k in enumerate(("l", "w", "h")):
        a = ax[0, i]
        a.hist(res[f"{k}_used"], bins=np.arange(0, 16 if k == "l" else 5, 0.1), color="0.35")
        a.set_xlabel(f"{k} (p90 over good frames) [m]")
        a.set_ylabel("tracks")
        a.set_title(f"{k}: median {res[f'{k}_used'].median():.2f} m, n={len(res)}")
        a.grid(alpha=0.3)
    for j, (xa, ya) in enumerate((("l", "h"), ("l", "w"), ("w", "h"))):
        a = ax[1, j]
        for c, g in res.groupby("category"):
            a.scatter(g[f"{xa}_used"], g[f"{ya}_used"], s=12, alpha=0.7, color=CCOL.get(c, "k"), label=f"{c} ({len(g)})")
        a.set_xlabel(f"{xa} [m]")
        a.set_ylabel(f"{ya} [m]")
        a.grid(alpha=0.3)
    ax[1, 0].legend(fontsize=8)
    fig.suptitle(title + " (LiDAR boxes = lower bounds of true size; HEURISTIC classes)")
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def plot_rules(res, rules, path):
    fig, ax = plt.subplots(figsize=(11, 7))
    for c, g in res.groupby("category"):
        ax.scatter(g.l_used, g.h_used, s=14, alpha=0.75, color=CCOL.get(c, "k"), label=f"{c} ({len(g)})")
    for r in rules:
        if r["category"] in ("Other-motor", "Uncertain"):
            continue
        l0, l1 = r.get("l_min", 0), r.get("l_max", 16)
        h0, h1 = r.get("h_min", 0), r.get("h_max", 4.5)
        ax.add_patch(mpatches.Rectangle((l0, h0), l1 - l0, h1 - h0, fill=False, ec=CCOL[r["category"]], lw=1.5, ls="--"))
        vtxt = f" v>={r['v_min']}" if "v_min" in r else (f" v<={r['v_max']}" if "v_max" in r else "")
        ax.text(l0 + 0.05, h1 - 0.12, r["category"] + vtxt, color=CCOL[r["category"]], fontsize=8)
    ax.set_xlim(0, 16)
    ax.set_ylim(0, 4.5)
    ax.set_xlabel("length l (p90) [m]")
    ax.set_ylabel("height h (p90) [m]")
    ax.set_title("Size(+speed) rules (dashed, first match wins; width/speed bounds partly not shown) — HEURISTIC",
                 fontsize=10)
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--explore", action="store_true", help="only plot dimension distributions")
    a = ap.parse_args()
    log = setup_logging(SCRIPT)
    cfg = load_config("classification")
    inp = ["outputs/tracking/track_states.csv", "outputs/tracking/tracks_summary.csv",
           "outputs/detections/detections.csv", "outputs/traffic_analytics/track_direction.csv"]
    out = "outputs/traffic_analytics/vehicle_classes.csv"
    with status.task(SCRIPT, phase=11, activity="Heuristic vehicle size classification from track dims",
                     inputs=inp, outputs=[out]) as t:
        states = pd.read_csv(paths.resolve(inp[0]))
        summ = pd.read_csv(paths.resolve(inp[1]))
        dets = None
        if paths.resolve(inp[2]).exists():
            cols = ["det_id", "n_points", "truncated", "min_range_m", "l", "w", "h"]
            dets = pd.read_csv(paths.resolve(inp[2]), usecols=lambda c: c in cols)
            log.info("joined %d detections for frame-quality info", len(dets))
        else:
            t.event("detections.csv not found: classifying without per-frame truncation info", "warning")
        conf_ids = set(summ.loc[summ.confirmed.astype(bool), "track_id"])
        dirs = pd.read_csv(paths.resolve(inp[3])) if paths.resolve(inp[3]).exists() else None
        st = states[states.track_id.isin(conf_ids)]
        res = classify.classify_tracks(st, cfg, dets, summ)
        if dirs is not None:
            res = res.merge(dirs[["track_id", "direction"]], on="track_id", how="left")
        moving = res[res.direction.isin(["A", "B"])] if "direction" in res else res
        suffix = "_explore" if a.explore else ""
        p1 = paths.out_path(f"outputs/visualizations/12_dimension_distributions{suffix}.png")
        plot_distributions(moving, p1, f"Per-track dims of moving confirmed tracks (n={len(moving)})")
        t.output(f"outputs/visualizations/12_dimension_distributions{suffix}.png")
        qs = moving[["l_used", "w_used", "h_used", "n_good", "speed_med"]].quantile([.05, .1, .25, .5, .75, .9, .95])
        log.info("dimension quantiles (moving tracks):\n%s", qs.round(2).to_string())
        if a.explore:
            t.incomplete("explore run (plots only)")
            return
        p2 = paths.out_path("outputs/visualizations/12_size_rules_l_vs_h.png")
        plot_rules(moving, cfg["rules"], p2)
        t.output("outputs/visualizations/12_size_rules_l_vs_h.png")
        res.to_csv(paths.out_path(out), index=False)
        allcats = cfg["categories"]
        vc = moving.category.value_counts().reindex(allcats, fill_value=0)
        cc = moving.groupby(["category", "confidence"]).size().unstack(fill_value=0)
        log.info("categories (moving tracks):\n%s", cc.to_string())
        gc = moving.groupby("group").size().to_dict()
        save_json({"categories_moving_tracks": vc.to_dict(), "groups_moving_tracks": gc, "categories_all_confirmed":
                   res.category.value_counts().to_dict(), "n_tracks": len(res), "heuristic": True},
                  "outputs/traffic_analytics/vehicle_classes_summary.json")
        # report
        L = ["# Vehicle size classification rules (Phase 11) — HEURISTIC", "",
             "Classes are assigned from box dimensions only (no appearance model, no ground truth). LiDAR boxes",
             "cover only the faces visible to the sensor, so per-frame l/w/h are lower bounds; each track uses",
             f"the p{int(cfg['aggregation']['quantile'] * 100)} of l, w, h over 'good' frames (detection not truncated, "
             f">= {cfg['aggregation']['min_points']} points, min range <= {cfg['aggregation']['max_range_m']} m). "
             f"With < {cfg['aggregation']['min_good_frames']} good frames all observed frames are used (confidence low); "
             f"with < {cfg['aggregation']['min_any_frames']} observed frames the track is Uncertain.", "",
             "## Rules (ordered; first match wins)", ""]
        L += [f"{i + 1}. `{classify.rule_text(r)}`" for i, r in enumerate(cfg["rules"])]
        L += ["", "Speed (`v`, median tracker speed, m/s) is used only for two-wheeler- and pedestrian-sized "
              "objects, as soft evidence to keep non-motorised road users (Bicycle, Pedestrian) separate "
              "(configs/site_gate5.yaml).", "", "Anything not matching (e.g. smaller than a two-wheeler) → Uncertain. 'Other' collects vehicle-",
              "sized objects outside all ranges (e.g. 3-wheeler autos, tractors, oddly-truncated boxes).", "",
              "## Observed distributions (moving confirmed tracks, aggregated dims in m)", "",
              "| quantile | l | w | h | good frames | median speed m/s |", "|---|---|---|---|---|---|"]
        for q, r in qs.iterrows():
            L.append(f"| {q:.2f} | {r.l_used:.2f} | {r.w_used:.2f} | {r.h_used:.2f} | {r.n_good:.0f} | "
                     f"{r.speed_med:.2f} |")
        L += ["", "## Result (moving confirmed tracks; counting uses crossing events, see 13_*)", "",
              "| group | category | tracks | high | medium | low |", "|---|---|---|---|---|---|"]
        for c in allcats:
            row = cc.loc[c] if c in cc.index else {}
            L.append(f"| {classify.group_of(c, cfg.get('groups'))} | {c} | {int(vc[c])} | {int(row.get('high', 0))} | {int(row.get('medium', 0))} | "
                     f"{int(row.get('low', 0))} |")
        L += ["", "Figures: `outputs/visualizations/12_dimension_distributions.png`, "
                  "`outputs/visualizations/12_size_rules_l_vs_h.png`.", "",
              "Limitations: bus vs truck and car vs SUV are separated by size thresholds only and overlap in",
              "reality; occlusion by nearer vehicles shortens boxes; no labelled ground truth exists, so no",
              "accuracy is claimed."]
        if cfg.get("notes"):
            L += ["", "## Threshold tuning notes", ""] + [f"* {n}" for n in cfg["notes"]]
        paths.out_path("outputs/reports/12_classification_rules.md").write_text("\n".join(L), encoding="utf-8")
        t.output("outputs/reports/12_classification_rules.md")
        n_obs_tracks = st.loc[st.det_id >= 0, "track_id"].nunique()
        t.check("every confirmed track with observations has a category",
                bool(res.category.notna().all()) and len(res) == n_obs_tracks,
                f"{len(res)} classified of {n_obs_tracks} confirmed tracks with observations")
        frac_unc = float((moving.category == "Uncertain").mean()) if len(moving) else 1.0
        t.check("Uncertain share among moving tracks <= 50%", frac_unc <= 0.5, f"{frac_unc:.1%}")
        t.stat("track_category_counts", {f"{k} ({classify.group_of(k, cfg.get('groups')).replace('_', '-')})": int(v)
                                         for k, v in vc.items()})
        if "agrees_with_hint" in res.columns:
            agr = float(res.loc[res.group_hint.notna(), "agrees_with_hint"].mean())
            log.info("agreement with A4 group_hint: %.1f%%", 100 * agr)
            t.event(f"Final group agrees with tracker group_hint for {agr:.0%} of tracks")


if __name__ == "__main__":
    main()
