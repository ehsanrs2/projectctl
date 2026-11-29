#!/usr/bin/env python3
"""G17: finite local acceptance harness for an already-supplied G16 wire.

The real mode requires a separate owner decision and private precommitted
reference. An argument or local declaration is NOT authentication/consent.
No source paths, DB extraction, live SQLite, network, or public raw report.
Run only in the trusted dedicated local environment specified in the runbook.
"""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import re
import signal
import stat
import subprocess
import sys
from pathlib import Path

_BASE = "33e45d5eb1d5774f6891c7998fdff094125297ee"
_BLOBS = {
    "_g16_bytes.py": "131d544eadb471bc74891cd66729dfe01c0b4e0a",
    "_g16_envelope.py": "477df88e5898cc49c0e25314c8f447b7c10a1ed6",
    "_g16_wire.py": "3c6b51254da1c35ac948d909b16d0992bc2e795e",
    "_g16_supervisor.py": "5dce72359386b139dc7df25a0e3ef86bd2684e27",
}
_MODES = {
    "--synthetic-only": "SYNTHETIC_ONLY",
    "--owner-approved-detached-pilot": "OWNER_APPROVED_LOCAL_DETACHED_PILOT",
}
_ARTIFACTS = {"context_manifest", "verification_manifest", "evidence_manifest"}
_STATES = {"present", "missing", "invalid", "unsupported", "stale"}
_REFERENCE_MAX = 128 * 1024
_WIRE_MAX = 32 * 1024 * 1024
_OUTPUT_MAX = 288 * 1024
_SHA = re.compile(r"[0-9a-f]{64}\Z")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z")


class Stop(ValueError):
    """Fixed local reason code only."""


def _require(ok, reason="G17_REFERENCE_REFUSED"):
    if not ok:
        raise Stop(reason)


def _unique(items):
    result = {}
    for key, value in items:
        _require(key not in result)
        result[key] = value
    return result


def _parse_reference(raw, scope):
    _require(type(raw) is bytes and 1 <= len(raw) <= _REFERENCE_MAX)
    try:
        ref = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
        _require(type(ref) is dict and set(ref) == {
            "format", "scope", "g16_base", "wire_sha256", "expected",
        })
        _require(ref["format"] == "projectctl.g17-private-reference-v1"
                 and ref["scope"] == scope and ref["g16_base"] == _BASE)
        _require(type(ref["wire_sha256"]) is str
                 and _SHA.fullmatch(ref["wire_sha256"]) is not None)
        expected = ref["expected"]
        _require(type(expected) is dict and set(expected) == {
            "project_id", "run_id", "observed_run_status", "events",
            "artifact_states", "completeness",
        })
        for key in ("project_id", "run_id"):
            _require(type(expected[key]) is str
                     and _ID.fullmatch(expected[key]) is not None)
        _require(type(expected["observed_run_status"]) is str
                 and expected["observed_run_status"] in {
                     "planned", "preparing", "claimed", "running", "verifying",
                     "ready_to_integrate", "integrating", "awaiting_review",
                     "passed", "blocked_policy", "needs_decision", "failed",
                     "cancelled", "abandoned",
                 })
        states = expected["artifact_states"]
        _require(type(states) is dict and set(states) == _ARTIFACTS
                 and all(type(v) is str and v in _STATES for v in states.values()))
        _require(expected["completeness"] == (
            "inconsistent" if any(v in {"invalid", "stale"} for v in states.values())
            else "incomplete"))
        events = expected["events"]
        _require(type(events) is list and len(events) <= 512)
        previous = 0
        from datetime import datetime
        for event in events:
            _require(type(event) is dict
                     and set(event) == {"sequence", "occurred_at", "category"})
            sequence = event["sequence"]
            _require(type(sequence) is int and previous < sequence <= 2**63 - 1)
            previous = sequence
            stamp = event["occurred_at"]
            _require(type(stamp) is str and re.fullmatch(
                r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
                r"(?:\.[0-9]{1,6})?Z", stamp) is not None)
            datetime.fromisoformat(stamp)
            _require(type(event["category"]) is str and event["category"] in {
                "claim", "delivery", "integration", "lifecycle", "recovery",
                "verification", "unclassified",
            })
    except (ValueError, TypeError, UnicodeError, RecursionError, KeyError):
        raise Stop("G17_REFERENCE_REFUSED") from None
    return ref


