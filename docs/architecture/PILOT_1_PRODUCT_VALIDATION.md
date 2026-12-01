# PILOT.1 — practical product validation

Owner accepted the 2026-11-29 priority review: return to the original
governed software-development lifecycle and stop repetitive M6 lab work.
Baseline ProjectCTL main `4a52f43dd70a51feb3ebbf78015bb719d8492933`,
[G17 #174](https://github.com/ehsanrs2/projectctl/pull/174) merged;
[postmerge CI](https://github.com/ehsanrs2/projectctl/actions/runs/46247353108)
3050 passed / 27 skipped, both jobs successful; [G16/G17 wheel CI](https://github.com/ehsanrs2/projectctl/actions/runs/46245550785)
32 passed. These are engineering evidence, not product utility evidence.

This milestone is a finite exploratory product pilot. It is not a second
roadmap or task authority. PROJECT_STATE.yaml is the sole active milestone
authority. No paid/live Worker, claim, remote publication, release, actual
G17 data, VM/privilege change or source acquisition approved by this plan.

## 1. Product and workload

**Working name: mdcheck-pilot.** Create a separate non-sensitive local Git
repository, not a feature branch of ProjectCTL. Build a useful Python 3.12
command-line tool to check documentation links and headings, with no network
requests, database, external service, GUI or secret input. Use a deliberately
documented Markdown subset rather than claim full CommonMark conformance.
Use standard-library runtime; pytest allowed as a development dependency.
The workload is real software delivery even when test documents are
non-sensitive examples. Do not preimplement the product in the seed.

Acceptance contract:
- Deterministically discover UTF-8 .md files under an explicit root; do not
  follow symlinks or read outside root; ignore .git and configured exclusions.
  Reject unreadable/invalid UTF-8 input with bounded actionable errors.
- Extract ATX headings and ordinary inline Markdown links in the supported
  subset; ignore fenced code, inline code and external URLs/mailto. Explicitly
  document reference links, raw HTML and other unsupported syntax.
- Check local relative file targets and same/cross-file heading fragments,
  percent-encoded paths, duplicate headings and root-escape attempts. Use a
  defined slug convention (Unicode casefold, whitespace to hyphen, strip
  punctuation except hyphen/underscore; duplicate suffix -1, -2, ...).
  Never fetch HTTP or follow symlinks to resolve a target.
- Stable findings sorted by relative POSIX file, line, code and target.
  JSON schema with version, findings and summary counts; text view.
  Exit 0 clean, 1 findings, 2 invalid invocation/input/config. No absolute
  host paths, nondeterministic timestamps or state writes in scan mode.
- Config uses TOML, explicit validated exclusion patterns, unknown keys
  refused. CLI supports root, output mode and config; help and examples.
  Build and install wheel in clean environment, run final independent corpus
  (clean, broken, malformed and boundary cases). No runtime dependencies.

## 2. Frozen task specification (seed for one-way import)

The following 12 IDs are specification references, not operational task IDs.
Import once into exactly one task authority (Beads recommended for local
pilot), using reviewed Spec Kit import or an equivalent explicit mapping.
Preserve dependencies and map source IDs to actual provider IDs before
building the human-owned scope catalog. No second task tracker in ProjectCTL.
The eventual seed repo will contain a separate tasks.md with this dependency
ordering. Initial execution serial even for independent tasks; no parallel
provider experiment until single-project behavior is understood.

| ID | Deliverable | Dependencies | Independent acceptance |
| --- | --- | --- | --- |
| T001 | Minimal package and domain types | — | Install/import, frozen Finding/summary types, no runtime dependency |
| T002 | Safe Markdown discovery and UTF-8 loading | T001 | Sorted relative paths; excluded directory, symlink, invalid UTF-8 tests |
| T003 | Heading extraction/slugging | T002 | ATX levels, fenced exclusion, Unicode, duplicate suffixes |
| T004 | Inline link extraction | T002 | Line numbers, local/external distinction, fenced/inline-code exclusions |
| T005 | Local path normalization and confinement | T003,T004 | Relative, percent encoding, traversal and symlink refusal |
| T006 | File-link verification | T005 | Existing/missing target and deterministic finding codes |
| T007 | Fragment verification | T006 | Same/cross-file fragments, duplicate heading, unknown fragment |
| T008 | TOML config validation | T007 | Defaults, explicit exclusions, malformed and unknown keys |
| T009 | Deterministic JSON and text reports | T008 | Exact sorted findings/counts; stable repeated bytes |
| T010 | CLI and error/exit behavior | T009 | Clean/broken/invalid exit codes; help; no network or writes |
| T011 | Documentation and user examples | T010 | Install/use examples, supported subset and limitations |
| T012 | Wheel and integration quality | T011 | Fresh environment, complete independent corpus, user documentation and final regression |

Each task has a bounded write set (exact implementation/test paths, never
policy or authority files). Freeze per-task interfaces/fixtures and
independent acceptance tests during seed preparation. Worker-written
tests are useful but cannot be the sole oracle. Independent checks and
verification catalog must be human-owned and protected by scope/diff
policy. Do not pre-load all future failing tests into the default required
profile or weaken earlier checks to make the first task pass. Freeze all
acceptance expectations before the first dispatch. During preflight prove
how the existing planner binds the selected task to its required check(s).
If the existing interface cannot bind task-specific profiles, use a
reviewed staged verification policy before each run (count those human
interventions); require cumulative prior checks and the current task's
independent check before integration. Do not claim unattended multi-task
verification until this is demonstrated. No worker-controlled stage marker
or conditional skip based solely on a file's presence.

## 3. Finite execution sequence

| Phase | Gate and bounded activity | Exit |
| --- | --- | --- |
| P0 seed | Separate clean local repo, initial specification, independent acceptance corpus, reviewed task graph and exact scope mapping, one authority, pinned ProjectCTL version and runtime. No implementation by Worker yet | Seed ready |
| P1 preflight | Owner-reviewed onboarding plan, task authority capability, doctor/inspect/status, scheduler next/explain-next, verification profile and scope checks, fresh official quota observation. No claim/Worker dispatch | READY or typed blocked |
| P2 one-task vertical slice | After explicit authorization, T001 only. prepare -> start -> verify -> integrate -> inspect canonical task completion; no retry | PASS or stop |
| P3 bounded development | After reviewing P2 evidence and authorizing the remaining budget, up to 3 then up to 8 distinct task attempts, one attempt/task; local-only serial, direct supported strategy, stop on policy/verification/recovery/quota change. Use existing run auto only if task-specific independent verification is safe; otherwise staged runs and record manual overhead | Delivered or classified blockers |
| P4 evaluate | Independent final acceptance, user experience, engineering gaps ranked; no automatic fix/dispatch | Accepted scoped product or repair plan |

Pin merged ProjectCTL revision for each phase; if a blocker requires a
ProjectCTL patch, freeze old evidence, review/merge one focused PR, then
start a separately identified phase with new pin. No change of pilot
requirements or acceptance tests after observing results except explicitly
recorded amendments. Stop rather than silently reinterpret failed tests.

Proposed operating limits: 12 distinct task attempts across P2/P3, one
attempt/task (not a claim that a Worker uses one provider turn); one active
run and one account admission at a time; no automatic retries, no stale/
critical quota override, no strategy fallback, no foreign project turns,
no remote publication, no worker Git commits. Use direct strategy.
Operator must separately authorize account/model, quota reserve, and total
time/spend budget; existing quota controls are not a dollar cap. Record
wall-clock budget and manual stop method, no invented hard deadline or
token limit absent runtime enforcement. No live dispatch in P0/P1.

## 4. Metrics and decision rule

One exploratory run is not statistical proof of superiority. Record
preflight/installation/seed effort separately from development, and every
human intervention including policy/task-gate changes, prompts, restarts,
manual repairs and manual verification. Count attempts, first-pass accepted
tasks, final independent acceptance, rejected out-of-scope changes, actual
scope violations, verified candidate and integration/task closure agreement.
Report time (end-to-end monotonic wall plus stage durations), observed token
usage only where SDK measurements exist, quota before/after, known actual
cost only if available, missing values explicitly unavailable. Do not
estimate tokens or cost from quota percentages. Do not equate overlapping
stage durations with total time. Record failures as data, not omitted rows.

Hard criteria: all required product checks pass; all completed tasks have
independent verification and exact Git/task-state evidence; no unauthorized
writes, unsafe retry, hidden fallback or scope expansion; failures stop
according to policy. No target minimum intervention count or speed claim
before observing exploratory baseline. Any safety breach stops pilot,
not a tradeoff for performance. Recovery evaluated only if a natural safe
case occurs; no injected production crash in initial pilot.

Later matched Direct-vs-CTL comparison: identical frozen workload/base,
independent corpus and evaluation, same model/runtime/account policy,
equivalent resources and explicit intervention protocol, isolated arms,
predeclared repetitions/order/budget and no transfer of solutions. Measure
all failures and setup/coordination overhead; report exploratory differences
without extrapolation. Requires separate authorization, not this pilot.

## 5. M6 disposition and exit

G14 synthetic handoff executed but source not admitted; G15 restricted
consumer qualified; G16 installed-wheel candidate passed; G17 design and
synthetic runner ready but owner confirms no eligible real detached input.
Ordinary RunStore WAL output is not G17 input. Do not seek G17 completion by
extracting operational DB/WAL, bypassing H gates or fabricating a reference.
Return to G17 only when a permitted already-detached v1 envelope and prior
independent reference actually exist and separate A1–A6 are accepted.
M6b P0–P4 NO_GO, R0b C_FAIL_CLOSED, #124 stays open. No automatic release.

Next deliverable is the actual seed repository and P1 preflight, not another
general architecture study. This file defines its requirements and task
sequence; it does not claim the seed or a live run has been created.
