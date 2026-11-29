"""G17 preparation tests: only synthetic data and synthetic scope.

The reference is independently specified from the test producer's known
fixture facts, never derived from diagnostic output. No actual-data mode
executed by CI.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from scripts import m6a_g17_local_acceptance as pilot
from projectctl.trace import _g16_supervisor as sup
from test_m60m6a_g4_stdin_preview import _document
from test_m60m6a_g16_installed_diagnostic import _v1, _reference

_ROOT = Path(__file__).resolve().parents[1]
_SCRIPT = _ROOT / "scripts/m6a_g17_local_acceptance.py"


@pytest.fixture
def case(tmp_path):
    doc = _document(tmp_path)
    wire = _v1(doc)
    # Independent known fixture facts: _source() inserted one event at
    # 08:00 UTC, unrecognized event type, valid Context and no other leaves.
    ref = {
        "format": "projectctl.g17-private-reference-v1",
        "scope": "SYNTHETIC_ONLY",
        "g16_base": pilot._BASE,
        "wire_sha256": hashlib.sha256(wire).hexdigest(),
        "expected": {
            "project_id": doc["project_id"],
            "run_id": doc["run_id"],
            "observed_run_status": "planned",
            "events": [{"sequence": 1, "occurred_at": "2026-10-19T08:00:00Z",
                        "category": "unclassified"}],
            "artifact_states": {"context_manifest": "present",
                                "verification_manifest": "missing",
                                "evidence_manifest": "missing"},
            "completeness": "incomplete",
        },
    }
    shutil.rmtree(tmp_path / "synthetic-source")
    return wire, ref, doc


def _raw(ref):
    return json.dumps(ref, sort_keys=True).encode()


def test_reference_scope_not_interchangeable(case):
    _, ref, _ = case
    assert pilot._parse_reference(_raw(ref), "SYNTHETIC_ONLY") == ref
    with pytest.raises(pilot.Stop, match="^G17_REFERENCE_REFUSED$"):
        pilot._parse_reference(_raw(ref), "OWNER_APPROVED_LOCAL_DETACHED_PILOT")


@pytest.mark.parametrize("bad", ["duplicate", "extra", "wrong_base", "wrong_pin",
                                 "wrong_completeness", "bad_event", "bad_state"])
def test_reference_contract_fails_closed(case, bad):
    _, ref, _ = case
    if bad == "duplicate":
        raw = _raw(ref).replace(b'"format":', b'"format":"duplicate","format":', 1)
    else:
        if bad == "extra":
            ref["private"] = "PRIVATE"
        elif bad == "wrong_base":
            ref["g16_base"] = "other"
        elif bad == "wrong_pin":
            ref["wire_sha256"] = "NOT-A-DIGEST"
        elif bad == "wrong_completeness":
            ref["expected"]["completeness"] = "complete"
        elif bad == "bad_event":
            ref["expected"]["events"][0]["sequence"] = True
        else:
            ref["expected"]["artifact_states"]["context_manifest"] = "verified"
        raw = _raw(ref)
    with pytest.raises(pilot.Stop, match="^G17_REFERENCE_REFUSED$"):
        pilot._parse_reference(raw, "SYNTHETIC_ONLY")


def test_pin_mismatch_prevents_invocation(case):
    wire, ref, _ = case
    def forbidden(_):
        pytest.fail("worker must not run with a mismatched input pin")
    with pytest.raises(pilot.Stop, match="^G17_WIRE_PIN_MISMATCH$"):
        pilot._accept(wire + b" ", ref, sup._validate_output, invoke=forbidden)


def test_two_fresh_equal_outputs_and_expected_observation(case):
    wire, ref, doc = case
    output = _reference(doc)
    calls = []
    def invoke(raw):
        calls.append(raw)
        return output
    assert pilot._accept(wire, ref, sup._validate_output, invoke=invoke) is None
    assert calls == [wire, wire]


def test_expected_mismatch_stops_after_first(case):
    wire, ref, doc = case
    ref["expected"]["observed_run_status"] = "failed"
    calls = []
    def invoke(raw):
        calls.append(raw)
        return _reference(doc)
    with pytest.raises(pilot.Stop, match="^G17_EXPECTED_OBSERVATIONS_MISMATCH$"):
        pilot._accept(wire, ref, sup._validate_output, invoke=invoke)
    assert calls == [wire]


def test_repeat_mismatch_refused(case):
    wire, ref, doc = case
    first = _reference(doc)
    changed = json.loads(first)
    changed["trace"]["project_id"] = "another-synthetic"
    second = (json.dumps(changed, sort_keys=True, ensure_ascii=False,
                         separators=(",", ":")) + "\n").encode()
    answers = iter([first, second])
    with pytest.raises(pilot.Stop, match="^G17_REPEAT_MISMATCH$"):
        pilot._accept(wire, ref, sup._validate_output, invoke=lambda _: next(answers))


def test_output_contract_refusal_does_not_repeat(case):
    wire, ref, _ = case
    calls = []
    def invoke(raw):
        calls.append(raw)
        return b'{"PRIVATE":"raw"}'
    with pytest.raises(pilot.Stop, match="^G17_OUTPUT_CONTRACT_REFUSED$"):
        pilot._accept(wire, ref, sup._validate_output, invoke=invoke)
    assert calls == [wire]


@pytest.mark.parametrize("mode", [0o600, 0o644])
def test_private_reference_fd_permissions(tmp_path, case, mode):
    _, ref, _ = case
    path = tmp_path / "reference.json"
    path.write_bytes(_raw(ref))
    path.chmod(mode)
    fd = os.open(path, os.O_RDONLY)
    try:
        if mode == 0o600:
            assert pilot._read_reference(fd, "SYNTHETIC_ONLY") == ref
        else:
            with pytest.raises(pilot.Stop, match="^G17_REFERENCE_REFUSED$"):
                pilot._read_reference(fd, "SYNTHETIC_ONLY")
    finally:
        os.close(fd)


def test_installed_wheel_synthetic_only_runner(tmp_path, case):
    python = os.environ.get("PROJECTCTL_G16_WHEEL_PYTHON")
    if not python:
        pytest.skip("dedicated clean-wheel acceptance only")
    wire, ref, _ = case
    ref_file = tmp_path / "reference.json"
    ref_file.write_bytes(_raw(ref))
    ref_file.chmod(0o600)
    fd = os.open(ref_file, os.O_RDONLY)
    try:
        result = subprocess.run(
            [python, "-I", "-B", str(_SCRIPT), "--synthetic-only",
             f"--reference-fd={fd}"],
            pass_fds=(fd,), input=wire, capture_output=True,
            cwd=tmp_path, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8"},
            timeout=90, check=False,
        )
    finally:
        os.close(fd)
    assert result.returncode == 0, result.stderr
    assert result.stdout == b"G17_SYNTHETIC_TECHNICAL_PASS\n"
    assert result.stderr == b""
    print("G17_SYNTHETIC_TECHNICAL_PASS")
