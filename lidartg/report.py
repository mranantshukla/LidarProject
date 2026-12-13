"""Report helpers (agent A7): missing-tolerant loading, Markdown tables, Markdown -> HTML with
embedded images, manual-vs-automatic crossing comparison."""
from __future__ import annotations

import base64
import json
import math
import mimetypes
import re
from pathlib import Path

import numpy as np
import pandas as pd

from . import paths

NA = "not available"
GROUPS = ("motor_vehicle", "non_motorized", "unknown")


def site_cfg() -> dict:
    try:
        from .common import load_config
        return load_config("site_gate5")
    except Exception:
        return {}


def group_of(category, cfg=None) -> str:
    """Road-user group of a category name using configs/site_gate5.yaml (unknown if unmapped)."""
    cfg = cfg if cfg is not None else site_cfg()
    for g, cats in (cfg.get("road_user_groups") or {}).items():
        if str(category) in [str(c) for c in cats]:
            return g
    return "unknown"


def direction_label(d, rm) -> str:
    """'Direction A (exit, confirmed)' / 'Direction A (entry/exit mapping unconfirmed)'."""
    ee = (rm or {}).get("entry_exit") or {}
    st = ee.get("status", "unconfirmed")
    role = None
    if ee.get("entry_direction") == d:
        role = "entry"
    elif ee.get("exit_direction") == d:
        role = "exit"
    if role:
        return f"Direction {d} ({role}, {st})"
    return f"Direction {d} (entry/exit mapping {st})"


# ------------------------------------------------------------- loading
class Missing:
    """Placeholder for a missing upstream input; renders as 'not available (<reason>)'."""

    def __init__(self, reason: str):
        self.reason = reason

    def __bool__(self):
        return False

    def __str__(self):
        return f"{NA} ({self.reason})"


def load(rel, kind=None):
    """Load JSON/CSV/text relative to the project root, or return Missing(reason)."""
    p = paths.resolve(rel)
    if not p.exists():
        return Missing(f"`{rel}` does not exist (upstream step not run or not finished)")
    try:
        k = kind or p.suffix.lower().lstrip(".")
        if k == "json":
            return json.loads(p.read_text(encoding="utf-8"))
        if k == "csv":
            if p.stat().st_size == 0:
                return Missing(f"`{rel}` is empty")
            return pd.read_csv(p)
        return p.read_text(encoding="utf-8")
    except Exception as e:
        return Missing(f"`{rel}` could not be parsed: {type(e).__name__}: {e}")


def get(d, *keys, default=None):
    """Nested dict lookup tolerant of Missing / absent keys."""
    for k in keys:
        if not isinstance(d, dict) or k not in d:
            return default
        d = d[k]
    return d


def fmt(v, nd=2, unit=""):
    if isinstance(v, Missing):
        return str(v)
    if v is None:
        return NA
    if isinstance(v, (bool, np.bool_)):
        return "yes" if v else "no"
    if isinstance(v, (int, np.integer)):
        return f"{int(v):,}{unit}"
    if isinstance(v, (float, np.floating)):
        if not math.isfinite(v):
            return NA
        if v != 0 and abs(v) < 10 ** -nd:
            return f"{v:.3g}{unit}"
        return f"{v:,.{nd}f}{unit}"
    return f"{v}{unit}"


def md_table(rows: list[dict] | pd.DataFrame, cols: list[str] | None = None, nd=2) -> str:
    if isinstance(rows, pd.DataFrame):
        rows = rows.to_dict("records")
    if not rows:
        return f"_{NA}: no rows_\n"
    cols = cols or list(rows[0].keys())
    out = ["| " + " | ".join(str(c) for c in cols) + " |", "|" + "---|" * len(cols)]
    for r in rows:
        out.append("| " + " | ".join(fmt(r.get(c), nd).replace("|", "/") for c in cols) + " |")
    return "\n".join(out) + "\n"


def kv_table(d: dict, nd=2, key="item", val="value") -> str:
    return md_table([{key: k, val: v} for k, v in d.items()], [key, val], nd)


