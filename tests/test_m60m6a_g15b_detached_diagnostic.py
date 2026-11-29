"""G15-B1 synthetic-only supervisor/worker boundary tests.

No real source, network, VM or provider access. Tests do not install or
register a public command. Resource tests execute only isolated children.
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import sys

import pytest

from scripts import m6a_g15b_detached_diagnostic as lab
from scripts import m6a_g4_stdin_preview as g4
from test_m60m6a_g4_stdin_preview import _document, _wire
from test_m60m6a_g2_private_byte_diagnostic import _SECRET

pytestmark = pytest.mark.skipif(not lab._supported(),
                               reason="G15 B1 ordinary-user Linux/Python 3.12+ required")


def _invoke(raw, *args, cwd=None, env=None):
    return subprocess.run(
        [sys.executable, "-I", "-B", str(lab._SCRIPT), *args],
        input=raw, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        cwd=cwd, env=env, timeout=25, check=False,
    )


def test_detached_consumer_exact_g4_after_fixture_source_deleted(tmp_path):
    doc = _document(tmp_path)
    raw = _wire(doc)
    expected = g4.render_supplied_wire(raw)
    shutil.rmtree(tmp_path / "synthetic-source")
    # The worker must not be importable via caller-controlled cwd/PYTHONPATH.
    (tmp_path / "scripts.py").write_text("raise RuntimeError('wrong import')")
    env = dict(os.environ, PYTHONPATH=str(tmp_path))
    result = _invoke(raw, lab._ACK, cwd=tmp_path, env=env)
    assert result.returncode == 0, result.stderr
    assert result.stderr == b""
    assert result.stdout == expected
    assert _invoke(raw, lab._ACK).stdout == expected
    assert _SECRET.encode() not in result.stdout
    assert b"payload_json" not in result.stdout


@pytest.mark.parametrize("args", [(), ("--help",), (lab._ACK, "--project", "/tmp/input"),
                                  (lab._ACK, "--output", "/tmp/output")])
def test_ack_and_no_path_or_destination_options(args):
    result = _invoke(b"{}", *args)
    assert result.returncode == 2 and result.stdout == b""
    assert result.stderr == b"G15_ACK_REQUIRED_OR_UNSUPPORTED_INVOCATION\n"


@pytest.mark.parametrize("raw", [b"", b"{", b'{"a":1,"a":2}', b'{"private":"TOKEN"}'])
def test_bad_input_no_raw_diagnostic_output(raw):
    result = _invoke(raw, lab._ACK)
    assert result.returncode == 2 and result.stdout == b""
    assert result.stderr == b"G15_INPUT_REFUSED\n"


def test_wal_refused_not_normalized(tmp_path):
    doc = _document(tmp_path)
    db = bytearray(base64.b64decode(doc["db_b64"]))
    db[18:20] = b"\x02\x02"
    doc["db_b64"] = base64.b64encode(db).decode("ascii")
    result = _invoke(_wire(doc), lab._ACK)
    assert result.returncode == 2 and result.stdout == b""
    assert result.stderr == b"G15_INPUT_REFUSED\n"


def test_inconsistent_historical_context_remains_inconsistent(tmp_path):
    doc = _document(tmp_path)
    doc["artifacts_b64"]["context_manifest"] = base64.b64encode(b"{}").decode()
    raw = _wire(doc)
    result = _invoke(raw, lab._ACK)
    assert result.returncode == 0, result.stderr
    assert result.stdout == g4.render_supplied_wire(raw)
    out = json.loads(result.stdout)
    assert out["trace"]["completeness"] == "inconsistent"
    assert out["trace"]["assessments"] == []


def test_regular_file_stdin_refused(tmp_path):
    # The supervisor only accepts a pipe; it does not open the path itself.
    supplied = tmp_path / "already-detached-wire"
    supplied.write_bytes(b"{}")
    with supplied.open("rb") as stream:
        result = subprocess.run(
            [sys.executable, "-I", "-B", str(lab._SCRIPT), lab._ACK],
            stdin=stream, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=10,
        )
    assert result.returncode == 2 and result.stdout == b""
    assert result.stderr == b"G15_PIPE_REQUIRED\n"


def test_input_pipe_deadline_without_eof():
    read, write = os.pipe()
    try:
        os.write(write, b"{")
        with pytest.raises(lab.Refused, match="G15_INPUT_TIMEOUT"):
            lab._read_wire(read, timeout=0.05)
    finally:
        os.close(read)
        os.close(write)


def test_input_byte_bound_before_worker(monkeypatch):
    monkeypatch.setattr(lab, "_WIRE_MAX", 8)
    read, write = os.pipe()
    try:
        os.write(write, b"x" * 9)
        os.close(write)
        write = None
        with pytest.raises(lab.Refused, match="G15_INPUT_TOO_LARGE"):
            lab._read_wire(read)
    finally:
        os.close(read)
        if write is not None:
            os.close(write)


def test_worker_timeout_is_fixed_refusal(monkeypatch):
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(["private-child"], 1, output=b"PRIVATE")
    monkeypatch.setattr(lab.subprocess, "run", timeout)
    with pytest.raises(lab.Refused, match="^G15_WORKER_TIMEOUT$"):
        lab._run_worker(b"{}")


@pytest.mark.parametrize("change", [
    {"source_origin": "VERIFIED"},
    {"authorizes_export_cli": 0},
    {"authorizes_retry": True},
    {"source_capture_nonmutation": "PROVEN"},
    {"trace": {"completeness": "complete", "assessments": []}},
    {"trace": {"completeness": "incomplete", "assessments": [{}]}},
])
def test_supervisor_rejects_authority_promotion(tmp_path, change):
    result = json.loads(g4.render_supplied_wire(_wire(_document(tmp_path))))
    result.update(change)
    raw = (json.dumps(result, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")) + "\n").encode()
    with pytest.raises(lab.Refused, match="G15_WORKER_OUTPUT_REFUSED"):
        lab._validate_output(raw)


def test_worker_hard_limits_and_python_audit_controls(tmp_path):
    # Actual resource.getrlimit and Python audit events, not native isolation.
    code = """
