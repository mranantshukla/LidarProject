"""Project-root-relative path handling.

Every script resolves paths relative to the project root (the directory that
contains this package), never the terminal's working directory. All outputs are
checked to lie inside the project root before being written.
"""
from __future__ import annotations

import logging
from pathlib import Path

PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent
WORKSPACE_ROOT: Path = PROJECT_ROOT.parent

DATA = PROJECT_ROOT / "data"
RAW = DATA / "raw"
EXTRACTED = DATA / "extracted"
POINTCLOUDS = DATA / "pointclouds"
PROCESSED = DATA / "processed"
OUTPUTS = PROJECT_ROOT / "outputs"
VIS = OUTPUTS / "visualizations"
DET = OUTPUTS / "detections"
TRK = OUTPUTS / "tracking"
ANA = OUTPUTS / "traffic_analytics"
REP = OUTPUTS / "reports"
CONFIGS = PROJECT_ROOT / "configs"
LOGS = PROJECT_ROOT / "logs"

log = logging.getLogger("lidartg.paths")


class PathOutsideProject(RuntimeError):
    pass


def resolve(rel: str | Path) -> Path:
    """Resolve a path given relative to the project root."""
    p = Path(rel)
    return (p if p.is_absolute() else PROJECT_ROOT / p).resolve()


def inside_project(p: Path) -> bool:
    try:
        Path(p).resolve().relative_to(PROJECT_ROOT)
        return True
    except ValueError:
        return False


def out_path(rel: str | Path, overwrite: bool = True) -> Path:
    """Return an output path inside the project, creating parent dirs.

    Raises if the path escapes the project root. If the file exists and
    ``overwrite`` is False, raises FileExistsError; if True, logs that a
    previously generated file is being replaced (outputs are regenerable).
    """
    p = resolve(rel)
    if not inside_project(p):
        raise PathOutsideProject(f"Refusing to write outside project root: {p}")
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        if not overwrite:
            raise FileExistsError(p)
        log.debug("replacing generated file %s", p.relative_to(PROJECT_ROOT))
    return p


def input_pcap(cfg_path: str) -> Path:
    """Resolve the raw pcap (read-only input; may live in the workspace root)."""
    p = resolve(cfg_path)
    try:
        p.relative_to(WORKSPACE_ROOT)
    except ValueError as e:
        raise PathOutsideProject(f"Input outside workspace: {p}") from e
    if not p.exists():
        raise FileNotFoundError(p)
    return p


def announce(paths: list[Path] | None = None) -> None:
    """Print the project root and verify output dirs resolve inside it."""
    print(f"[lidartg] project root: {PROJECT_ROOT}")
    for d in (paths or [DATA, OUTPUTS, LOGS]):
        d = Path(d).resolve()
        if not inside_project(d):
            raise PathOutsideProject(d)
        d.mkdir(parents=True, exist_ok=True)
