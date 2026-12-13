"""Tests for the status/tracker system, run against a temporary status file."""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lidartg import status  # noqa: E402


@pytest.fixture
def tmp_status(tmp_path, monkeypatch):
    monkeypatch.setattr(status, "STATUS_FILE", tmp_path / "project_status.json")
    monkeypatch.setattr(status, "LOCK_FILE", tmp_path / "project_status.lock")
    monkeypatch.setattr(status, "ACTIVITY_LOG", tmp_path / "activity.jsonl")
    return tmp_path


def test_task_completes_and_records(tmp_status):
    with status.task("01_inspect_data.py", 1, "test") as t:
        t.check("ok check", True)
        assert status.read()["current"]["state"] == "RUNNING"
    d = status.read()
    p = d["phases"]["1"]
    # phase 1 needs 02_decompress.py too -> must NOT be completed yet
    assert p["status"] == status.IN_PROGRESS
    with status.task("02_decompress.py", 1, "test"):
        pass
    d = status.read()
    assert d["phases"]["1"]["status"] == status.COMPLETED
    assert d["current"] is None
    assert d["progress"]["completed_phases"] == 1
    assert any("Completed 02_decompress.py" in e["msg"] for e in d["events"])


def test_exception_marks_failed_with_suggestion(tmp_status):
    with pytest.raises(FileNotFoundError):
        with status.task("03_identify_sensor.py", 2, "test"):
            raise FileNotFoundError("missing input")
    d = status.read()
    assert d["phases"]["2"]["status"] == status.FAILED
    err = d["errors"][-1]
    assert "missing input" in err["error"] and "preceding" in err["suggestion"]
    assert d["overall_status"] == "BLOCKED"
    # a later successful run resolves the error but keeps it in history
    with status.task("03_identify_sensor.py", 2, "test"):
        pass
    d = status.read()
    assert d["phases"]["2"]["status"] == status.COMPLETED
    assert d["errors"][-1]["resolved"]


def test_failed_validation_never_completes(tmp_status):
    with status.task("03_identify_sensor.py", 2, "test") as t:
        t.check("bad", False, "detail")
    assert status.read()["phases"]["2"]["status"] == status.FAILED


def test_cannot_force_completed(tmp_status):
    with pytest.raises(ValueError):
        status.set_phase(3, status.COMPLETED)


def test_corrupt_file_recovers(tmp_status):
    status.STATUS_FILE.write_text("{not json", encoding="utf-8")
    d = status.read()
    assert d["overall_status"] == "IDLE"


def test_monitor_detects_dead_process(tmp_status):
    import monitor
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()

    def f(d):
        d["current"] = {"script": "04_decode_packets.py", "phase": 3, "pid": p.pid, "state": "RUNNING",
                        "heartbeat": status.now_iso(), "host": None}
    status.update(f)
    notes = monitor.check_liveness(status.read())
    d = status.read()
    assert notes and notes[0]["level"] == "error"
    assert d["phases"]["3"]["status"] == status.FAILED
    assert d["current"] is None


def test_partial_run_keeps_phase_in_progress(tmp_status):
    with status.task("04_decode_packets.py", 3, "test") as t:
        t.incomplete("sample only")
    p = status.read()["phases"]["3"]
    assert p["status"] == status.IN_PROGRESS and p["script_runs"]["04_decode_packets.py"]["state"] == "PARTIAL"
