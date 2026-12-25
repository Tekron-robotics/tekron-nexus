import pytest

from app.task_engine import (
    approve_task, cancel_task, claim_task, complete_task, create_task,
    fail_task, get_task, heartbeat, init_task_db, list_tasks, task_events, connect, pause_task, resume_task,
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


def test_expired_worker_lease_recovers_after_worker_restart(db_path):
    task = create_task(db_path, title="Recover task", objective="Recover after a worker restart")
    first_claim = claim_task(db_path, "worker-before-restart")
    assert first_claim["id"] == task["id"]
    with connect(db_path) as con:
        con.execute(
            "UPDATE nexus_tasks SET lease_until=? WHERE id=?",
            ("2000-01-01T00:00:00+00:00", task["id"]),
        )

    recovered = claim_task(db_path, "worker-after-restart")
    assert recovered["id"] == task["id"]
    assert recovered["status"] == "running"
    assert recovered["attempts"] == 2
    events = task_events(db_path, task["id"])
    assert any(event["event_type"] == "lease_expired" for event in events)


def test_pause_revokes_worker_lease_and_resume_requeues(db_path):
    task = create_task(db_path, title="Pause task", objective="Pause and resume safely")
    claimed = claim_task(db_path, "worker-a")
    assert claimed["id"] == task["id"]
    assert pause_task(db_path, task["id"])
    assert get_task(db_path, task["id"])["status"] == "paused"
    assert not heartbeat(db_path, task["id"], "worker-a")
    assert not complete_task(db_path, task["id"], "worker-a", {"output": "late"}, "evidence")
    assert claim_task(db_path, "worker-b") is None

    assert resume_task(db_path, task["id"])
    resumed = claim_task(db_path, "worker-b")
    assert resumed["id"] == task["id"]
    assert resumed["status"] == "running"
    event_types = [event["event_type"] for event in task_events(db_path, task["id"])]
    assert "task_paused" in event_types
    assert "task_resumed" in event_types
