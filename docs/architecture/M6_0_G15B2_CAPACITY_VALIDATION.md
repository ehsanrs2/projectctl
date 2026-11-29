# M6a G15-B2 — finite capacity and resource validation

Baseline: merged B1 [#169](https://github.com/ehsanrs2/projectctl/pull/169),
main `85e2f60f4f0faba0c0dbb113f80bd184b6ccab4c`.
[PR CI](https://github.com/ehsanrs2/projectctl/actions/runs/46240321811):
2994 passed / 9 skipped, both jobs succeeded.
[Postmerge CI](https://github.com/ehsanrs2/projectctl/actions/runs/46241097874):
both jobs succeeded. No real input, source admission, Collector, public
CLI or release. No changes to B1 implementation or resource thresholds.

## Fixed measurement plan

Dedicated ordinary-user Ubuntu/Python 3.12 CI only, generated rollback
SQLite v2 fixture and historical Context. Integrity check and exact event
count on disposable fixture, then delete fixture source before G4 reference
and consumer invocations. Each accepted case has three fresh processes
(9 measured invocations total); compare every output byte to G4 reference,
require exact conservative labels, assessments=[], no fixture secrets.

| Case | DB | Artifacts | Event count |
| --- | --- | --- | --- |
| Small | Standard synthetic fixture | Context, others absent | 1 |
| Max events | Standard fixture plus generated event rows | Context, others absent | 512 |
| Combined capacity | Valid DB with 15.5 MiB padding blob, total DB 15–16 MiB | All three 2 MiB each (Context padded with whitespace, other two intentionally invalid JSON objects) | 512 |

Combined wire must be at least 28 MiB and no more than 32 MiB. The large
unqueried padding BLOB measures input volume, not maximum SQLite query
complexity. Invalid optional manifests must yield inconsistent, never
complete. This is a finite corner-case matrix, not exhaustive fuzzing.

Negative controls: exactly one over each event, artifact, DB and wire bound;
fixed refusal, no stdout. Real subprocess timeout with a deliberately
sleeping synthetic stand-in (0.5 s test timeout); real kernel CPU termination
with a reduced one-second test limit in a separate spinning child. These
prove the tested mechanisms, not production throughput or complete native
containment. B1 tests already cover actual memfd output-size limit.

Run only via opt-in `PROJECTCTL_G15_B2_SYNTHETIC_CI=1` in the dedicated
workflow. Normal full regression suite skips the nine B2 test cases;
dedicated job must fail rather than skip if runtime unsupported.

## Measurements and interpretation

Each accepted invocation reports sizes, synthetic output SHA-256, elapsed
wall time, user/system CPU time and GNU time max RSS in KiB. GNU time
observes process-tree wait accounting; max RSS is not the simultaneous
aggregate of supervisor and worker, nor equivalent to worker address-space
limit. Measurements include interpreter startup and pipe transfer.
No warm-cache or concurrency control, no extrapolated production SLO,
percentile or statistical generalization from three replicates.
Record Python/SQLite/kernel in CI output. Accept only if every bounded
case succeeds, all exact outputs match and all negatives refuse.
No relative-performance threshold or automatic limit adjustment.

Results must be obtained from exact-head CI before claiming completion.
If near-limit cases fail, classify failure before proposing a narrowly
scoped limit adjustment, no silent fallback or source access. If they pass,
retain existing limits for the candidate and proceed to G15-B3 contract,
privacy and containment review instead of repeated capacity experiments.
Native containment, output backpressure, trust in installed code/runtime
and actual detached data/producer scope remain separate release decisions.
M6b NO_GO; R0b C_FAIL_CLOSED; #124 remains open.
