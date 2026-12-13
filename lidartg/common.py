"""Config loading, logging and JSON helpers."""
from __future__ import annotations

import json
import logging
import sys
import time
from pathlib import Path

import numpy as np
import yaml

from . import paths


def load_config(name: str) -> dict:
    p = paths.CONFIGS / (name if name.endswith(".yaml") else name + ".yaml")
    with open(p, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def setup_logging(script: str) -> logging.Logger:
    paths.announce()
    logf = paths.out_path(paths.LOGS / f"{script}.log")
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(logging.INFO)
    fh = logging.FileHandler(logf, mode="w", encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    root.addHandler(fh)
    root.addHandler(sh)
    lg = logging.getLogger(script)
    lg.info("log file: %s", logf)
    return lg


class _Enc(json.JSONEncoder):
    def default(self, o):
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return None if not np.isfinite(o) else float(o)
        if isinstance(o, np.ndarray):
            return o.tolist()
        if isinstance(o, Path):
            return str(o)
        return super().default(o)


def save_json(obj, rel) -> Path:
    p = paths.out_path(rel)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, cls=_Enc)
    return p


def load_json(rel):
    with open(paths.resolve(rel), "r", encoding="utf-8") as f:
        return json.load(f)


class Timer:
    def __init__(self, log, what):
        self.log, self.what = log, what

    def __enter__(self):
        self.t = time.time()
        return self

    def __exit__(self, *a):
        self.log.info("%s took %.1f s", self.what, time.time() - self.t)