# --------------------------------------------------------- markdown -> html
CSS = """body{font-family:Segoe UI,Arial,sans-serif;max-width:1100px;margin:2em auto;line-height:1.5;color:#222;padding:0 1em}
table{border-collapse:collapse;margin:.6em 0;font-size:.92em}th,td{border:1px solid #ccc;padding:3px 8px}
th{background:#f0f0f0}img{max-width:100%;border:1px solid #ddd;margin:.4em 0}code{background:#f4f4f4;padding:0 3px}
pre{background:#f6f6f6;padding:.6em;overflow-x:auto}h1,h2,h3{color:#123}blockquote{color:#555;border-left:4px solid #ccc;margin-left:0;padding-left:1em}"""


def md_to_html(md: str, base_dir: Path, title="Report") -> str:
    """Markdown -> standalone HTML; local images are embedded as base64 data URIs."""
    import markdown
    body = markdown.markdown(md, extensions=["tables", "fenced_code", "toc"])

    def emb(m):
        src = m.group(2)
        if src.startswith(("http:", "https:", "data:")):
            return m.group(0)
        p = (Path(base_dir) / src).resolve()
        if not p.exists():
            return m.group(0)
        mime = mimetypes.guess_type(p.name)[0] or "image/png"
        return f'{m.group(1)}data:{mime};base64,{base64.b64encode(p.read_bytes()).decode()}"'
    body = re.sub(r'(<img[^>]*?src=")([^"]+)"', emb, body)
    return f"<!DOCTYPE html>\n<html><head><meta charset='utf-8'><title>{title}</title><style>{CSS}</style></head>" \
           f"<body>\n{body}\n</body></html>\n"


# --------------------------------------------------- manual verification
def match_crossings(manual_t, auto_t, tol=1.5):
    """Greedy one-to-one matching of crossing times (s) within +/- tol.
    Returns (matched pairs [(i_manual, j_auto)], unmatched manual idx, unmatched auto idx)."""
    manual_t = np.asarray(manual_t, float)
    auto_t = np.asarray(auto_t, float)
    cand = sorted((abs(a - m), i, j) for i, m in enumerate(manual_t) for j, a in enumerate(auto_t) if abs(a - m) <= tol)
    used_m, used_a, pairs = set(), set(), []
    for _, i, j in cand:
        if i not in used_m and j not in used_a:
            used_m.add(i)
            used_a.add(j)
            pairs.append((i, j))
    return sorted(pairs), [i for i in range(len(manual_t)) if i not in used_m], \
        [j for j in range(len(auto_t)) if j not in used_a]


def compare_interval(manual: dict, auto_df: pd.DataFrame, tcol="t_cross", tol=1.5, t0=0.0) -> dict:
    """Compare one manually counted interval with automated crossing events.
    manual = {"t_start_s", "t_end_s", "manual_counts": {dir: n}, "crossings": [{"t_s", "direction", "certain"}]}
    (times relative to capture start; t0 = sensor_ts of capture start for the automated times)."""
    a, b = manual["t_start_s"], manual["t_end_s"]
    rel = auto_df[tcol].to_numpy(float) - t0 if len(auto_df) else np.zeros(0)
    sel = auto_df[(rel >= a) & (rel < b)] if len(auto_df) else auto_df
    res = {"interval": manual.get("id"), "t_start_s": a, "t_end_s": b, "per_direction": {}}
    for d in ("A", "B"):
        man = [c for c in manual.get("crossings", []) if str(c.get("direction")) == d]
        aut = sel[sel["direction"].astype(str) == d]
        at = aut[tcol].to_numpy(float) - t0
        mt = [c["t_s"] for c in man]
        pairs, um, ua = match_crossings(mt, at, tol)
        n_man = manual.get("manual_counts", {}).get(d, len(man))
        by_group = {}
        agc = next((c for c in ("road_user_group", "group") if c in aut), None)
        for g in GROUPS:
            by_group[g] = {"manual": sum(1 for c in man if c.get("group") == g),
                           "automatic": int((aut[agc].astype(str) == g).sum()) if agc else None}
        agree = None
        if agc and pairs:
            ag = aut[agc].astype(str).to_numpy()
            ok = [man[i].get("group") == ag[j] for i, j in pairs if man[i].get("group") in GROUPS]
            agree = {"n_compared": len(ok), "same_group": int(sum(ok))}
        res["per_direction"][d] = {
            "manual": n_man, "manual_uncertain": sum(1 for c in man if not c.get("certain", True)),
            "automatic": int(len(aut)), "matched": len(pairs),
            "missed_by_auto": [round(mt[i], 1) for i in um],
            "extra_in_auto": [round(float(at[j]), 1) for j in ua],
            "abs_count_error": abs(int(len(aut)) - int(n_man)),
            "by_group": by_group, "matched_group_agreement": agree,
        }
    return res


