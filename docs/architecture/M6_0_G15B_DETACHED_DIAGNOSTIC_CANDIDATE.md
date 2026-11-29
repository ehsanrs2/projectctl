# M6a G15-B1 — detached-byte diagnostic candidate

## Scope and status

Owner selected G15 option B after merged #168: develop and validate local
diagnosis of already detached supplied bytes, without Collector, live source
access, or source-origin authority. This is a separate **non-installed
candidate**, not a change to the independently qualified source contract,
public schema or ADR-039 trace-export command. No real-data trial, release,
provider/worker action or VM operation authorized. Existing G2–G4 and all
private labels remain intact. Issue #124 remains open.

The producer is deliberately out of scope. Do not obtain bytes from a live
RunStore using this document, read a real project database, checkpoint WAL,
or infer safe acquisition from a matching diagnostic. A caller must already
have a permitted detached envelope. Current tests generate only synthetic
fixtures. IDs, hashes and timestamps are locally correlatable, not anonymous;
the acknowledgement explicitly opts into the local presentation.

## Candidate interface (synthetic use only)

From a reviewed checkout with its existing project dev environment, ordinary
user Linux, Python >=3.12 and memory-backed file support:

```bash
# SYNTHETIC_WIRE is an existing, test-generated private G4 input envelope,
# not a project directory or source DB. No producer is supplied by B1.
cat -- "$SYNTHETIC_WIRE" | .venv/bin/python -I -B \
  scripts/m6a_g15b_detached_diagnostic.py --ack-detached-local-correlatable
```

Only a FIFO stdin and exact acknowledgement are accepted (no positional
input, project, run, file, output or destination flags). No file opener,
path discovery, mounted-image reader, live SQLite reader, WAL recovery,
network interface or public CLI registration is provided. Redirection is
caller controlled; stdout is not a protected or authenticated destination.
Do not use it to publish private data.

| Boundary | B1 candidate |
| --- | --- |
| Input | Existing exact private G4 JSON/base64 envelope, 32 MiB maximum, 15 s input wait; 16 MiB rollback DB, 2 MiB per allowlisted artifact and 512 events in unchanged G2–G4 |
| Worker | Fixed isolated interpreter (-I -B), known checkout and installed dependencies, cwd /, minimal environment, no extra inherited descriptors; Linux RLIMIT_AS 512 MiB, CPU 5 s, FSIZE 288 KiB, CORE 0, NOFILE 64 (existing tighter limits retained), parent subprocess timeout 15 s |
| Output | Anonymous memfd capped by worker RLIMIT_FSIZE, no persistent spool; successful child output checked for exact canonical G4 envelope, all nonauthorizing labels and incomplete/inconsistent assessments-free trace, then emitted unchanged |
| Failures | Fixed codes, exit 2, no stdout before validated success; stderr from worker not forwarded; input overflow, timeout, malformed/WAL data, resource failures and unsafe output refuse |
| Authority | Origin and epoch UNATTESTED, current UNKNOWN, source nonmutation and custody UNPROVEN, authority NONE, assessments empty, export/retry false; G4 LAB_ONLY format retained |

Python audit guards deny observed Python socket operations, subprocess launch,
selected write/mutation operations, extension loading and non-memory SQLite
connects. They are **not a native-code or kernel sandbox**; code/library imports
read the installed environment, native SQLite/Pydantic may have behavior not
covered by Python audit hooks. Resource caps are per worker, not a cgroup or
system-wide memory limit; the bounded parent has its own buffers. Input
deadline assumes a responsive Linux pipe with a single reader; stdout
backpressure after validation is not bounded by the worker timeout and partial
pipe writes cannot be rolled back. No independent acquisition, strong native
containment, absolute nonmutation, privacy or denial-of-service proof is
claimed. The resource thresholds are engineering defaults for the candidate,
not calibrated production SLOs.

## Validation and release gate

Dedicated synthetic tests compare exact output with G4 after deleting the
fixture source, check caller cwd/PYTHONPATH isolation, malformed/WAL rejection,
inconsistent historical evidence, exact ack and FIFO handling, bounded input
and timeout, output authority refusal, actual child resource caps, Python audit
controls and kernel memfd output-size limit. Existing tests remain unchanged.
Run the dedicated file and full suite in ordinary-user Linux CI; no real source
or private VM work. No success is asserted until CI evidence is checked.

Before any supported user-facing release: review acceptable real detached
input and producer responsibility, privacy (including local identity/digest
disclosure), dependency/runtime support, native containment and resource
calibration, output schema and naming, failure/recovery and end-to-end
acceptance. This candidate may fail closed on unsupported runtimes or resource
limits. Do not relabel G4 as an authenticated trace or automatically register
a public command. M6a actual source not admitted; M6b NO_GO; R0b C_FAIL_CLOSED.
