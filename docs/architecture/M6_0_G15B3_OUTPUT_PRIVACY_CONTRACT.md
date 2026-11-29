# M6a G15-B3 — narrow diagnostic contract and privacy review

**Candidate, not release authority.** Owner chose B after #168. Baseline
merged B2 [#170](https://github.com/ehsanrs2/projectctl/pull/170),
main `b0c39bdc5f208fed5f7aad4744d9a437d2158fb0`.
B2 [dedicated CI](https://github.com/ehsanrs2/projectctl/actions/runs/46241400581):
all nine measured invocations exact G4 equality; four bound negatives and
two actual timeout/CPU controls successful. At 30,272,390 wire bytes,
16,412,672 DB bytes, three 2 MiB artifacts and 512 events, 0.77–0.78 s wall,
max RSS 160,512 KiB (GNU time wait accounting, not aggregate simultaneous
memory). [Full CI](https://github.com/ehsanrs2/projectctl/actions/runs/46241400557):
2994 passed / 18 skipped (nine dedicated B2 cases skipped in general CI).
Retain B1 limits. No production SLO or actual-source claim.

## Candidate contract

- Only a supplied detached G4 v0 JSON envelope, on stdin FIFO, exact
  `--ack-detached-local-correlatable` switch. No producer or input path,
  live DB, WAL normalization, network destination, output-file option, CLI
  registration, project auto-discovery, dispatch or repair.
- Supported test target: ordinary-user Linux x86_64 / CPython 3.12; SQLite
  with deserialize and matching schema readers. B2 evidence is specifically
  CPython 3.12.16 / SQLite 3.46.1 / Linux 7.0.0-1020-azure. Other runtime
  versions are not certified by that observation; existing B1 runtime check
  is a capability floor, not a release support matrix.
- Accepted success: exact canonical G4 JSON plus one newline, exit 0.
  Missing or invalid optional artifacts can legitimately produce incomplete
  or inconsistent diagnostic output, not proof of failure or verification.
  Refusal exit 2 with fixed stderr; output error may follow partial stdout.
  Caller must check exit status and parse the complete single envelope.
- All existing authority and LAB_ONLY labels remain. No supported public
  API/schema version is introduced in B3. No change to G2/G3/G4 semantics.

## Fix a concrete presentation-boundary gap

B1 validated exact outer labels and completeness/assessments, but did not
validate the whole nested trace in the supervisor. Canonical serialization
alone does not remove extra nested fields. B3 independently checks the
frozen G4 projection using stdlib-only validation in the parent, no
additional project schema/native imports there.

| Area | Exact projection |
| --- | --- |
| Trace | Ten exact keys, schema kind/version, bounded ASCII project/run ID, observed status enum, incomplete/inconsistent and no assessments |
| Sources | Exactly six sorted unique kinds: run record, run manifest, event stream, context, evidence, verification; five exact descriptor keys; core present; known present versions; digest shape, states and reason codes |
| Events | At most 512, ordered unique positive signed-64-bit sequence, UTC ISO timestamp ending Z, allowed category; no raw payload/type/actor |
| Findings | Derived exactly from non-present descriptors; completeness consistent with invalid/stale states |
| Encoding | Canonical deterministic JSON with no extra keys, duplicate keys, nonfinite numbers or alternative serialization |

Positive integer schema versions and event sequences bounded to signed 64-bit;
an absurd larger unknown artifact version may be representable by G4 but is
refused by this narrower candidate rather than passed through. Unknown
ordinary supported-range version remains typed unsupported. A future change
to the G4 projection must trigger explicit compatibility review; no silent
acceptance of new fields. No bytes are rewritten on acceptance.

Tests cover exact G4 output for valid/missing/invalid/unsupported Context;
nested raw payload/path/message, malformed fields/IDs/status/timestamps,
extra or duplicate sources/events, missing findings and false completeness;
a real stand-in child emits success with nested raw payload and is refused.
B2 capacity workflow reruns because the supervisor changed.

## Privacy and threat model

| Data | Rule |
| --- | --- |
| Input SQLite and artifacts | May contain secrets and raw operational material; caller must already be authorized to possess and disclose bytes to local consumer; never collect them here |
| Output | Project/run IDs, digests, event sequence/timestamps/categories and status/reason codes remain correlatable, not anonymous |
| Excluded | Raw event payload, task IDs as separate output fields, file paths, prompts, provider messages, review URLs, exception text, stdout/stderr contents |
| Destination | stdout only via exact acknowledgement; caller controls redirection and downstream retention, no promise of confidential destination |
| Retention | No intentional persistent spool; anonymous output memfd. RAM can be swapped, host inspection is possible, and caller may log input/output. No zeroization or secure deletion claim |

Allowed IDs may themselves contain secret-like strings; hashes/timestamps and
other allowed fields can correlate or encode information. The allowlist is
not a secret scanner or anonymizer and does not attest the truth of fields
from a compromised worker. G2–G4 are still trusted reviewed code; no
authenticated origin, fresh/current state, cross-store epoch, independent
custody, safe acquisition or evidence of complete delivery.

B1 OS limits bound the worker, not total system resource use; Python audit
controls are not a kernel sandbox. Native SQLite/Pydantic vulnerabilities,
malicious runtime/dependencies, pre-existing same-UID/privileged processes,
swap, stdout backpressure and hostile host remain outside the demonstrated
boundary. The nested output check is defense in depth, not containment of
arbitrary native compromise. Do not claim a safe service for untrusted
third-party data or deploy on a secret-bearing host under a hostile-input
threat model. No general source nonmutation proof.

## B4 acceptance decision

Do not resume repetitive synthetic environment experiments. Review the
merged B1–B3 evidence once; classify the candidate separately from ADR-039
collector. For a supported **restricted local** delivery, require explicit
owner acceptance of permitted detached data (no live acquisition),
nonanonymous output/retention, trusted runtime/environment and operational
threat model. If hostile arbitrary bytes or secret-bearing same-host
isolation are mandatory, require independently reviewed native isolation
before that mode; do not lower this bar by renaming it. If restricted scope
is not accepted, retain candidate only. Any real-input trial and public
command/package contract require separate authorization/review.

No source admission, new ADR, version/tag/release, installed public CLI,
or actual data operation in B3. Issue #124 remains open, M6b NO_GO,
R0b C_FAIL_CLOSED.