def summarize_comparison(rows: list[dict]) -> dict:
    tot = {"manual": 0, "automatic": 0, "matched": 0, "abs_count_error": 0}
    for r in rows:
        for d in r["per_direction"].values():
            for k in tot:
                tot[k] += d[k]
    out = dict(tot)
    out["manual_uncertain"] = sum(d["manual_uncertain"] for r in rows for d in r["per_direction"].values())
    out["manual_range_note"] = (f"manual count {tot['manual']} includes {out['manual_uncertain']} uncertain crossings; "
                                f"plausible manual range {tot['manual'] - out['manual_uncertain']}-{tot['manual']}")
    bg = {g: {"manual": 0, "automatic": 0} for g in GROUPS}
    has_auto = False
    for r in rows:
        for d in r["per_direction"].values():
            for g, v in (d.get("by_group") or {}).items():
                bg[g]["manual"] += v["manual"]
                if v["automatic"] is not None:
                    bg[g]["automatic"] += v["automatic"]
                    has_auto = True
    if not has_auto:
        for g in bg:
            bg[g]["automatic"] = None
    out["by_group"] = bg
    if tot["manual"]:
        out["count_accuracy_pct"] = 100.0 * (1 - abs(tot["automatic"] - tot["manual"]) / tot["manual"])
        out["event_match_rate_manual_pct"] = 100.0 * tot["matched"] / tot["manual"]
    if tot["automatic"]:
        out["auto_events_confirmed_pct"] = 100.0 * tot["matched"] / tot["automatic"]
    out["scope"] = "ONLY the manually verified intervals; not a dataset-wide accuracy"
    return out


# ---------------------------------------------------------- agent reports
def agent_reports() -> list[dict]:
    d = paths.PROJECT_ROOT / "agents" / "agent_reports"
    out = []
    for p in sorted(d.glob("*.md")):
        txt = p.read_text(encoding="utf-8", errors="replace")
        out.append({"file": p.relative_to(paths.PROJECT_ROOT).as_posix(), "text": txt})
    return out


def obj_to_md(o, nd=2) -> str:
    """Generic rendering of JSON-ish objects as Markdown tables."""
    if isinstance(o, Missing):
        return f"**{o}**\n"
    if isinstance(o, pd.DataFrame):
        return md_table(o, nd=nd)
    if isinstance(o, list):
        if o and all(isinstance(x, dict) for x in o):
            cols = []
            for x in o:
                cols += [k for k in x if k not in cols and not isinstance(x[k], (dict, list))]
            return md_table(o, cols, nd)
        return ", ".join(fmt(x, nd) for x in o) + "\n"
    if isinstance(o, dict):
        if o and all(isinstance(v, dict) for v in o.values()) and \
                all(not isinstance(x, (dict, list)) for v in o.values() for x in v.values()):
            cols = []
            for v in o.values():
                cols += [k for k in v if k not in cols]
            return md_table([{"": k, **v} for k, v in o.items()], [""] + cols, nd)
        flat = {}

        def rec(pre, x):
            if isinstance(x, dict):
                for k, v in x.items():
                    rec(f"{pre}.{k}" if pre else str(k), v)
            elif isinstance(x, list) and len(x) > 12:
                flat[pre] = f"[{len(x)} items]"
            else:
                flat[pre] = x if not isinstance(x, list) else ", ".join(fmt(v, nd) for v in x)
        rec("", o)
        return kv_table(flat, nd)
    return fmt(o, nd) + "\n"
