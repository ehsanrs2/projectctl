"""G16 candidate acceptance against frozen G4/G15 synthetic reference.

The dedicated workflow installs a wheel into a separate venv. The fixture
producer stays in tests, never in the installed command. No real inputs.
"""
from __future__ import annotations

import ast
import base64
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from projectctl.trace import _g16_supervisor as candidate
from projectctl.trace import _g16_wire as wire_v1
from scripts import m6a_g4_stdin_preview as g4
from test_m60m6a_g4_stdin_preview import _document, _wire
from test_m60m6a_g15b2_capacity import _fixture_wire
from test_m60m6a_g2_private_byte_diagnostic import _SECRET

_ROOT = Path(__file__).resolve().parents[1]
_WHEEL_PYTHON = os.environ.get("PROJECTCTL_G16_WHEEL_PYTHON")
_IN = "projectctl.detached-diagnostic-input-v1"
_OUT = "projectctl.detached-diagnostic-output-v1"
_ACK = "--ack-detached-local-correlatable"


def _v1(doc):
    return _wire(dict(doc, format=_IN))


def _reference(doc):
    old = json.loads(g4.render_supplied_wire(_wire(doc)))
    del old["private_format"]
    del old["preview_status"]
    old["diagnostic_format"] = _OUT
    old["diagnostic_status"] = "G16_RESTRICTED_LOCAL_CANDIDATE"
    old["output_destination"] = "EXPLICIT_OPT_IN_STDOUT_RESTRICTED_LOCAL"
    return (json.dumps(old, sort_keys=True, ensure_ascii=False,
                       separators=(",", ":"), allow_nan=False) + "\n").encode()


@pytest.mark.parametrize("old,new", [
    ("m6a_g2_private_byte_diagnostic", "_g16_bytes"),
    ("m6a_g3_private_envelope", "_g16_envelope"),
])
def test_frozen_engine_port_matches_research_reference(old, new):
    # Prevent silent drift in the two frozen core ports. Ignore only module
    # docstring and the explicit import relocation; compare parsed AST.
    original = (_ROOT / "scripts" / (old + ".py")).read_text()
    original = original.replace(
        "from scripts.m6a_g2_private_byte_diagnostic import",
        "from projectctl.trace._g16_bytes import",
    )
    installed = (_ROOT / "projectctl/trace" / (new + ".py")).read_text()
    a, b = ast.parse(original), ast.parse(installed)
    del a.body[0]
    del b.body[0]
    assert ast.dump(a) == ast.dump(b)


@pytest.mark.parametrize("kind", ["valid", "missing", "invalid", "unsupported"])
def test_versioned_projection_exact_trace_and_conservative_labels(tmp_path, kind):
    doc = _document(tmp_path)
    if kind == "missing":
        doc["artifacts_b64"]["context_manifest"] = None
    if kind == "invalid":
        doc["artifacts_b64"]["context_manifest"] = base64.b64encode(b"{}").decode()
    if kind == "unsupported":
        doc["artifacts_b64"]["context_manifest"] = base64.b64encode(
            b'{"schema_kind":"projectctl.context_manifest","schema_version":99}').decode()
    shutil.rmtree(tmp_path / "synthetic-source")
    output = wire_v1.render_supplied_wire(_v1(doc))
    assert output == _reference(doc)
    assert candidate._validate_output(output) == output
    assert _SECRET.encode() not in output
    assert b"payload_json" not in output
    parsed = json.loads(output)
    assert parsed["source_origin"] == "UNATTESTED"
    assert parsed["authorizes_export_cli"] is False
    assert parsed["trace"]["assessments"] == []


def test_v0_not_accepted_as_v1(tmp_path):
    with pytest.raises(wire_v1.G4Refused, match="INVALID_INPUT_CONTRACT"):
        wire_v1.render_supplied_wire(_wire(_document(tmp_path)))


