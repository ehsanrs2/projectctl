from pathlib import Path

from projectctl.core.enums import TaskStatus, TaskType
from projectctl.integrations.beads.task_store import BeadsTaskStore


class FakeClient:
    def list_all(self):
        return [
            {"id": "bd-a", "title": "A", "status": "open", "priority": 1, "issue_type": "task", "created_at": "2026-09-30T08:00:00Z", "labels": ["milestone:M0.5"]},
            {"id": "bd-b", "title": "B", "status": "open", "priority": 2, "issue_type": "bug", "created_at": "2026-09-30T08:01:00Z", "labels": ["milestone:M0.4", "milestone:M0.5"]},
        ]

    def list_ready(self):
        return [{"id": "bd-a", "title": "A", "status": "open", "priority": 1, "issue_type": "task"}]

    def list_blocked(self):
        return [{"id": "bd-b", "title": "B", "status": "open", "priority": 2, "issue_type": "bug", "blocked_by": [{"id": "bd-a"}]}]

    def show(self, issue_id):
        return next(item for item in self.list_all() if item["id"] == issue_id)

    def version(self):
        return "bd version 1.2.2"


def test_beads_task_store_normalizes_ready_blocked_and_priority(tmp_path: Path):
    store = BeadsTaskStore(tmp_path, client=FakeClient())
    tasks = {task.id: task for task in store.list_all()}
    assert tasks["bd-a"].status == TaskStatus.READY
    assert tasks["bd-a"].type == TaskType.TASK
    assert tasks["bd-a"].priority == 8
    assert tasks["bd-a"].milestone == "M0.5"
    assert tasks["bd-b"].status == TaskStatus.BLOCKED
    assert tasks["bd-b"].type == TaskType.BUG
    assert tasks["bd-b"].dependencies == ["bd-a"]
    assert tasks["bd-b"].milestone is None
    assert any("Multiple explicit milestone labels" in note for note in tasks["bd-b"].normalization_notes)
    assert tasks["bd-a"].blocks == ["bd-b"]


def test_task_snapshot_source_revision_is_stable(tmp_path: Path):
    store = BeadsTaskStore(tmp_path, client=FakeClient())
    first = store.snapshot()
    second = store.snapshot()
    assert first.source_revision == second.source_revision


def test_full_beads_inventory_keeps_completed_predecessors(tmp_path, monkeypatch):
    from datetime import datetime, timezone

    from projectctl.integrations.beads.client import BeadsClient
    from projectctl.scheduler.service import SchedulerService
    from projectctl.schemas.config import ProjectConfig, ProjectIdentity
    from projectctl.schemas.quota import QuotaSnapshot, QuotaWindow

    now = datetime(2026, 12, 14, tzinfo=timezone.utc)
    completed = {
        "id": "bd-a", "title": "Foundation", "status": "closed",
        "issue_type": "task",
    }
    successor = {
        "id": "bd-b", "title": "Discovery", "status": "open",
        "issue_type": "task",
        "dependencies": [{"depends_on_id": "bd-a", "type": "blocks"}],
    }
    # More than the default 50 results, with the closed dependency at the end.
    rows = [successor] + [
        {"id": f"bd-other-{i}", "status": "deferred", "issue_type": "task"}
        for i in range(55)
    ] + [completed]

    client = BeadsClient(tmp_path, executable="bd")

    def run(args, *, expect_json=True):
        if args[0] == "list":
            result = rows if "--all" in args else rows[:-1]
            if "--limit" not in args or args[args.index("--limit") + 1] != "0":
                result = result[:50]
            return result
        if args[0] == "ready":
            return [successor]
        if args[0] == "blocked":
            return []
        if args[:2] == ["show", "bd-a"]:
            return [completed]
        raise AssertionError(f"Unexpected Beads command: {args}")

    monkeypatch.setattr(client, "_run", run)
    monkeypatch.setattr(client, "version", lambda: "bd version 1.3.1")
    store = BeadsTaskStore(tmp_path, client=client)
    snapshot = store.snapshot()
    tasks = {task.id: task for task in snapshot.tasks}
    assert len(tasks) == len(rows)
    assert tasks["bd-a"].status == store.get("bd-a").status == TaskStatus.DONE
    assert tasks["bd-b"].dependencies == ["bd-a"]
    assert tasks["bd-a"].blocks == ["bd-b"]

    config = ProjectConfig(project=ProjectIdentity(id="pilot"))
    quota = QuotaSnapshot(
        provider="test", account=config.quota.account, observed_at=now,
        five_hour=QuotaWindow(remaining_ratio=0.9),
        weekly=QuotaWindow(remaining_ratio=0.9),
        ordinary_usage_allowed=True,
    )
    scheduler = SchedulerService()
    decision = scheduler.decide(config=config, tasks=snapshot, quota=quota, now=now)
    assert decision.selected_task_id == "bd-b"
    # Missing predecessors must still fail closed, not be treated as done.
    missing = snapshot.model_copy(update={
        "tasks": [task for task in snapshot.tasks if task.id != "bd-a"],
    })
    decision = scheduler.decide(config=config, tasks=missing, quota=quota, now=now)
    assert decision.selected_task_id is None
