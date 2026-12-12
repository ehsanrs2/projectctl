"""Regression for imported tasks rejected at quota gates after scheduling."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from projectctl.application import execution
from projectctl.core.digest import digest
from projectctl.core.enums import ResourceClass, RunTerminalReason, TaskType
from projectctl.integrations.beads.task_store import BeadsTaskStore
from projectctl.quota.checkpointing import evaluate_checkpoint
from projectctl.quota.manager import QuotaManager
from projectctl.scheduler.eligibility import evaluate_eligibility
from projectctl.schemas.config import QuotaPolicy
from projectctl.schemas.quota import QuotaSnapshot, QuotaWindow


NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    "task_type,declared,five,weekly,stale,ordinary,effective,allowed",
    [
        (TaskType.TASK, ResourceClass.UNKNOWN, .97, .85, False, True, ResourceClass.MEDIUM, True),
        (TaskType.TASK, ResourceClass.UNKNOWN, .27, .85, False, True, ResourceClass.MEDIUM, False),
        (TaskType.TASK, ResourceClass.UNKNOWN, .97, .17, False, True, ResourceClass.MEDIUM, False),
        (TaskType.TASK, ResourceClass.UNKNOWN, .97, .85, True, True, ResourceClass.MEDIUM, False),
        (TaskType.TASK, ResourceClass.UNKNOWN, .97, .85, False, False, ResourceClass.MEDIUM, False),
        (TaskType.TASK, ResourceClass.UNKNOWN, None, None, False, None, ResourceClass.MEDIUM, False),
        (TaskType.CHORE, ResourceClass.UNKNOWN, .20, .45, False, True, ResourceClass.SMALL, True),
        (TaskType.RESEARCH, ResourceClass.UNKNOWN, .35, .85, False, True, ResourceClass.LARGE, False),
        (TaskType.CHORE, ResourceClass.LARGE, .35, .85, False, True, ResourceClass.LARGE, False),
        (TaskType.RESEARCH, ResourceClass.SMALL, .20, .45, False, True, ResourceClass.SMALL, True),
    ],
)
def test_imported_task_quota_is_consistent_across_execution_boundaries(
    tmp_path, monkeypatch, task_type, declared, five, weekly,
    stale, ordinary, effective, allowed,
):
    # Exercise the actual Beads normalization: generic imported tasks have
    # UNKNOWN resource metadata. Inference is policy, not a task-store write.
    task_id = "mdcheck-test"
    store = BeadsTaskStore(tmp_path, client=object())
    task = store._normalize(
        {"id": task_id, "title": "Imported task", "issue_type": "task", "status": "open"},
        ready_ids={task_id},
    )
    assert task.resource_class == ResourceClass.UNKNOWN
    assert task.type == TaskType.TASK
    task = task.model_copy(update={"type": task_type, "resource_class": declared})

    policy = QuotaPolicy()
    snapshot = QuotaSnapshot(
        provider="codex_app_server",
        account=policy.account,
        observed_at=NOW - timedelta(seconds=901 if stale else 0),
        five_hour=QuotaWindow(remaining_ratio=five),
        weekly=QuotaWindow(remaining_ratio=weekly),
        ordinary_usage_allowed=ordinary,
    )
    config = SimpleNamespace(quota=policy)
    manager = QuotaManager(policy)
    state = manager.state(snapshot, now=NOW)

    scheduler = evaluate_eligibility(
        task, tasks_by_id={task_id: task},
        quota_manager=manager, quota_state=state,
    )
    assert scheduler.eligible is allowed

    monkeypatch.setattr(execution, "utc_now", lambda: NOW)
    monkeypatch.setattr(execution, "load_project_config", lambda root: config)
    monkeypatch.setattr(execution, "read_current_quota", lambda account: snapshot)
    monkeypatch.setattr(
        execution, "task_store_for_project",
        lambda root: SimpleNamespace(get=lambda identifier: task),
    )

    expected = None if allowed else RunTerminalReason.QUOTA_EXHAUSTED
    evidence = {}
    assert execution._prepare_quota_reason(
        tmp_path, task_id, rejection_evidence=evidence
    ) == expected
    if allowed:
        assert evidence == {}
    else:
        assert evidence["quota_snapshot_digest"] == digest(snapshot)
        assert evidence["quota_policy_digest"] == digest(policy)
        assert evidence["declared_resource"] == declared.value
        assert evidence["effective_resource"] == effective.value
        assert evidence["requirement"] == getattr(
            policy.resource_requirements, effective.value
        ).model_dump(mode="json")
        assert evidence["quota_stale"] is stale
        assert evidence["eligible"] is (None if stale else False)
        assert evidence["evaluated_at"] == NOW.isoformat()
        assert evidence["snapshot_age_seconds"] == (901 if stale else 0)
        if stale:
            assert evidence["reason"] == "quota_stale"
        elif ordinary is False:
            assert evidence["reason"] == "ordinary_usage_denied"
        elif five is None or weekly is None:
            assert evidence["reason"] == "quota_unknown"
        else:
            assert evidence["reason"] == "quota_insufficient"

    # Legacy plan validation must preserve its base/context checks while
    # applying the same resource inference after those checks succeed.
    plan = SimpleNamespace(
        task_id=task_id, integration_target_ref="main",
        base_commit="abcdef1", task_snapshot_digest="tasks",
        project_state_digest="state",
    )
    monkeypatch.setattr(execution, "resolve_commit", lambda *args: plan.base_commit)
    monkeypatch.setattr(
        execution, "capture_task_snapshot",
        lambda *args, **kwargs: SimpleNamespace(tasks=[task]),
    )
    monkeypatch.setattr(execution, "semantic_task_snapshot_digest", lambda value: "tasks")
    monkeypatch.setattr(execution, "load_project_state", lambda *args, **kwargs: object())
    monkeypatch.setattr(execution, "semantic_project_state_digest", lambda value: "state")
    assert execution._validate_plan_inputs(tmp_path, plan) == expected

    _, _, worker_state, eligible = execution._evaluate_current_worker_quota(tmp_path, task)
    # Start/resume separately reject stale snapshots even when the underlying
    # manager would admit a smaller class under the unknown-quota policy.
    assert (not worker_state.stale and eligible) is allowed

    monitor = execution._quota_monitor(tmp_path, task)
    assert monitor.resource_class == effective
    checkpoint = evaluate_checkpoint(
        policy=policy, resource_class=monitor.resource_class,
        snapshot=snapshot, now=NOW,
    )
    assert (checkpoint is None) is allowed
    assert task.resource_class == declared