def test_parent_refuses_nested_private_field(tmp_path):
    result = json.loads(_reference(_document(tmp_path)))
    result["trace"]["events"][0]["raw_payload"] = "PRIVATE_DO_NOT_EMIT"
    raw = (json.dumps(result, sort_keys=True, separators=(",", ":")) + "\n").encode()
    with pytest.raises(candidate.Refused, match="G16_WORKER_OUTPUT_REFUSED"):
        candidate._validate_output(raw)


@pytest.fixture
def installed(tmp_path):
    if not _WHEEL_PYTHON:
        pytest.skip("dedicated G16 installed-wheel workflow only")
    python = Path(_WHEEL_PYTHON)
    command = python.parent / "projectctl-detached-diagnostic"
    assert python.is_absolute() and command.is_file()
    assert not python.is_relative_to(_ROOT)
    cwd = tmp_path / "outside-checkout"
    cwd.mkdir()
    assert not cwd.is_relative_to(_ROOT)
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8"}
    check = subprocess.run(
        [str(python), "-I", "-B", "-c",
         "import importlib.util,sys,pathlib,projectctl.trace._g16_supervisor as m;"
         "assert pathlib.Path(m.__file__).is_relative_to(pathlib.Path(sys.prefix));"
         "assert importlib.util.find_spec('scripts') is None;"
         "assert m._supported(); print('G16_WHEEL_RUNTIME_OK')"],
        cwd=cwd, env=env, capture_output=True, timeout=15,
    )
    assert check.returncode == 0, check.stderr
    assert check.stdout == b"G16_WHEEL_RUNTIME_OK\n"
    return python, command, cwd, env


def _installed_run(installed, raw, *args, module=False):
    python, command, cwd, env = installed
    cmd = ([str(python), "-I", "-B", "-m", "projectctl.trace._g16_supervisor"]
           if module else [str(command)])
    return subprocess.run([*cmd, *args], input=raw, cwd=cwd, env=env,
                          capture_output=True, timeout=40, check=False)


@pytest.mark.parametrize("near", [False, True])
def test_installed_wheel_success_and_capacity(installed, tmp_path, near):
    doc, sizes = _fixture_wire(tmp_path, events=512 if near else 1,
                               near_capacity=near)
    raw = _v1(doc)
    expected = _reference(doc)
    for module in (False, True):
        result = _installed_run(installed, raw, _ACK, module=module)
        assert result.returncode == 0, result.stderr
        assert result.stdout == expected and result.stderr == b""
    print("G16_WHEEL_EXACT_G4_TRACE", "near_capacity" if near else "small",
          len(raw), sizes["db_bytes"], sizes["event_count"])


@pytest.mark.parametrize("case", ["missing_ack", "path_option", "v0", "wal",
                                  "duplicate_key", "overflow"])
def test_installed_wheel_fail_closed(installed, tmp_path, case):
    doc = _document(tmp_path)
    raw = _v1(doc)
    args = [_ACK]
    reason = b"G16_INPUT_REFUSED\n"
    if case == "missing_ack":
        args = []
        reason = b"G16_ACK_REQUIRED_OR_UNSUPPORTED_INVOCATION\n"
    elif case == "path_option":
        args += ["--project", "/private/fixture"]
        reason = b"G16_ACK_REQUIRED_OR_UNSUPPORTED_INVOCATION\n"
    elif case == "v0":
        raw = _wire(doc)
    elif case == "wal":
        db = bytearray(base64.b64decode(doc["db_b64"]))
        db[18:20] = b"\x02\x02"
        doc["db_b64"] = base64.b64encode(db).decode()
        raw = _v1(doc)
    elif case == "duplicate_key":
        raw = b'{"format":"PRIVATE","format":"PRIVATE"}'
    elif case == "overflow":
        raw = b" " * (candidate._WIRE_MAX + 1)
        reason = b"G16_INPUT_TOO_LARGE\n"
    shutil.rmtree(tmp_path / "synthetic-source")
    result = _installed_run(installed, raw, *args)
    assert result.returncode == 2 and result.stdout == b""
    assert result.stderr == reason
    print("G16_WHEEL_REFUSED", case)
