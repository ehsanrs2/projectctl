import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from projectctl.core.digest import digest
from projectctl.core.enums import (
    ApprovalPolicy,
    CheckpointReason,
    ExecutionSandboxMode,
    ModelProfile,
    QuotaMode,
    NetworkPolicy,
    ReasoningLevel,
    WorkerStrategyKind,
)
from projectctl.core.errors import CapabilityMismatchError
from projectctl.schemas.execution import (
    ExecutionPolicy,
    WorkerCheckpoint,
    WorkerOutputPayload,
    WorkerRequest,
)
from projectctl.schemas.quota import QuotaSnapshot, QuotaWindow
from projectctl.schemas.run import WorkerDescriptor
from projectctl.workers.codex.adapter import CodexBindings, CodexWorkerAdapter

NOW = datetime(2026, 10, 3, 6, 0, tzinfo=timezone.utc)


class Approval:
    deny_all = "deny-all"
    auto_review = "auto-review"


class Sandbox:
    read_only = "read-only"
    workspace_write = "workspace-write"


class ExternalMessage:
    def __init__(self, *, tool_name, namespace, content):
        self.tool_name = tool_name
        self.namespace = namespace
        self.content = content


class FakeConfig:
    def __init__(self, **kwargs):
        self.kwargs = kwargs


def assert_strict_output_schema(schema):
    """Check all objects, including definitions referenced by array items."""
    if isinstance(schema, dict):
        if schema.get("type") == "object" or "properties" in schema:
            properties = schema["properties"]
            assert schema.get("additionalProperties") is False
            required = schema.get("required")
            assert isinstance(required, list)
            assert len(required) == len(properties)
            assert set(required) == set(properties)
        for value in schema.values():
            assert_strict_output_schema(value)
    elif isinstance(schema, list):
        for value in schema:
            assert_strict_output_schema(value)


class FakeThread:
    def __init__(self, owner):
        self.owner = owner
        self.id = "thr-test"

    def run(self, message, **kwargs):
        assert_strict_output_schema(kwargs["output_schema"])
        self.owner.run_message = message
        self.owner.run_kwargs = kwargs
        return SimpleNamespace(
            status=SimpleNamespace(value="completed"),
            final_response=json.dumps(
                {
                    "status": "implemented",
                    "summary": "implemented safely",
                    "blockers": [],
                    "requested_permissions": [],
                    "suggested_verification": ["pytest"],
                }
            ),
        )


class FakeCodex:
    last = None

    def __init__(self, *, config):
        self.config = config
        self.thread_kwargs = None
        self.run_kwargs = None
        self.run_message = None
        self.metadata = SimpleNamespace(
            serverInfo=SimpleNamespace(version="0.160.0")
        )
        FakeCodex.last = self

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def thread_start(self, **kwargs):
        self.thread_kwargs = kwargs
        return FakeThread(self)


def bindings():
    return CodexBindings(
        Codex=FakeCodex,
        CodexConfig=FakeConfig,
        ApprovalMode=Approval,
        Sandbox=Sandbox,
        ExternalMessage=ExternalMessage,
        sdk_version="0.160.0",
    )


def request(strategy=WorkerStrategyKind.DIRECT, sandbox=ExecutionSandboxMode.WORKSPACE_WRITE):
    return WorkerRequest(
        run_id="run-1",
        task_id="t1",
        base_commit="abcdef1",
        branch_name="projectctl/run/run-1",
        worktree_id="run-1",
        execution_plan_digest="plan",
        capability_snapshot_digest="caps",
        strategy_decision_digest="strategy",
        strategy=strategy,
        context_manifest=".projectctl/runs/run-1/context-manifest.json",
        context_manifest_digest="ctx",
        context_sources=["AGENTS.md", "docs/PROJECT.md"],
        worker=WorkerDescriptor(
            provider="codex",
            model_profile=ModelProfile.BALANCED,
            reasoning=ReasoningLevel.MEDIUM,
        ),
        execution_policy=ExecutionPolicy(
            sandbox=sandbox,
            network=NetworkPolicy.DISABLED,
            approval=ApprovalPolicy.DENY_ALL,
        ),
        objective="Implement t1",
    )


