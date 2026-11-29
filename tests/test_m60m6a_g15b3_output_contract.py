"""G15-B3 strict nested output projection and privacy-boundary tests.

Synthetic inputs only. The supervisor uses a separate stdlib allowlist; it
does not trust arbitrary worker JSON just because its outer labels match.
This is not an authenticity or native-compromise containment proof.
"""
from __future__ import annotations

import base64
import json

import pytest

from scripts import m6a_g15b_detached_diagnostic as lab
from scripts import m6a_g4_stdin_preview as g4
from test_m60m6a_g4_stdin_preview import _document, _wire
from test_m60m6a_g15b_detached_diagnostic import _invoke

pytestmark = pytest.mark.skipif(not lab._supported(),
                               reason="G15 ordinary-user Linux/Python 3.12+ required")


def _canonical(doc):
    return (json.dumps(doc, sort_keys=True, ensure_ascii=False,
                       separators=(",", ":"), allow_nan=False) + "\n").encode()


@pytest.fixture
def output(tmp_path):
    return json.loads(g4.render_supplied_wire(_wire(_document(tmp_path))))


@pytest.mark.parametrize("kind", ["valid", "missing", "invalid", "unsupported"])
def test_worker_and_supervisor_preserve_g4_projection(tmp_path, kind):
    document = _document(tmp_path)
    if kind == "missing":
        document["artifacts_b64"]["context_manifest"] = None
    if kind == "invalid":
        document["artifacts_b64"]["context_manifest"] = base64.b64encode(b"{}").decode()
    if kind == "unsupported":
        document["artifacts_b64"]["context_manifest"] = base64.b64encode(
            b'{"schema_kind":"projectctl.context_manifest","schema_version":99}').decode()
    wire = _wire(document)
    oracle = g4.render_supplied_wire(wire)
    assert lab._validate_output(oracle) == oracle
    result = _invoke(wire, lab._ACK)
    assert result.returncode == 0, result.stderr
    assert result.stdout == oracle and result.stderr == b""


@pytest.mark.parametrize("path,value", [
    (("trace", "prompt"), "PRIVATE_FIXTURE_SECRET"),
    (("trace", "sources", 0, "source_path"), "/private/path"),
    (("trace", "events", 0, "payload_json"), {"secret": "PRIVATE"}),
    (("trace", "events", 0, "category"), "worker.raw.private"),
    (("trace", "events", 0, "occurred_at"), "2026-10-19T08:00:00+02:00"),
    (("trace", "events", 0, "occurred_at"), "2026-99-99T99:99:99Z"),
    (("trace", "events", 0, "sequence"), True),
    (("trace", "events", 0, "sequence"), 2**63),
    (("trace", "sources", 0, "schema_version"), True),
    (("trace", "sources", 0, "schema_version"), 2**63),
    (("trace", "sources", 0, "content_sha256"), "PRIVATE"),
    (("trace", "sources", 0, "validation_state"), "verified"),
    (("trace", "sources", 0, "source_kind"), "worker_result"),
    (("trace", "findings", 0, "message"), "PRIVATE"),
    (("trace", "findings", 0, "reason_code"), "raw error"),
    (("trace", "observed_run_status"), "verified_delivery"),
    (("trace", "run_id"), "../secret"),
    (("trace", "project_id"), "a"*129),
    (("trace", "schema_version"), True),
    (("trace", "completeness"), "inconsistent"),
])
def test_nested_worker_projection_refuses_extra_or_invalid_fields(output, path, value):
    target = output
    for part in path[:-1]:
        target = target[part]
    target[path[-1]] = value
    with pytest.raises(lab.Refused, match="^G15_WORKER_OUTPUT_REFUSED$"):
        lab._validate_output(_canonical(output))


@pytest.mark.parametrize("case", ["missing_core", "duplicate_source",
                                  "duplicate_sequence", "too_many_events",
                                  "missing_findings", "wrong_findings_type"])
def test_nested_projection_refuses_cross_field_inconsistency(output, case):
    trace = output["trace"]
    if case == "missing_core":
        trace["sources"] = [s for s in trace["sources"] if s["source_kind"] != "run_record"]
    elif case == "duplicate_source":
        trace["sources"][0] = trace["sources"][1]
    elif case == "duplicate_sequence":
        trace["events"].append(dict(trace["events"][0]))
    elif case == "too_many_events":
        trace["events"] = [dict(trace["events"][0], sequence=i+1) for i in range(513)]
    elif case == "missing_findings":
        trace["findings"] = []
    else:
        trace["findings"] = {"private": "RAW"}
    with pytest.raises(lab.Refused, match="^G15_WORKER_OUTPUT_REFUSED$"):
        lab._validate_output(_canonical(output))


def test_noncanonical_duplicate_key_is_not_normalized(output):
    raw = _canonical(output).replace(b'"schema_version":1',
                                     b'"schema_version":1,"schema_version":1')
    assert raw != _canonical(output)
    with pytest.raises(lab.Refused, match="^G15_WORKER_OUTPUT_REFUSED$"):
        lab._validate_output(raw)


def test_real_supervisor_refuses_child_with_nested_raw_payload(tmp_path, monkeypatch, output):
    # A disposable stand-in worker returns syntactically valid canonical JSON
    # and success status, with correct outer labels but extra nested data.
    output["trace"]["events"][0]["raw_payload"] = "PRIVATE_DO_NOT_EMIT"
    fake = tmp_path / "fake_worker.py"
    fake.write_text(
        "import sys\ndef _worker():\n"
        "    sys.stdin.buffer.read()\n"
        "    sys.stdout.buffer.write(" + repr(_canonical(output)) + ")\n"
        "    return 0\n"
    )
    monkeypatch.setattr(lab, "_SCRIPT", fake)
    with pytest.raises(lab.Refused, match="^G15_WORKER_OUTPUT_REFUSED$"):
        lab._run_worker(b"{}")


def test_allowed_identity_is_intentionally_correlatable(tmp_path):
    # Valid-looking caller IDs may themselves contain private text. This
    # interface is not an anonymizer or a secret scanner for allowed values.
    document = _document(tmp_path)
    document["project_id"] = "synthetic-correlatable-project"
    raw = _wire(document)
    result = _invoke(raw, lab._ACK)
    assert result.returncode == 0
    assert result.stdout == g4.render_supplied_wire(raw)
    observed = json.loads(result.stdout)
    assert observed["trace"]["project_id"] == document["project_id"]
    assert observed["identity_disclosure"] == "LOCAL_CORRELATABLE_NOT_ANONYMOUS"
    assert observed["source_origin"] == "UNATTESTED"