def _read_reference(fd, scope):
    # Only an explicitly passed PRIVATE REFERENCE FD; never a source path.
    import fcntl
    st = os.fstat(fd)
    _require(stat.S_ISREG(st.st_mode) and st.st_uid == os.geteuid()
             and stat.S_IMODE(st.st_mode) in (0o400, 0o600)
             and st.st_nlink == 1 and 1 <= st.st_size <= _REFERENCE_MAX
             and fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_ACCMODE == os.O_RDONLY
             and os.lseek(fd, 0, os.SEEK_CUR) == 0)
    chunks = bytearray()
    while len(chunks) <= _REFERENCE_MAX:
        chunk = os.read(fd, min(65536, _REFERENCE_MAX + 1 - len(chunks)))
        if not chunk:
            break
        chunks.extend(chunk)
    after = os.fstat(fd)
    _require(len(chunks) == st.st_size
             and (st.st_dev, st.st_ino, st.st_mode, st.st_size,
                  st.st_mtime_ns, st.st_ctime_ns) ==
                 (after.st_dev, after.st_ino, after.st_mode, after.st_size,
                  after.st_mtime_ns, after.st_ctime_ns))
    return _parse_reference(bytes(chunks), scope)


def _installed_supervisor():
    # Content identity of four modules, not authentication of the complete
    # interpreter/dependencies or proof of a trusted host.
    from projectctl.trace import _g16_supervisor as sup
    import sqlite3
    _require(sup._supported() and sys.flags.isolated and sys.flags.dont_write_bytecode
             and sys.prefix != sys.base_prefix
             and importlib.metadata.version("projectctl") == "0.41.0"
             and hasattr(sqlite3.Connection, "deserialize"),
             "G17_RUNTIME_REFUSED")
    package = Path(sup.__file__).resolve().parent
    _require(package.is_relative_to(Path(sys.prefix).resolve()), "G17_RUNTIME_REFUSED")
    for name, expected in _BLOBS.items():
        raw = (package / name).read_bytes()
        digest = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        _require(digest == expected, "G17_INSTALLED_IDENTITY_MISMATCH")
    return sup


def _invoke(wire):
    # Trusted pinned G16 supervisor has a bounded output contract. No raw
    # child stdout/stderr leaves this process, even on refusal.
    command = [sys.executable, "-I", "-B", "-m",
               "projectctl.trace._g16_supervisor",
               "--ack-detached-local-correlatable"]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, cwd="/", close_fds=True,
                          env={"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8"},
                          start_new_session=True) as child:
        try:
            output, error = child.communicate(wire, timeout=40)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.communicate()
            raise Stop("G17_DIAGNOSTIC_TIMEOUT") from None
    _require(child.returncode == 0 and not error and 1 <= len(output) <= _OUTPUT_MAX,
             "G17_DIAGNOSTIC_REFUSED")
    return output


def _accept(wire, ref, validate, invoke=_invoke):
    _require(type(wire) is bytes and 2 <= len(wire) <= _WIRE_MAX
             and hashlib.sha256(wire).hexdigest() == ref["wire_sha256"],
             "G17_WIRE_PIN_MISMATCH")
    # Stop on the first failure; exactly two fresh executions if first passes.
    first = invoke(wire)
    try:
        validate(first)
        doc = json.loads(first)
    except Exception:
        raise Stop("G17_OUTPUT_CONTRACT_REFUSED") from None
    trace = doc["trace"]
    expected = ref["expected"]
    observed = {
        key: trace[key] for key in (
            "project_id", "run_id", "observed_run_status", "events", "completeness",
        )
    }
    observed["artifact_states"] = {
        item["source_kind"]: item["validation_state"] for item in trace["sources"]
        if item["source_kind"] in _ARTIFACTS
    }
    _require(observed == expected, "G17_EXPECTED_OBSERVATIONS_MISMATCH")
    second = invoke(wire)
    try:
        validate(second)
    except Exception:
        raise Stop("G17_OUTPUT_CONTRACT_REFUSED") from None
    _require(first == second, "G17_REPEAT_MISMATCH")
    # No raw envelope, output, digest, ID, count, timestamp or reference is
    # returned. The operator assesses usefulness separately.
    return None


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    try:
        _require(len(args) == 2 and args[0] in _MODES
                 and re.fullmatch(r"--reference-fd=[0-9]{1,2}", args[1]),
                 "G17_EXACT_SCOPE_AND_REFERENCE_FD_REQUIRED")
        fd = int(args[1].split("=")[1])
        _require(3 <= fd <= 63, "G17_EXACT_SCOPE_AND_REFERENCE_FD_REQUIRED")
        sup = _installed_supervisor()
        ref = _read_reference(fd, _MODES[args[0]])
        os.close(fd)
        try:
            wire = sup._read_wire(sys.stdin.fileno())
        except Exception:
            raise Stop("G17_INPUT_PIPE_REFUSED") from None
        _accept(wire, ref, sup._validate_output)
        print("G17_SYNTHETIC_TECHNICAL_PASS" if args[0] == "--synthetic-only"
              else "G17_LOCAL_PILOT_TECHNICAL_PASS_REVIEW_REQUIRED")
        return 0
    except Stop as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except Exception:
        print("G17_STOP_UNAVAILABLE", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