def test_codex_output_schema_requires_every_response_field():
    original = WorkerOutputPayload.model_json_schema()
    schema = CodexWorkerAdapter._output_schema()
    assert_strict_output_schema(schema)
    assert set(schema["required"]) == {
        "status", "summary", "blockers", "requested_permissions",
        "suggested_verification",
    }
    # Preserve the exact existing property types, enum, min lengths and nested
    # permission contract, as well as local default/legacy parsing semantics.
    assert schema == {**original, "required": list(original["properties"])}
    assert WorkerOutputPayload.model_json_schema() == original
    assert set(original["required"]) == {"status", "summary"}
    legacy = WorkerOutputPayload.model_validate(
        {"status": "implemented", "summary": "done"}
    )
    assert legacy.blockers == legacy.requested_permissions == legacy.suggested_verification == []
    complete = WorkerOutputPayload.model_validate({
        "status": "blocked",
        "summary": "requires a decision",
        "blockers": ["missing input"],
        "requested_permissions": [{"capability": "read", "reason": "need input"}],
        "suggested_verification": [],
    })
    assert complete.requested_permissions[0].capability == "read"


def test_codex_adapter_uses_fail_closed_sdk_controls(tmp_path: Path):
    adapter = CodexWorkerAdapter(bindings_loader=bindings)
    result = adapter.start(request(), workspace=tmp_path)

    instance = FakeCodex.last
    assert result.status.value == "implemented"
    assert result.worker_thread_id == "thr-test"
    assert instance.config.kwargs["config_overrides"] == (
        "sandbox_workspace_write.network_access=false",
    )
    assert instance.thread_kwargs["approval_mode"] == Approval.deny_all
    assert instance.thread_kwargs["sandbox"] == Sandbox.workspace_write
    assert instance.thread_kwargs["ephemeral"] is False
    assert instance.thread_kwargs["config"]["sandbox_workspace_write"]["network_access"] is False
    assert instance.run_kwargs["approval_mode"] == Approval.deny_all
    assert instance.run_kwargs["sandbox"] == Sandbox.workspace_write
    assert instance.run_kwargs["output_schema"]["additionalProperties"] is False
    assert instance.run_message.tool_name == "projectctl_task"
    assert "AGENTS.md" in instance.run_message.content


def test_review_uses_read_only_sandbox(tmp_path: Path):
    adapter = CodexWorkerAdapter(bindings_loader=bindings)
    adapter.start(
        request(
            strategy=WorkerStrategyKind.REVIEW,
            sandbox=ExecutionSandboxMode.READ_ONLY,
        ),
        workspace=tmp_path,
    )
    assert FakeCodex.last.thread_kwargs["sandbox"] == Sandbox.read_only


@pytest.mark.parametrize(
    "strategy",
    [WorkerStrategyKind.PLAN_THEN_EXECUTE, WorkerStrategyKind.GOAL],
)
def test_native_plan_and_goal_fail_closed_until_stable_adapter_exists(
    tmp_path: Path, strategy
):
    adapter = CodexWorkerAdapter(bindings_loader=bindings)
    with pytest.raises(CapabilityMismatchError, match="not available"):
        adapter.start(request(strategy=strategy), workspace=tmp_path)


class FakeTurn:
    def __init__(self):
        self.id = "turn-test"
        self.interrupted = False

    def interrupt(self):
        self.interrupted = True
        return SimpleNamespace()

    def run(self):
        return SimpleNamespace(
            status=SimpleNamespace(value="interrupted"),
            final_response=None,
        )


class CheckpointThread(FakeThread):
    def turn(self, message, **kwargs):
        assert_strict_output_schema(kwargs["output_schema"])
        self.owner.run_message = message
        self.owner.run_kwargs = kwargs
        self.owner.turn = FakeTurn()
        return self.owner.turn


class CheckpointCodex(FakeCodex):
    def thread_start(self, **kwargs):
        self.thread_kwargs = kwargs
        return CheckpointThread(self)

    def thread_resume(self, thread_id, **kwargs):
        self.resumed_thread_id = thread_id
        self.thread_kwargs = kwargs
        return FakeThread(self)


