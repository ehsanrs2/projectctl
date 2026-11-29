"""G16 installed restricted local diagnostic candidate.
Only authorized, already-detached trusted-producer bytes. No collector,
source path, service endpoint, actual-source qualification or authority.
Resource limits and Python audit guards are not a native sandbox.
"""
from __future__ import annotations

import json
import os
import re
import select
import stat
import subprocess
import sys
import time
from datetime import datetime

_ACK = "--ack-detached-local-correlatable"
_WIRE_MAX = 32 * 1024 * 1024
_OUTPUT_MAX = 288 * 1024
_ADDRESS_SPACE = 512 * 1024 * 1024
_CPU_SECONDS = 5
_INPUT_SECONDS = 15
_WORKER_SECONDS = 15

# Do not import project code in the supervisor. The known G4 worker is the
# only processor of supplied SQLite/model data. The parent checks its wrapper.
_LABELS = {
    "diagnostic_format": "projectctl.detached-diagnostic-output-v1",
    "decision": "M6A_OFFLINE_DIAGNOSTIC_INCOMPLETE_ONLY",
    "source_origin": "UNATTESTED",
    "cross_store_epoch": "UNATTESTED",
    "source_current": "UNKNOWN",
    "source_capture_nonmutation": "UNPROVEN",
    "authenticated_custody": "UNPROVEN",
    "assessment_authority": "NONE",
    "trace_observation_scope": "CALLER_SUPPLIED_BYTES_ONLY",
    "identity_disclosure": "LOCAL_CORRELATABLE_NOT_ANONYMOUS",
    "output_destination": "EXPLICIT_OPT_IN_STDOUT_RESTRICTED_LOCAL",
    "authorizes_export_cli": False,
    "authorizes_retry": False,
    "diagnostic_status": "G16_RESTRICTED_LOCAL_CANDIDATE",
}


class Refused(ValueError):
    """Fixed reason only, never raw input, path or child exception."""


def _supported():
    return (sys.platform == "linux" and sys.implementation.name == "cpython"
            and sys.version_info[:2] == (3, 12)
            and os.uname().machine == "x86_64"
            and hasattr(os, "memfd_create") and hasattr(os, "MFD_CLOEXEC")
            and os.getuid() == os.geteuid() != 0
            and os.getgid() == os.getegid())


def _read_wire(fd, *, timeout=_INPUT_SECONDS):
    """Accept an anonymous/caller-provided FIFO only, not a path or socket."""
    if not stat.S_ISFIFO(os.fstat(fd).st_mode):
        raise Refused("G16_PIPE_REQUIRED")
    poller = select.poll()
    poller.register(fd, select.POLLIN | select.POLLHUP | select.POLLERR)
    deadline = time.monotonic() + timeout
    raw = bytearray()
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not poller.poll(max(1, int(remaining * 1000))):
            raise Refused("G16_INPUT_TIMEOUT")
        chunk = os.read(fd, min(1024 * 1024, _WIRE_MAX + 1 - len(raw)))
        if not chunk:
            break
        raw.extend(chunk)
        if len(raw) > _WIRE_MAX:
            raise Refused("G16_INPUT_TOO_LARGE")
    if len(raw) < 2:
        raise Refused("G16_INPUT_REFUSED")
    return bytes(raw)


def _apply_limits():
    import resource

    for name, value in (
        (resource.RLIMIT_AS, _ADDRESS_SPACE),
        (resource.RLIMIT_CPU, _CPU_SECONDS),
        (resource.RLIMIT_FSIZE, _OUTPUT_MAX),
        (resource.RLIMIT_CORE, 0),
        (resource.RLIMIT_NOFILE, 64),
    ):
        _, hard = resource.getrlimit(name)
        if hard != resource.RLIM_INFINITY:
            value = min(value, hard)
        resource.setrlimit(name, (value, value))


def _audit(event, args):
    # Defense in depth for the intended Python code path. Native code does
    # not necessarily emit audit events; not a kernel allowlist or sandbox.
    if (event.startswith("socket.") or event in (
            "subprocess.Popen", "os.system", "os.exec", "os.posix_spawn",
            "os.fork", "os.forkpty", "os.remove", "os.rename", "os.mkdir",
            "os.rmdir", "os.chmod", "os.chown", "os.utime", "os.link",
            "os.symlink", "os.truncate", "sqlite3.load_extension")):
        raise PermissionError("G16_WORKER_AUDIT_DENIED")
    if event == "sqlite3.connect" and args != (":memory:",):
        raise PermissionError("G16_WORKER_AUDIT_DENIED")
    if event == "open":
        flags = args[2]
        if flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT |
                    os.O_TRUNC | os.O_APPEND):
            raise PermissionError("G16_WORKER_AUDIT_DENIED")


