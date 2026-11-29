# G17 — controlled restricted local acceptance, design and preparation only

## Authorization and baseline

The owner requested G17 design/preparation, **not execution on real data**.
G16 [#173](https://github.com/ehsanrs2/projectctl/pull/173) merged at
`33e45d5eb1d5774f6891c7998fdff094125297ee`. PR and
[postmerge CI](https://github.com/ehsanrs2/projectctl/actions/runs/46244915276)
3035 passed / 26 skipped; [installed-wheel acceptance](https://github.com/ehsanrs2/projectctl/actions/runs/46243679390)
16 passed, including near capacity. G17 is not a new source qualification
path. No real-data execution, capture, release, version bump, credential
change, VM operation, upload, or Collector authorized.

**Finite design:** one pre-existing permitted detached v1 wire, one locally
held prior reference, at most two executions on the identical frozen bytes
in fresh processes; no automatic retry. CI executes synthetic mode only.

## 1. Mandatory admission to the *pilot*, not source admission

All conditions must be established locally before the real invocation:

| Gate | Required operator evidence |
| --- | --- |
| A1 permission and producer | Owner identifies and authorizes one concrete already-detached v1 envelope from a trusted authorized producer. Producer has permission to possess/disclose those bytes to this local diagnostic. No hostile third-party input. No instructions here to create it from operational state. |
| A2 format and bounded scope | Producer states rollback SQLite v2, one selected run, <=16 MiB DB, <=2 MiB each of three allowed artifacts, <=512 events, <=32 MiB wire; no live DB, WAL, source path or source disk access. Envelope may contain other records/raw secret-bearing content, so minimize/classify the entire envelope, not just output. |
| A3 independent expected observations | Before any G16 run, producer/reviewer holds exact input SHA-256 and expected project/run identity, observed run status, full ordered event metadata projection, three artifact validation states and expected completeness, from pre-existing authorized records or documented producer knowledge. Not derived from a G16/G4 result for this pilot. If not available, stop rather than invent or read live state. |
| A4 trusted isolated operating environment | Dedicated ordinary-user Linux x86_64 CPython 3.12 venv, trusted code/dependencies and local administrator, no valuable credentials, shared sensitive mounts or untrusted processes. Operator establishes network disconnected/disabled for the data-bearing phase (not a runner-enforced kernel sandbox). No sudo, no new VM or policy changes requested. |
| A5 privacy and disposition | Owner accepts local nonanonymous IDs, digests and timestamps; private 0700 working area, read-only authorized input and 0400/0600 reference, no remote sync/logging/telemetry, no raw report or hash pasted to chat/GitHub, retention and incident handling agreed before run. No secure erasure promise. |
| A6 separate execution decision | Explicit owner authorization for this concrete pilot after the above conditions and synthetic gate. Scope switch/reference declaration is only operator acknowledgement, not evidence of permission, independent authentication or actual-source admission. |

If any condition cannot be met, `G17_BLOCKED_NO_ELIGIBLE_DETACHED_INPUT_OR_ENVIRONMENT`.
Do not generate an eligible-looking envelope from a live project, remove a
WAL header, use production SQLite or interpret this as H0–H6 qualification.
A3 is an independent-of-consumer reference, not a proof of source truth.

## 2. Preparation — no real data

Pin the reviewed G16 merge above; build the wheel in a separate build
environment before the data-bearing phase. Install the actual wheel and
reviewed dependencies into a fresh trusted venv outside the repository.
Record the local wheel SHA-256, Python/SQLite/dependency versions and checkout
identity privately. The temporary CI wheel hash is not a reproducible-build
guarantee; do not require a fresh wheel to have that historical zip hash.
Use the merged G17 harness from a reviewed pinned checkout after its
synthetic CI passes. Keep checkout clean; do not clone/install/fetch while
real data are present. No root action required. The G17 runner checks the
four installed G16 module Git blob identities and package version against
the reviewed G16 baseline; this is a limited content check, not a full
dependency or host attestation.

Synthetic controls in CI: actual installed-wheel runner with precommitted
known fixture facts and two fresh runs; negative scope, duplicate/extra
reference fields, wrong pin, nonprivate reference FD, wrong expectation,
changed second output, invalid output. Existing G16 wheel and capacity
tests remain. Exact-head green CI is necessary before the owner can
authorize a real pilot. A local environment with different dependency
versions must be reviewed and pass a local synthetic smoke before real
input; no actual data needed for preparation.

## 3. Private reference contract (template, not actual values)

The reviewer prepares one JSON reference independently of diagnostic
execution. Exact keys, no extra metadata. The scope shown here is only for
a future separately approved actual pilot; synthetic uses SYNTHETIC_ONLY.

```json
{
  "format": "projectctl.g17-private-reference-v1",
  "scope": "OWNER_APPROVED_LOCAL_DETACHED_PILOT",
  "g16_base": "33e45d5eb1d5774f6891c7998fdff094125297ee",
  "wire_sha256": "<precommitted exact wire sha256>",
  "expected": {
    "project_id": "<authorized known ID>",
    "run_id": "<authorized known ID>",
    "observed_run_status": "<known status in supplied bytes>",
    "events": [
      {
        "sequence": 1,
        "occurred_at": "2026-10-19T08:00:00Z",
        "category": "unclassified"
      }
    ],
    "artifact_states": {
      "context_manifest": "present",
      "verification_manifest": "missing",
      "evidence_manifest": "missing"
    },
    "completeness": "incomplete"
  }
}
```

All example observations are illustrative; replace them only with
independently known observations, including the complete ordered list
(UTC timestamp ending Z, sequence, allowed category). Unknown event types
map to unclassified, not raw strings. Artifact states are present/missing/
invalid/unsupported/stale, not verified; invalid/stale implies inconsistent,
otherwise incomplete. No raw prompts, payloads, task IDs, file paths or
credentials in reference. The reference itself is sensitive. Max 128 KiB.
The runner consumes an explicitly supplied read-only FD, validates ordinary
owner/private file mode and sampled identity; it does not search paths.

## 4. Prepared execution method — DO NOT RUN REAL MODE until A1–A6

One operator, one input, one private reference, one installed G16 wheel
environment. The runner receives already-supplied bytes via FIFO stdin.
No input file path parameter is accepted. The shell's input producer
must refer only to the independently authorized detached wire, not a DB.

```bash
# FUTURE authorized local pilot only; paths assigned privately by operator.
# Do not run this block during G17 design or paste the values into chat.
(
  set -euo pipefail
  umask 077
  cat -- "$G17_AUTHORIZED_DETACHED_WIRE" | \
    "$G17_INSTALLED_VENV/bin/python" -I -B \
    "$G17_REVIEWED_HARNESS" --owner-approved-detached-pilot \
    --reference-fd=3 3< "$G17_PRIVATE_REFERENCE"
)
```

The runner validates runtime/installed module identity, reference and
exact wire SHA-256 before invoking the installed isolated diagnostic.
It retains the input in bounded RAM; on first success checks the nested
contract and compares the six expected observation groups. Only then
starts a second fresh diagnostic process on identical bytes, requiring
exact byte equality and repeated contract acceptance. Each invocation
has a 40 s harness timeout in addition to existing G16 resource ceilings;
timeout kills its process group. On first failure stop; no repair,
fallback, retry or data upload. The harness is not native containment,
and trusted installed child output bounds are assumed. No intentional
persistent raw output or raw child stderr. RAM/swap, same-host access,
caller-side read/atime of detached envelope/reference, and host activity
are not independently controlled by the harness. Do not claim source
or detached-file absolute nonmutation.

## 5. Acceptance and reporting

| Criterion | PASS requirement |
| --- | --- |
| Version/environment | Reviewed wheel build/installation, local synthetic smoke, exact module pins and ordinary-user isolated runtime |
| Input | Prior private reference matches approved scope and exact wire bytes |
| Functional utility | First execution matches independent expected identity/status/events/artifact states/completeness |
| Repeatability | Second fresh execution yields identical canonical output |
| Presentation | Full G16 nested allowlist and fixed labels, assessments=[], no authority, no raw fields outside allowed projection |
| Privacy | No raw output/reference/digest/path shared, local operator confirms no network/logging incident and retention decision |
| Human review | Reviewer considers the independently matched facts useful for the intended diagnostic question; not a verification/delivery assertion |

Technical success prints only
`G17_LOCAL_PILOT_TECHNICAL_PASS_REVIEW_REQUIRED`.
Synthetic success is `G17_SYNTHETIC_TECHNICAL_PASS`.
Fixed refusal codes are safe to report as reason classes; do not copy raw
terminal diagnostics, filenames, hashes, event counts or envelopes.
The operator can report technical marker and separate privacy/usefulness
PASS/FAIL/UNKNOWN decisions only. The runner deliberately does not display
the actual trace; this tests functional correspondence and repeatability,
not UI usability or complete independent redaction proof. A mismatch or
unsupported input is a failed/inconclusive pilot, not a reason to broaden
limits or rerun without review. If privacy incident suspected, stop and
privately quarantine per owner retention policy; no automatic deletion.

On technical success plus operator-reviewed privacy/usefulness, record
`G17_RESTRICTED_LOCAL_PILOT_ACCEPTED` for exactly that case only. Not a
statistical generalization, actual-source admission or authorization to
publish. No formal release until separate G18 decision. If no eligible
input or reference, retain G16 validated synthetic installed candidate.
#124 remains open; M6a source gates unchanged, M6b NO_GO, R0b C_FAIL_CLOSED.