def checkpoint_bindings():
    base = bindings()
    return CodexBindings(
        Codex=CheckpointCodex,
        CodexConfig=base.CodexConfig,
        ApprovalMode=base.ApprovalMode,
        Sandbox=base.Sandbox,
        ExternalMessage=base.ExternalMessage,
        sdk_version=base.sdk_version,
    )


class FakeCheckpointMonitor:
    def __init__(self):
        self.decision = None

    def start(self, callback):
        quota = QuotaSnapshot(
            provider="test",
            account="acct",
            observed_at=NOW,
            five_hour=QuotaWindow(),
            weekly=QuotaWindow(),
        )
        self.decision = SimpleNamespace(
            reason=CheckpointReason.QUOTA_BELOW_TASK_REQUIREMENT,
            snapshot=quota,
            snapshot_digest=digest(quota),
            state=SimpleNamespace(mode=QuotaMode.CONSERVATION, stale=False),
        )
        callback(self.decision)
        return self

    def stop(self):
        return None

    def assert_healthy(self):
        return None


def test_codex_adapter_interrupts_turn_into_worker_checkpoint(tmp_path: Path):
    adapter = CodexWorkerAdapter(bindings_loader=checkpoint_bindings)
    result = adapter.start(
        request(),
        workspace=tmp_path,
        checkpoint_monitor=FakeCheckpointMonitor(),
    )

    assert isinstance(result, WorkerCheckpoint)
    assert result.worker_thread_id == "thr-test"
    assert result.worker_turn_id == "turn-test"
    assert result.worker_request_digest == digest(request())
    assert result.reason == CheckpointReason.QUOTA_BELOW_TASK_REQUIREMENT
    assert CheckpointCodex.last.turn.interrupted is True


def test_codex_adapter_resumes_same_thread_after_checkpoint(tmp_path: Path):
    adapter = CodexWorkerAdapter(bindings_loader=checkpoint_bindings)
    req = request()
    checkpoint = WorkerCheckpoint(
        run_id=req.run_id,
        task_id=req.task_id,
        worker_thread_id="thr-original",
        worker_turn_id="turn-old",
        worktree_id=req.worktree_id,
        base_commit=req.base_commit,
        branch_name=req.branch_name,
        context_manifest_digest=req.context_manifest_digest,
        worker_request_digest=digest(req),
        reason=CheckpointReason.QUOTA_CRITICAL,
        quota_snapshot=QuotaSnapshot(
            provider="test",
            account="acct",
            observed_at=NOW,
            five_hour=QuotaWindow(),
            weekly=QuotaWindow(),
        ),
        quota_snapshot_digest=digest(
            QuotaSnapshot(
                provider="test",
                account="acct",
                observed_at=NOW,
                five_hour=QuotaWindow(),
                weekly=QuotaWindow(),
            )
        ),
        quota_mode=QuotaMode.CRITICAL,
        quota_stale=False,
        checkpoint_at=NOW,
    )

    result = adapter.resume(checkpoint, req, workspace=tmp_path)

    assert result.status.value == "implemented"
    assert CheckpointCodex.last.resumed_thread_id == "thr-original"
    assert CheckpointCodex.last.run_message.tool_name == "projectctl_checkpoint_resume"