def _worker():
    """Private bootstrap, called only by a fixed isolated interpreter."""
    if not _supported():
        return 3
    try:
        _apply_limits()
        sys.dont_write_bytecode = True
        sys.addaudithook(_audit)
        # Isolated interpreter imports installed package/dependencies only.
        from projectctl.trace._g16_bytes import G2Refused
        from projectctl.trace._g16_envelope import G3Refused
        from projectctl.trace._g16_wire import G4Refused, render_supplied_wire
        raw = sys.stdin.buffer.read(_WIRE_MAX + 1)
        if not 2 <= len(raw) <= _WIRE_MAX:
            return 2
        try:
            result = render_supplied_wire(raw)
        except (G2Refused, G3Refused, G4Refused):
            return 2
        if type(result) is not bytes or not 1 <= len(result) <= _OUTPUT_MAX:
            return 3
        if sys.stdout.buffer.write(result) != len(result):
            return 3
        sys.stdout.buffer.flush()
        return 0
    except Exception:
        return 3


# Freeze the narrow G4 projection independently of the worker's models.
# This is a presentation allowlist, not proof that allowed values are true
# or free of covert information. No project/native schema imports in parent.
_TRACE_KEYS = frozenset({
    "schema_kind", "schema_version", "project_id", "run_id",
    "observed_run_status", "completeness", "sources", "events", "findings",
    "assessments",
})
_SOURCE_KEYS = frozenset({
    "source_kind", "validation_state", "schema_version", "content_sha256",
    "reason_code",
})
_SOURCE_VERSIONS = {
    "context_manifest": (1, 2, 3),
    "evidence_manifest": (1, 2),
    "run_event_stream": (),
    "run_manifest": (1, 2),
    "run_record": (),
    "verification_manifest": (1, 2),
}
_CORE = frozenset({"run_event_stream", "run_manifest", "run_record"})
_STATUS = frozenset({
    "planned", "preparing", "claimed", "running", "verifying",
    "ready_to_integrate", "integrating", "awaiting_review", "passed",
    "blocked_policy", "needs_decision", "failed", "cancelled", "abandoned",
})
_REASONS = frozenset({
    "content_digest_mismatch", "cross_project_reference", "identity_mismatch",
    "inconsistent_snapshot", "invalid_content", "missing_source",
    "parent_digest_mismatch", "redacted_reference", "source_changed",
    "source_unreadable", "unsupported_schema", "unsafe_source_path",
})
_CATEGORIES = frozenset({
    "claim", "delivery", "integration", "lifecycle", "recovery",
    "verification", "unclassified",
})
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z", re.ASCII)
_SHA = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)
_UTC = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?Z\Z", re.ASCII,
)


def _require(ok):
    if not ok:
        raise ValueError()


def _positive_int(value):
    return type(value) is int and 1 <= value <= 2**63 - 1


def _matches(pattern, value):
    return type(value) is str and pattern.fullmatch(value) is not None


def _validate_trace(trace):
    _require(type(trace) is dict and set(trace) == _TRACE_KEYS)
    _require(trace["schema_kind"] == "projectctl.execution_trace_bundle"
             and type(trace["schema_version"]) is int
             and trace["schema_version"] == 1)
    _require(_matches(_ID, trace["project_id"]) and _matches(_ID, trace["run_id"]))
    _require(trace["observed_run_status"] in _STATUS)
    _require(trace["completeness"] in ("incomplete", "inconsistent")
             and trace["assessments"] == [])
    sources = trace["sources"]
    _require(type(sources) is list and len(sources) == len(_SOURCE_VERSIONS))
    names = []
    findings = []
    inconsistent = False
    for item in sources:
        _require(type(item) is dict and set(item) == _SOURCE_KEYS)
        kind = item["source_kind"]
        _require(kind in _SOURCE_VERSIONS)
        names.append(kind)
        version = item["schema_version"]
        digest = item["content_sha256"]
        state = item["validation_state"]
        reason = item["reason_code"]
        versions = _SOURCE_VERSIONS[kind]
        _require(version is None or (_positive_int(version) and bool(versions)))
        _require(digest is None or _matches(_SHA, digest))
        _require(state in ("present", "missing", "invalid", "unsupported", "stale"))
        if kind in _CORE:
            _require(state == "present")
        if state == "present":
            _require(reason is None and digest is not None)
            _require(version in versions if versions else version is None)
        else:
            _require(reason in _REASONS)
            if state == "missing":
                _require(reason == "missing_source" and digest is None and version is None)
            if state == "unsupported":
                _require(reason == "unsupported_schema" and version is not None
                         and version not in versions and digest is not None)
            if state in ("invalid", "stale"):
                inconsistent = True
            findings.append({"reason_code": reason, "source_kind": kind})
    _require(names == sorted(_SOURCE_VERSIONS))
    _require(trace["findings"] == sorted(
        findings, key=lambda x: (x["reason_code"], x["source_kind"])))
    _require(trace["completeness"] == ("inconsistent" if inconsistent else "incomplete"))
    events = trace["events"]
    _require(type(events) is list and len(events) <= 512)
    previous = 0
    for event in events:
        _require(type(event) is dict and set(event) == {
            "sequence", "occurred_at", "category",
        })
        seq = event["sequence"]
        _require(_positive_int(seq) and seq > previous)
        previous = seq
        _require(event["category"] in _CATEGORIES)
        stamp = event["occurred_at"]
        _require(_matches(_UTC, stamp))
        datetime.fromisoformat(stamp)