import os, resource, runpy, socket, sqlite3, sys
lab = runpy.run_path(sys.argv[1])
lab["_apply_limits"]()
for r, cap in ((resource.RLIMIT_AS, 512*1024*1024),
               (resource.RLIMIT_CPU, 5),
               (resource.RLIMIT_FSIZE, 288*1024),
               (resource.RLIMIT_CORE, 0), (resource.RLIMIT_NOFILE, 64)):
    soft, hard = resource.getrlimit(r)
    assert 0 <= soft == hard <= cap
sys.addaudithook(lab["_audit"])
for fn in (lambda: socket.socket(), lambda: sqlite3.connect(sys.argv[2]),
           lambda: open(sys.argv[2], "wb")):
    try:
        fn()
    except PermissionError:
        pass
    else:
        raise AssertionError("audit denial missing")
assert sqlite3.connect(":memory:").execute("select 1").fetchone() == (1,)
print("LIMITS_AND_AUDIT_OK")
"""
    sentinel = tmp_path / "must-not-create"
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-c", code, str(lab._SCRIPT), str(sentinel)],
        capture_output=True, timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == b"LIMITS_AND_AUDIT_OK\n"
    assert not sentinel.exists()


def test_ram_output_file_has_kernel_size_limit():
    fd = os.memfd_create("g15-test", os.MFD_CLOEXEC)
    try:
        code = """
import os, runpy, sys
runpy.run_path(sys.argv[1])["_apply_limits"]()
os.write(1, b"x" * (288*1024+1))
os.write(1, b"x")
"""
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-c", code, str(lab._SCRIPT)],
            stdout=fd, stderr=subprocess.DEVNULL, timeout=10,
        )
        assert result.returncode != 0
        assert os.fstat(fd).st_size <= lab._OUTPUT_MAX
    finally:
        os.close(fd)
