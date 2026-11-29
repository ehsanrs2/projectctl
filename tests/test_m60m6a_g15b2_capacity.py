"""Opt-in G15-B2 capacity measurements on freshly generated synthetic bytes.

The default suite skips this matrix; a dedicated ordinary-user CI job runs
it and reports actual elapsed/CPU/RSS observations. No real input or source
producer, no network/VM, no public API or runtime threshold changes.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import m6a_g15b_detached_diagnostic as lab
from scripts import m6a_g4_stdin_preview as g4
from scripts.bdiag_detached_input_lab import RUN
from test_m60bdiag_detached_input_gate import _source, _SECRET

_OPT_IN = os.environ.get("PROJECTCTL_G15_B2_SYNTHETIC_CI") == "1"
pytestmark = pytest.mark.skipif(
    not _OPT_IN, reason="opt-in G15-B2 synthetic capacity job only",
)
_TIME = Path("/usr/bin/time")
_ARTIFACT_MAX = 2 * 1024 * 1024
_DB_MAX = 16 * 1024 * 1024


@pytest.fixture(autouse=True)
def require_supported_runtime():
    # An explicitly opted-in job must fail rather than report all skips.
    assert lab._supported(), "G15-B2 needs ordinary-user Linux/Python 3.12+"
    assert _TIME.is_file()


def _fixture_wire(tmp_path, *, events, near_capacity=False):
    root = _source(tmp_path)
    db_path = root / ".projectctl/state.sqlite"
    context = (root / ".projectctl/runs" / RUN / "context-manifest.json").read_bytes()
    with sqlite3.connect(db_path) as conn:
        assert conn.execute("PRAGMA journal_mode=DELETE").fetchone()[0] == "delete"
        conn.executemany(
            "INSERT INTO run_events(run_id,created_at,event_type,payload_json)"
            " VALUES(?,?,?,?)",
            [(RUN, "2026-10-19T08:01:00+00:00", "worker.secret_untrusted",
              '{"prompt":"PRIVATE_CAPACITY_FIXTURE"}')] * (events - 1),
        )
        if near_capacity:
            # Valid rollback SQLite, not appended garbage. Unqueried synthetic
            # padding increases actual DB size without inventing run evidence.
            conn.execute("CREATE TABLE capacity_padding(payload BLOB)")
            conn.execute("INSERT INTO capacity_padding VALUES(zeroblob(?))",
                         (15 * 1024 * 1024 + 512 * 1024,))
        conn.commit()
        assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert conn.execute("SELECT COUNT(*) FROM run_events").fetchone() == (events,)
    db = db_path.read_bytes()
    assert db[18:20] == b"\x01\x01"
    artifacts = {"context_manifest": context, "verification_manifest": None,
                 "evidence_manifest": None}
    if near_capacity:
        assert 15 * 1024 * 1024 <= len(db) <= _DB_MAX
        # Context stays valid JSON; two intentionally invalid optional
        # artifacts exercise max bytes without falsely claiming verification.
        artifacts["context_manifest"] = context.ljust(_ARTIFACT_MAX, b" ")
        artifacts["verification_manifest"] = b"{}".ljust(_ARTIFACT_MAX, b" ")
        artifacts["evidence_manifest"] = b"{}".ljust(_ARTIFACT_MAX, b" ")
    from scripts.bdiag_detached_input_lab import PROJECT
    doc = {
        "format": g4._INPUT_FORMAT,
        "project_id": PROJECT,
        "run_id": RUN,
        "db_b64": base64.b64encode(db).decode("ascii"),
        "artifacts_b64": {
            kind: None if value is None else base64.b64encode(value).decode("ascii")
            for kind, value in artifacts.items()
        },
    }
    sizes = {"db_bytes": len(db), "artifact_bytes": {
        kind: len(value) if value is not None else 0
        for kind, value in artifacts.items()
    }, "event_count": events}
    # Consumer gets only detached supplied bytes; synthetic source no longer
    # exists for ANY measured invocation or its G4 comparison.
    shutil.rmtree(root)
    return doc, sizes


def _wire(doc):
    return (json.dumps(doc, sort_keys=True, separators=(",", ":")) + "\n").encode()


def _invoke(raw, *, stats_path=None):
    cmd = [sys.executable, "-I", "-B", str(lab._SCRIPT), lab._ACK]
    if stats_path is not None:
        # GNU time reports max RSS of the timed process/tree as exposed by
        # wait accounting, NOT aggregate simultaneous supervisor+worker RSS.
        cmd = [str(_TIME), "-q", "-f", "%e %U %S %M",
               "-o", str(stats_path), *cmd]
    return subprocess.run(cmd, input=raw, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=40, check=False,
                          cwd="/", env={**os.environ, "LC_ALL": "C"})


@pytest.mark.parametrize("name,events,near_capacity", [
    ("small", 1, False),
    ("max_events", 512, False),
    ("near_combined_capacity", 512, True),
])
def test_capacity_matrix(tmp_path, name, events, near_capacity):
    doc, sizes = _fixture_wire(tmp_path, events=events, near_capacity=near_capacity)
    wire = _wire(doc)
    assert len(wire) <= lab._WIRE_MAX
    if near_capacity:
        assert len(wire) >= 28 * 1024 * 1024
    expected = g4.render_supplied_wire(wire)
    parsed = json.loads(expected)
    assert len(parsed["trace"]["events"]) == events
    assert parsed["trace"]["completeness"] == (
        "inconsistent" if near_capacity else "incomplete")
    assert parsed["trace"]["assessments"] == []
    assert parsed["source_origin"] == "UNATTESTED"
    assert parsed["source_capture_nonmutation"] == "UNPROVEN"
    assert _SECRET.encode() not in expected
    assert b"PRIVATE_CAPACITY_FIXTURE" not in expected
    for repeat in range(3):
        stats = tmp_path / "synthetic-time.txt"
        result = _invoke(wire, stats_path=stats)
        assert result.returncode == 0, result.stderr
        assert result.stderr == b""
        assert result.stdout == expected
        elapsed, user, system, rss = stats.read_text().split()
        report = {"case": name, "repeat": repeat + 1, **sizes,
                  "wire_bytes": len(wire), "output_bytes": len(expected),
                  "output_sha256": hashlib.sha256(expected).hexdigest(),
                  "elapsed_s": float(elapsed), "cpu_user_s": float(user),
                  "cpu_system_s": float(system), "max_rss_kib": int(rss)}
        assert report["max_rss_kib"] > 0
        assert all(report[k] >= 0 for k in ("elapsed_s", "cpu_user_s", "cpu_system_s"))
        print("G15_B2_MEASUREMENT " + json.dumps(report, sort_keys=True))
    # No fragile relative speed threshold on hosted CI. Success itself
    # requires surviving the unchanged worker/parent resource limits.


@pytest.mark.parametrize("case", ["event_overflow", "artifact_overflow",
                                  "db_overflow", "wire_overflow"])
def test_one_over_hard_input_bound_refused(tmp_path, case):
    doc, _ = _fixture_wire(tmp_path, events=513 if case == "event_overflow" else 1)
    if case == "artifact_overflow":
        doc["artifacts_b64"]["context_manifest"] = base64.b64encode(
            b" " * (_ARTIFACT_MAX + 1)).decode()
    if case == "db_overflow":
        doc["db_b64"] = base64.b64encode(b"x" * (_DB_MAX + 1)).decode()
    if case == "wire_overflow":
        wire = b" " * (lab._WIRE_MAX + 1)
        expected = b"G15_INPUT_TOO_LARGE\n"
    else:
        wire = _wire(doc)
        expected = b"G15_INPUT_REFUSED\n"
    result = _invoke(wire)
    assert result.returncode == 2 and result.stdout == b""
    assert result.stderr == expected
    print("G15_B2_BOUND_REFUSED " + case)


def test_real_supervisor_timeout_on_synthetic_sleeping_child(tmp_path, monkeypatch):
    # A disposable stand-in worker, no actual SQLite/input or privileged
    # access. Exercise the real subprocess timeout/cleanup, not a mock.
    script = tmp_path / "sleep_worker.py"
    script.write_text("import time\ndef _worker():\n    time.sleep(60)\n    return 0\n")
    monkeypatch.setattr(lab, "_SCRIPT", script)
    monkeypatch.setattr(lab, "_WORKER_SECONDS", 0.5)
    with pytest.raises(lab.Refused, match="^G15_WORKER_TIMEOUT$"):
        lab._run_worker(b"{}")
    print("G15_B2_REAL_WORKER_TIMEOUT_REFUSED")


def test_actual_kernel_cpu_limit_terminates_synthetic_spin():
    # Use the same limit application with a reduced one-second test cap;
    # neither production code nor host-wide limits are changed.
    code = """
import runpy, sys
apply = runpy.run_path(sys.argv[1])["_apply_limits"]
apply.__globals__["_CPU_SECONDS"] = 1
apply()
while True:
    pass
"""
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-c", code, str(lab._SCRIPT)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10,
    )
    assert result.returncode in (-signal.SIGKILL, -signal.SIGXCPU)
    assert result.stdout == b""
    print("G15_B2_KERNEL_CPU_LIMIT_TERMINATED")