@pytest.mark.parametrize(
    "prepared_version,reported_version,expected_version,same_digest",
    [
        ("0.160.0", "0.160.0", "0.160.0", True),
        (
            "0.160.0",
            "0.160.0 (Ubuntu 24.4.0; x86_64) Konsole/230805 (projectctl; 0.41.0)",
            "0.160.0",
            True,
        ),
        (
            "0.160.0",
            "0.161.0 (Ubuntu 24.4.0; x86_64) Konsole/230805 (projectctl; 0.41.0)",
            "0.161.0",
            False,
        ),
        (
            "0.160.0",
            "0.160.0-rc.1 (Ubuntu 24.4.0; x86_64) Konsole/230805 (projectctl; 0.41.0)",
            "0.160.0-rc.1",
            False,
        ),
        (
            "0.160.0",
            "0.160.0+build.2 (Ubuntu 24.4.0; x86_64) Konsole/230805 (projectctl; 0.41.0)",
            "0.160.0+build.2",
            False,
        ),
        ("0.160.0", "0.160.0 unexpected suffix", "0.160.0 unexpected suffix", False),
        ("0.160.0", "unrecognized runtime 0.160.0", "unrecognized runtime 0.160.0", False),
    ],
)
def test_live_probe_preserves_real_version_drift_but_not_agent_decoration(
    monkeypatch, prepared_version, reported_version, expected_version, same_digest,
):
    from dataclasses import replace
    from projectctl.workers.capability_digest import effective_capability_digest
    from projectctl.workers.codex import capabilities

    monkeypatch.setattr(
        capabilities, "_package_version",
        lambda name: {
            "openai-codex": "0.160.0",
            "openai-codex-cli-bin": prepared_version,
        }.get(name),
    )

    class DecoratedCodex(FakeCodex):
        def __init__(self, *, config):
            super().__init__(config=config)
            self.metadata = SimpleNamespace(
                serverInfo=SimpleNamespace(version=reported_version)
            )

        def thread_start(self, **kwargs):
            pytest.fail("A capability probe must not create a worker thread")

    adapter = CodexWorkerAdapter(
        bindings_loader=lambda: replace(bindings(), Codex=DecoratedCodex)
    )
    before = adapter.version_capabilities()
    after = adapter.probe()

    assert before.runtime.runtime_version == prepared_version
    assert after.runtime.runtime_version == expected_version
    assert (
        effective_capability_digest(before) == effective_capability_digest(after)
    ) is same_digest


@pytest.mark.parametrize(
    "terminal",
    [
        "gnome-terminal",
        "gnome-terminal/3.50",
        "Konsole/230805",
        "unknown",
        "dumb",
        "xterm-256color",
        "WindowsTerminal",
        "WezTerm/2024.2",
        "vscode/1.86.0",
    ],
)
@pytest.mark.parametrize("client_suffix", ["", " (projectctl; 0.41.0)"])
@pytest.mark.parametrize(
    "runtime_version",
    ["0.160.0", "0.161.0", "0.160.0-rc.1", "0.160.0+build.2"],
)
def test_live_probe_terminal_variants(
    monkeypatch, terminal, client_suffix, runtime_version,
):
    # Exercise complete adapter probe/digest parity, not merely a regex.
    from dataclasses import replace
    from projectctl.workers.capability_digest import effective_capability_digest
    from projectctl.workers.codex import capabilities

    monkeypatch.setattr(
        capabilities, "_package_version",
        lambda name: {
            "openai-codex": "0.160.0",
            "openai-codex-cli-bin": "0.160.0",
        }.get(name),
    )
    reported = (
        f"{runtime_version} (Ubuntu 24.4.0; x86_64) "
        f"{terminal}{client_suffix}"
    )

    class DecoratedCodex(FakeCodex):
        def __init__(self, *, config):
            super().__init__(config=config)
            self.metadata = SimpleNamespace(
                serverInfo=SimpleNamespace(version=reported)
            )

        def thread_start(self, **kwargs):
            pytest.fail("A capability probe must not create a worker thread")

    adapter = CodexWorkerAdapter(
        bindings_loader=lambda: replace(bindings(), Codex=DecoratedCodex)
    )
    before = adapter.version_capabilities()
    after = adapter.probe()
    assert after.runtime.runtime_version == runtime_version
    assert (
        effective_capability_digest(before) == effective_capability_digest(after)
    ) is (runtime_version == "0.160.0")


@pytest.mark.parametrize(
    "reported",
    [
        "0.160.0 unexpected suffix",
        "0.160.0 (Ubuntu 24.4.0; x86_64) gnome-terminal/",
        "0.160.0 (Ubuntu 24.4.0; x86_64) /3.50",
        "0.160.0 (Ubuntu 24.4.0; x86_64) gnome-terminal extra",
        "0.160.0 (Ubuntu 24.4.0; x86_64) gnome-terminal (projectctl; 0.41.0) extra",
        "0.160.0 (Ubuntu 24.4.0; x86_64) gnome-terminal\n",
    ],
)
def test_unknown_handshake_format_stays_distinct(reported):
    from projectctl.workers.codex.adapter import _runtime_version

    metadata = SimpleNamespace(serverInfo=SimpleNamespace(version=reported))
    assert _runtime_version(metadata) == reported