def _validate_output(raw):
    # Preserve exact existing private bytes; don't silently repair labels.
    if type(raw) is not bytes or not 1 <= len(raw) <= _OUTPUT_MAX:
        raise Refused("G16_WORKER_OUTPUT_REFUSED")
    try:
        doc = json.loads(raw)
        if type(doc) is not dict or set(doc) != {*_LABELS, "trace"}:
            raise ValueError()
        for key, expected in _LABELS.items():
            value = doc[key]
            if type(value) is not type(expected) or value != expected:
                raise ValueError()
        _validate_trace(doc["trace"])
        canonical = (json.dumps(doc, sort_keys=True, ensure_ascii=False,
                                separators=(",", ":"), allow_nan=False)
                     + "\n").encode("utf-8")
        if canonical != raw:
            raise ValueError()
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise Refused("G16_WORKER_OUTPUT_REFUSED") from None
    return raw


def _run_worker(wire):
    # Anonymous RAM-backed output avoids unbounded communicate() stdout
    # accumulation. The worker's RLIMIT_FSIZE caps writes to this file.
    # No output path, persistent spool, inherited arbitrary descriptor or
    # child stderr is supplied to the user.
    if type(wire) is not bytes or not 2 <= len(wire) <= _WIRE_MAX:
        raise Refused("G16_INPUT_REFUSED")
    fd = os.memfd_create("projectctl-g16-output", os.MFD_CLOEXEC)
    try:
        command = [
            os.path.abspath(sys.executable), "-I", "-B", "-c",
            "from projectctl.trace._g16_supervisor import _worker; "
            "raise SystemExit(_worker())",
        ]
        try:
            result = subprocess.run(
                command, input=wire, stdout=fd, stderr=subprocess.DEVNULL,
                cwd="/", env={"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8"},
                close_fds=True, timeout=_WORKER_SECONDS, check=False,
            )
        except subprocess.TimeoutExpired:
            raise Refused("G16_WORKER_TIMEOUT") from None
        if result.returncode == 2:
            raise Refused("G16_INPUT_REFUSED")
        if result.returncode != 0:
            raise Refused("G16_WORKER_UNAVAILABLE")
        size = os.fstat(fd).st_size
        if not 1 <= size <= _OUTPUT_MAX:
            raise Refused("G16_WORKER_OUTPUT_REFUSED")
        os.lseek(fd, 0, os.SEEK_SET)
        output = bytearray()
        while len(output) < size:
            chunk = os.read(fd, size - len(output))
            if not chunk:
                raise Refused("G16_WORKER_OUTPUT_REFUSED")
            output.extend(chunk)
        return _validate_output(bytes(output))
    finally:
        os.close(fd)


def main(argv=None):
    if (sys.argv[1:] if argv is None else argv) != [_ACK]:
        print("G16_ACK_REQUIRED_OR_UNSUPPORTED_INVOCATION", file=sys.stderr)
        return 2
    if not _supported():
        print("G16_UNSUPPORTED_RUNTIME", file=sys.stderr)
        return 2
    try:
        output = _run_worker(_read_wire(sys.stdin.fileno()))
    except Refused as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except Exception:
        print("G16_DIAGNOSTIC_UNAVAILABLE", file=sys.stderr)
        return 2
    try:
        if sys.stdout.buffer.write(output) != len(output):
            raise OSError()
        sys.stdout.buffer.flush()
    except (OSError, ValueError):
        # Bytes already delivered to a closed pipe cannot be rolled back.
        print("G16_OUTPUT_REFUSED", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
