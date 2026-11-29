# G16 — restricted local installed detached diagnostic candidate

Owner-approved scope: package and validate the already-detached local
diagnostic for a trusted environment. No live source, Collector, actual
data execution, publication, version bump or release. Based on merged
G15-B4 #172, main `e155dd8e21d1ccb751d5c998e13f286ba362bc16`.
The original M6a acquisition gate and M6b disposition remain unchanged.

## Installation and invocation (candidate, synthetic only)

Build a wheel from the reviewed checkout in a build environment, then
install the wheel in a separate trusted CPython 3.12 virtual environment
outside the checkout. The wheel includes the four internal G16 modules
under projectctl/trace, not repository scripts or tests. The package
version stays 0.41.0 pending separate release acceptance.

The new experimental entry point is `projectctl-detached-diagnostic`,
not `projectctl trace export` and not a source acquisition facility.
Linux x86_64, CPython 3.12, ordinary nonroot equal real/effective UID/GID,
memfd support and SQLite deserialize are required. The checked runtime
is a narrow candidate target, not a universal compatibility guarantee.
Use trusted interpreter, installed dependencies and environment; a normal
console-script startup is not isolated against malicious Python startup
configuration. Prefer the isolated module invocation below.

```bash
# SYNTHETIC_WIRE is an existing authorized TEST-generated v1 envelope.
# No source acquisition or real-data producer is supplied.
cat -- "$SYNTHETIC_WIRE" | /path/to/venv/bin/python -I -B \
  -m projectctl.trace._g16_supervisor --ack-detached-local-correlatable
# Equivalent installed entry point in a trusted environment:
cat -- "$SYNTHETIC_WIRE" | /path/to/venv/bin/projectctl-detached-diagnostic \
  --ack-detached-local-correlatable
```

Only the exact acknowledgment and FIFO stdin are accepted. No project,
input path, output path, repair, auto-discovery, network, or live-WAL
option. No public schema registry or existing CLI changes. Check exit
status and complete single JSON record; partial stdout on an output
failure is not a successful diagnostic.

## Versioned wire (experimental, distinct from G4)

Input is UTF-8 JSON with exactly five keys:
`format="projectctl.detached-diagnostic-input-v1"`, `project_id`,
`run_id`, `db_b64`, `artifacts_b64`. Identifiers are 1–128 ASCII
letters/digits with allowed punctuation (first char alphanumeric).
Canonical standard base64 of already-detached rollback SQLite v2; exact
artifact keys context_manifest, verification_manifest, evidence_manifest,
each canonical base64 or null. No unknown keys, duplicate keys, numbers
in the outer input or old v0 envelope. The input is not a source receipt.

Success: deterministic canonical UTF-8 JSON with trailing newline and
exit 0; new `diagnostic_format="projectctl.detached-diagnostic-output-v1"`,
`diagnostic_status="G16_RESTRICTED_LOCAL_CANDIDATE"`,
`output_destination="EXPLICIT_OPT_IN_STDOUT_RESTRICTED_LOCAL"`.
These replace three G4 presentation labels, not the underlying trace
or authority semantics. All origin/epoch UNATTESTED, current UNKNOWN,
capture/custody UNPROVEN, authority NONE, export/retry false, assessments
empty and incomplete/inconsistent invariants stay unchanged. No promotion
to a verified or admitted-source trace. Errors exit 2 with fixed G16
codes, no raw exceptions or worker stderr; no stdout on input refusal.

## Implementation and validation

The historical G2–G4 and G15 scripts remain immutable reference
implementations. G16 ports the reviewed core to internal installed
modules. AST parity checks bind the two core ports to their reference
apart from docstrings/import relocation; wire and nested-output tests
compare exact canonical output after explicitly replacing the three
presentation labels. Future engine changes require explicit parity review,
not independent drift of the two versions.

Same input/CPU/memory/output ceilings as B1–B3; supervisor launches
a fixed isolated interpreter importing the installed module, with
minimal child environment, closed extra descriptors, anonymous memfd
output and full nested projection validation. No checkout path insertion.
No claim of native sandbox, all-process resource limits, secure memory
erasure, bounded stdout backpressure or confidentiality of redirected
stdout. IDs/digests/timestamps remain correlatable. Trusted authorized
detached producer only, no hostile third-party data or sensitive
shared host deployment. See G15-B3 contract and B4 review.

Dedicated CI builds an actual wheel, checks its contents, installs it
outside the checkout and runs the command and isolated module on small
and near-capacity synthetic fixtures after deleting the fixture source.
Also checks old-version/malformed/duplicate/WAL/overflow/path/ack
refusals and installed module location. Standard CI runs core parity,
projection and full regressions; wheel-only cases skip there by design.
No build artifacts published, no real data or VM used. CI results must
be checked on the actual PR head before claiming acceptance.
