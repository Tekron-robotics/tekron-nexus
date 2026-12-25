import pytest

from app.task_engine import (
    approve_task, cancel_task, claim_task, complete_task, create_task,
    fail_task, get_task, heartbeat, init_task_db, list_tasks, task_events,
)


@pytest.fixture
def db_path(tmp_path):
    path = str(tmp_path / "tasks.db")
    init_task_db(path)
    return path


def test_idempotent_create_returns_same_task(db_path):
    first = create_task(db_path, title="Research buyers", objective="Find verified buyers",
                        idempotency_key="same-request")
    second = create_task(db_path, title="Research buyers", objective="Find verified buyers",
                         idempotency_key="same-request")
    assert first["id"] == second["id"]
    assert len(list_tasks(db_path)) == 1


def test_claim_heartbeat_and_evidence_based_completion(db_path):
    task = create_task(db_path, title="Build report", objective="Produce a cited report")
    claimed = claim_task(db_path, "worker-a")
    assert claimed["id"] == task["id"]
    assert claimed["status"] == "running"
    assert heartbeat(db_path, task["id"], "worker-a")
    with pytest.raises(ValueError):
        complete_task(db_path, task["id"], "worker-a", {"file": "report.md"}, "")
    assert complete_task(db_path, task["id"], "worker-a",
                         {"artifact": "report.md"}, "Artifact exists and citations validated")
    assert get_task(db_path, task["id"])["status"] == "completed"
    assert task_events(db_path, task["id"])[-1]["event_type"] == "task_completed"


def test_worker_identity_is_required_to_complete_or_heartbeat(db_path):
    task = create_task(db_path, title="Task", objective="Do task")
    claim_task(db_path, "worker-a")
    assert not heartbeat(db_path, task["id"], "worker-b")
    assert not complete_task(db_path, task["id"], "worker-b", {"ok": True}, "evidence")


def test_failure_requeues_only_within_retry_budget(db_path):
    task = create_task(db_path, title="Retry task", objective="Test bounded retry", max_attempts=2)
    claim_task(db_path, "worker-a")
    assert fail_task(db_path, task["id"], "worker-a", "temporary issue", retryable=True)
    assert get_task(db_path, task["id"])["status"] == "queued"
    claimed = claim_task(db_path, "worker-b")
    assert claimed["id"] == task["id"]
    assert fail_task(db_path, task["id"], "worker-b", "second issue", retryable=True)
    assert get_task(db_path, task["id"])["status"] == "failed"


def test_cancel_task_is_terminal(db_path):
    task = create_task(db_path, title="Cancel task", objective="Stop safely")
    assert cancel_task(db_path, task["id"])
    assert not cancel_task(db_path, task["id"])
    assert claim_task(db_path, "worker-a") is None


def test_approval_required_tasks_are_not_claimed_until_approved(db_path):
    task = create_task(db_path, title="Send offer", objective="Prepare an offer",
                       requires_approval=True)
    assert claim_task(db_path, "worker-a") is None
    assert get_task(db_path, task["id"])["status"] == "waiting_for_approval"
    assert approve_task(db_path, task["id"], "owner")
    assert get_task(db_path, task["id"])["status"] == "queued"
    assert claim_task(db_path, "worker-a")["id"] == task["id"]
