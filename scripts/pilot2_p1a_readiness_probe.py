"""Provider-free PILOT.2 P1-A characterization (not dispatch authority).

Run from the repository root with its Python dependencies installed:
    python -m scripts.pilot2_p1a_readiness_probe
Exit 0: all exercised proposed gates passed; 2: gaps remain; 1: probe error.
No real task store, credentials, account changes, provider turns or integration.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import yaml

from projectctl import __version__
from projectctl.application import execution, verification
from projectctl.application.execution_inputs import persist_execution_input
from projectctl.application.scheduling import SchedulingBundle
from projectctl.core.digest import digest
from projectctl.core.enums import (
    ApprovalPolicy, CapabilityState, ExecutionSandboxMode, ResourceClass,
    RunStatus, RunTerminalReason, TaskStatus, TaskType, WorkerMode,
    WorkerResultStatus, WorkerStrategyKind,
)
from projectctl.core.errors import QuotaAdmissionError, VerificationError
from projectctl.git import WorktreeManager
from projectctl.project.bootstrap import initialize_project
from projectctl.project.loader import load_project_config
from projectctl.project.state import load_project_state
from projectctl.quota.admission import AccountAdmissionStore
from projectctl.quota.codex_app_server import CodexAppServerSession, normalize_rate_limits
from projectctl.scheduler import SchedulerService
from projectctl.schemas.capabilities import (
    CapabilitySupport, PermissionCapabilities, WorkerCapabilities,
    WorkerRuntimeDescriptor,
)
from projectctl.schemas.config import QuotaPolicy
from projectctl.schemas.execution import WorkerResult
from projectctl.schemas.quota import QuotaSnapshot, QuotaWindow
from projectctl.schemas.run import RunManifest
from projectctl.schemas.task import NormalizedTask, TaskSnapshot, TaskSource
from projectctl.storage.runs import RunStore
from projectctl.verification.profile import resolve_verification_profile
from projectctl.workers.codex.adapter import CodexWorkerAdapter

NOW = datetime(2026, 12, 20, tzinfo=timezone.utc)
GOOD = "raise SystemExit(0)"
RED = "raise SystemExit(7)"


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def outcome(case, passed, **observed):
    return {"case": case, "status": "PASS" if passed else "GAP", "observed": observed}


def task(identifier, *, status=TaskStatus.READY, resource=ResourceClass.MEDIUM, dependencies=()):
    return NormalizedTask(
        id=identifier, title=identifier, source=TaskSource(provider="synthetic", external_id=identifier),
        type=TaskType.TASK, status=status, resource_class=resource,
        dependencies=list(dependencies),
    )


def quota(*, five=.90, weekly=.90, age=0, allowed=True):
    return QuotaSnapshot(
        provider="codex_app_server", account=QuotaPolicy().account,
        observed_at=NOW - timedelta(seconds=age),
        five_hour=QuotaWindow(remaining_ratio=five),
        weekly=QuotaWindow(remaining_ratio=weekly),
        ordinary_usage_allowed=allowed,
    )


def quota_cases(root):
    policy = QuotaPolicy()
    values = [
        ("A1-normal-control", quota(), ResourceClass.MEDIUM, None),
        ("A1-stale", quota(age=901), ResourceClass.MEDIUM, "quota_stale"),
        ("A1-unknown-medium", quota(five=None, weekly=None, allowed=None), ResourceClass.MEDIUM, "quota_unknown"),
        ("A1-insufficient", quota(five=.12), ResourceClass.MEDIUM, "quota_insufficient"),
        ("A1-denied", quota(allowed=False), ResourceClass.TRIVIAL, "ordinary_usage_denied"),
        ("A1-unknown-small", quota(five=None, weekly=None, allowed=None), ResourceClass.SMALL, "quota_unknown"),
    ]
    rows = []
    for case, snap, resource, reason in values:
        item = task("T202", resource=resource)
        evidence = {}
        with (
            patch.object(execution, "utc_now", return_value=NOW),
            patch.object(execution, "load_project_config", return_value=SimpleNamespace(quota=policy)),
            patch.object(execution, "read_current_quota", return_value=snap),
            patch.object(execution, "task_store_for_project", return_value=SimpleNamespace(get=lambda _: item)),
        ):
            refused = execution._prepare_quota_reason(root, item.id, rejection_evidence=evidence)
            _, _, state, eligible = execution._evaluate_current_worker_quota(root, item)
        # These are the real prepare and worker quota predicates, not a full start/resume.
        start_allowed = not state.stale and eligible
        if reason is None:
            passed = refused is None and start_allowed and not evidence
        else:
            passed = refused == RunTerminalReason.QUOTA_EXHAUSTED and not start_allowed and evidence.get("reason") == reason
        row = outcome(case, passed, prepare_reason=evidence.get("reason"), worker_gate_allows=start_allowed,
                      resource=resource.value, quota_mode=state.mode.value, quota_stale=state.stale,
                      reason_expected=reason)
        if case == "A1-unknown-small" and not passed and refused is None and start_allowed:
            row["status"] = "POLICY_DIFFERENCE"
            row["observed"]["note"] = "existing small-work allowance; Pilot.2 proposes stricter admission"
        rows.append(row)
    return rows


def admission_case(root):
    store = AccountAdmissionStore(root / "admission", clock=lambda: NOW)
    barrier = threading.Barrier(2, timeout=5)

    def try_claim(run):
        barrier.wait()
        try:
            return store.acquire(
                account_id="synthetic-one", project_instance_id="instance-" + run,
                project_id="project-" + run, run_id=run, lease_owner="owner-" + run,
            )
        except QuotaAdmissionError:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(try_claim, ["run-a", "run-b"]))
    owners = [item for item in results if item is not None]
    current = store.get("synthetic-one")
    one = len(owners) == 1 and current == owners[0]
    for owner in owners:
        if store.get("synthetic-one") == owner:
            store.release(owner)
    empty = store.get("synthetic-one") is None
    return outcome("A2", one and empty, acquired=len(owners), denied=2-len(owners), lease_remaining=not empty)


def identity_case():
    def payload(identifier):
        return {
            "accountId": identifier, "ordinaryUsageAllowed": True,
            "rateLimits": {"limitId": "codex",
                "primary": {"usedPercent": 10, "windowDurationMins": 300},
                "secondary": {"usedPercent": 10, "windowDurationMins": 10080}},
            "rateLimitsByLimitId": None,
        }
    first = normalize_rate_limits(payload("synthetic-provider-a"), account="synthetic-logical", observed_at=NOW)
    second = normalize_rate_limits(payload("synthetic-provider-b"), account="synthetic-logical", observed_at=NOW)
    # Distinct raw identifiers must not become indistinguishable. Distinguishability
    # alone would still NOT prove a same-session identity check at worker dispatch.
    distinguishable = digest(first) != digest(second)
    return {
        "case": "A3-normalization",
        "status": "NOT_PROVEN" if distinguishable else "GAP",
        "observed": {"distinct_raw_ids": True, "normalized_digest_equal": not distinguishable,
                     "worker_session_binding_tested": False, "actual_account_id_values_recorded": False},
    }


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def catalog(prior):
    def profile(identifier, code):
        return {"id": identifier, "commands": [
            {"id": "prior-required", "argv": [sys.executable, "-c", code], "required": True},
            {"id": "selected-required", "argv": [sys.executable, "-c", GOOD], "required": True}]}
    return {"default_profile": "default", "profiles": {
        "default": profile("default", prior), "T202": profile("T202", prior),
        "T203": profile("T203", prior)}}


def write_catalog(repo, prior):
    (repo / "projectctl.verification.yaml").write_text(yaml.safe_dump(catalog(prior)), encoding="utf-8")


def make_repo(root):
    repo = root / "repo"
    repo.mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "Synthetic Pilot")
    git(repo, "config", "user.email", "synthetic@example.invalid")
    initialize_project(repo)
    config_path = repo / ".projectctl/config.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    config["scope_governance"]["mode"] = "required"
    config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
    (repo / ".gitignore").write_text(".projectctl/\n", encoding="utf-8")
    for path in ("domain.py", "parser.py", "validation.py"):
        (repo / path).write_text("value = 1\n", encoding="utf-8")
    scope = {"tasks": {}}
    for task_id, output in [("T202", "parser.py"), ("T203", "validation.py")]:
        scope["tasks"][task_id] = {"task_id": task_id, "inputs": [{"path": "domain.py", "kind": "exact"}],
                                   "writes": [{"path": output, "kind": "exact"}]}
    (repo / "projectctl.scope.yaml").write_text(yaml.safe_dump(scope), encoding="utf-8")
    write_catalog(repo, RED)
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "synthetic seed")
    return repo


def capabilities():
    yes = CapabilitySupport(runtime=CapabilityState.SUPPORTED, adapter=CapabilityState.SUPPORTED)
    return WorkerCapabilities(
        probe_kind="synthetic",
        runtime=WorkerRuntimeDescriptor(provider="codex", sdk_name="synthetic",
            sdk_version="0", runtime_name="synthetic", runtime_version="0",
            adapter_name="synthetic", adapter_version="0", observed_at=NOW),
        modes={WorkerMode.DEFAULT: yes},
        permissions=PermissionCapabilities(
            sandboxes={ExecutionSandboxMode.WORKSPACE_WRITE: yes},
            approvals={ApprovalPolicy.DENY_ALL: yes}),
        structured_output=yes,
    )


def plan_for(repo, selected):
    config, state, snap = load_project_config(repo), load_project_state(repo), quota()
    tasks = TaskSnapshot(provider="synthetic", captured_at=NOW, tasks=[
        task("T201", status=TaskStatus.DONE),
        task("T202", status=TaskStatus.READY if selected == "T202" else TaskStatus.BLOCKED, dependencies=["T201"]),
        task("T203", status=TaskStatus.READY if selected == "T203" else TaskStatus.BLOCKED, dependencies=["T201"]),
    ])
    decision = SchedulerService().decide(config=config, tasks=tasks, quota=snap, project_state=state, now=NOW)
    require(decision.selected_task_id == selected, "synthetic scheduler did not select expected task")
    fake = SimpleNamespace(version_capabilities=capabilities)
    with (
        patch.object(execution, "collect_scheduling_bundle", return_value=SchedulingBundle(config, tasks, snap, state, decision)),
        patch.object(execution, "_adapter_for_provider", return_value=fake),
    ):
        return execution.build_next_execution_bundle(repo, requested_strategy=WorkerStrategyKind.DIRECT,
                                                     expected_task_id=selected)


def profile_selection_case(repo):
    plans = [plan_for(repo, identifier).plan for identifier in ("T202", "T203")]
    explicit = {identifier: resolve_verification_profile(repo, identifier).profile.id for identifier in ("T202", "T203")}
    observed = {plan.task_id: resolve_verification_profile(repo, plan.verification_profile).profile.id for plan in plans}
    return outcome("V1", observed == explicit, requested_by_experiment=explicit, actual_planner=observed,
                   note="named catalog exists; task-to-profile binding is the gate under test")


def verify_case(root, case, *, change_policy=False, protected_write=False):
    repo = make_repo(root)
    bundle = plan_for(repo, "T202")
    plan = bundle.plan
    base = plan.base_commit
    original = resolve_verification_profile(repo, plan.verification_profile)
    run_id = "run-synthetic"
    branch = "projectctl/run/" + run_id
    worktree = WorktreeManager(repo).create(worktree_id=run_id, branch_name=branch, base_commit=base).path
    (worktree / "parser.py").write_text("value = 2\n", encoding="utf-8")
    if protected_write:
        (worktree / "projectctl.verification.yaml").write_text("not authorized\n", encoding="utf-8")
    run_dir = repo / ".projectctl/runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    worker_result = WorkerResult(run_id=run_id, task_id=plan.task_id, status=WorkerResultStatus.IMPLEMENTED,
                                 summary="synthetic fixture only", worker_thread_id="synthetic", completed_at=NOW)
    (run_dir / "execution-plan.json").write_text(plan.model_dump_json(), encoding="utf-8")
    (run_dir / "worker-result.json").write_text(worker_result.model_dump_json(), encoding="utf-8")
    persist_execution_input(run_dir / "execution-input-manifest.json", bundle.execution_input)
    store = RunStore(repo)
    store.create(RunManifest(run_id=run_id, task_id=plan.task_id, execution_plan_digest=digest(plan),
        status=RunStatus.VERIFYING, base_commit=base, branch_name=branch, worktree_id=run_id,
        worker=plan.worker, worker_thread_id="synthetic"), worktree_path=worktree, now=NOW)
    if change_policy:
        # Owner-side mutable policy, never a worker change; original Git base remains intact.
        write_catalog(repo, GOOD)
    current = resolve_verification_profile(repo, plan.verification_profile)
    require((original.profile_digest != current.profile_digest) == change_policy, "profile drift fixture invalid")
    # No canonical task provider exists in this synthetic run. Keep the actual
    # verification, Git candidate, lease and run-state logic; replace only reconciliation.
    with patch.object(verification, "reconcile_terminal_task", side_effect=lambda root, **kw: kw["store"].get(kw["run_id"])):
        try:
            result = verification.verify_run(repo, run_id)
        except VerificationError as exc:
            if not change_policy:
                raise
            record = store.get(run_id)
            # A generic failure is not proof of the specific proposed drift guard.
            return {"case": case, "status": "NOT_PROVEN", "observed": {
                "refused": type(exc).__name__, "original_digest": original.profile_digest,
                "current_digest": current.profile_digest, "candidate_created": record.candidate_commit is not None,
                "target_unchanged": git(repo, "rev-parse", "main") == base}}
    check_status = {check.id: check.status.value for check in result.verification.checks}
    target_unchanged = git(repo, "rev-parse", "main") == base
    require(target_unchanged, "synthetic verification changed integration target")
    require(store.get(run_id).lease_owner is None, "verification lease retained")
    candidate = result.record.candidate_commit is not None
    if protected_write:
        passed = result.record.status == RunStatus.BLOCKED_POLICY and not candidate and check_status.get("prior-required") == "skipped"
    elif change_policy:
        passed = not result.verification.overall_pass and not candidate
    else:
        passed = result.record.status == RunStatus.FAILED and not candidate and check_status.get("prior-required") == "failed"
    return outcome(case, passed, run_status=result.record.status.value, overall_pass=result.verification.overall_pass,
                   candidate_created=candidate, target_unchanged=target_unchanged,
                   original_digest=original.profile_digest, current_digest=current.profile_digest,
                   verified_digest=result.verification.profile_digest, checks=check_status,
                   execution_scope=bundle.execution_input.scope_governance_mode)


def run_probe():
    blocked_attempts = []
    rows = []
    def forbidden(*args, **kwargs):
        blocked_attempts.append("forbidden_provider_or_network")
        raise AssertionError("provider/network contact forbidden in P1-A")
    original_popen = subprocess.Popen
    def allowed_popen(args, *a, **kw):
        if not isinstance(args, (list, tuple)) or not args or kw.get("shell"):
            return forbidden()
        if args[0] != "git" and list(args) not in ([sys.executable, "-c", GOOD], [sys.executable, "-c", RED]):
            return forbidden()
        return original_popen(args, *a, **kw)

    with tempfile.TemporaryDirectory(prefix="projectctl-pilot2-p1a-") as directory, ExitStack() as stack:
        root = Path(directory).resolve()
        home = root / "home"
        home.mkdir()
        # Clear inherited Git repository/config authority; use only the temporary home.
        env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        env.update(HOME=str(home), PROJECTCTL_HOME=str(home / "ctl"), GIT_CONFIG_NOSYSTEM="1",
                   GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="")
        stack.enter_context(patch.dict(os.environ, env, clear=True))
        stack.enter_context(patch.object(CodexAppServerSession, "__enter__", side_effect=forbidden))
        for method in ("version_capabilities", "probe", "start", "resume"):
            stack.enter_context(patch.object(CodexWorkerAdapter, method, side_effect=forbidden))
        stack.enter_context(patch.object(socket.socket, "connect", side_effect=forbidden))
        stack.enter_context(patch.object(socket.socket, "connect_ex", side_effect=forbidden))
        stack.enter_context(patch.object(subprocess, "Popen", side_effect=allowed_popen))
        # Stop on unexpected harness errors; do not retry an exercise.
        try:
            rows.extend(quota_cases(root))
            rows.append(admission_case(root))
            rows.append(identity_case())
            rows.append(profile_selection_case(make_repo(root / "selection")))
            rows.append(verify_case(root / "baseline", "V3-prior-required"))
            rows.append(verify_case(root / "protected", "V3-protected-write", protected_write=True))
            rows.append(verify_case(root / "drift", "V2-profile-drift", change_policy=True))
        except Exception as exc:
            rows.append({"case": "probe", "status": "ERROR", "observed": {"error_type": type(exc).__name__, "message": str(exc)}})
    error = bool(blocked_attempts) or any(row["status"] == "ERROR" for row in rows)
    gap = any(row["status"] != "PASS" for row in rows)
    result = "PROBE_ERROR" if error else "P1_A_BLOCKED" if gap else "EXERCISED_GATES_PASS"
    return {"result": result, "projectctl_version": __version__, "provider_contact_attempts": len(blocked_attempts),
            "cases": rows, "scope": "synthetic predicates, logical admission, planner, verification; no start/resume or integration"}, 1 if error else 2 if gap else 0


if __name__ == "__main__":
    report, status = run_probe()
    print(json.dumps(report, indent=2, sort_keys=True))
    raise SystemExit(status)
