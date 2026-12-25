"""Durable, restart-safe task primitives for TEKRON NEXUS.

This module intentionally has no model-provider dependency. A deterministic/mock
worker can exercise the lifecycle before external agent adapters are enabled.
"""
import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any


STATES = {
    "queued", "planning", "running", "waiting_for_approval", "paused",
    "verifying", "completed", "failed", "cancelled",
}
TERMINAL = {"completed", "failed", "cancelled"}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect(db_path: str) -> sqlite3.Connection:
    con = sqlite3.connect(db_path, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA busy_timeout=30000")
    return con


def init_task_db(db_path: str) -> None:
    with connect(db_path) as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS nexus_tasks (
            id TEXT PRIMARY KEY,
            idempotency_key TEXT UNIQUE,
            title TEXT NOT NULL,
            objective TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'queued',
            priority INTEGER NOT NULL DEFAULT 50,
            input_json TEXT NOT NULL DEFAULT '{}',
            result_json TEXT,
            error TEXT,
            worker_id TEXT,
            lease_until TEXT,
            heartbeat_at TEXT,
            attempts INTEGER NOT NULL DEFAULT 0,
            max_attempts INTEGER NOT NULL DEFAULT 3,
            requires_approval INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            started_at TEXT,
            completed_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_nexus_tasks_claim
            ON nexus_tasks(status, priority DESC, created_at);
        CREATE TABLE IF NOT EXISTS nexus_task_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id TEXT NOT NULL,
            event_type TEXT NOT NULL,
            detail_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            FOREIGN KEY(task_id) REFERENCES nexus_tasks(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_nexus_task_events_task
            ON nexus_task_events(task_id, id);
        CREATE TABLE IF NOT EXISTS nexus_task_artifacts (
            id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL,
            name TEXT NOT NULL,
            media_type TEXT,
            uri TEXT NOT NULL,
            sha256 TEXT,
            verified INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            FOREIGN KEY(task_id) REFERENCES nexus_tasks(id) ON DELETE CASCADE
        );
        """)


def _event(con: sqlite3.Connection, task_id: str, event_type: str,
           detail: dict[str, Any] | None = None) -> None:
    con.execute(
        "INSERT INTO nexus_task_events(task_id,event_type,detail_json,created_at) VALUES(?,?,?,?)",
        (task_id, event_type, json.dumps(detail or {}, sort_keys=True), now_iso()),
    )


def _task(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    item = dict(row)
    item["input"] = json.loads(item.pop("input_json"))
    if item.get("result_json") is not None:
        item["result"] = json.loads(item.pop("result_json"))
    else:
        item.pop("result_json", None)
        item["result"] = None
    item["requires_approval"] = bool(item["requires_approval"])
    return item


def create_task(db_path: str, *, title: str, objective: str,
                payload: dict[str, Any] | None = None, priority: int = 50,
                max_attempts: int = 3, requires_approval: bool = False,
                idempotency_key: str | None = None) -> dict[str, Any]:
    title, objective = title.strip(), objective.strip()
    if not title or not objective:
        raise ValueError("title and objective are required")
    if not 1 <= max_attempts <= 10:
        raise ValueError("max_attempts must be between 1 and 10")
    if not 0 <= priority <= 100:
        raise ValueError("priority must be between 0 and 100")
    task_id, now = str(uuid.uuid4()), now_iso()
    initial_status = "waiting_for_approval" if requires_approval else "queued"
    with connect(db_path) as con:
        if idempotency_key:
            existing = con.execute(
                "SELECT * FROM nexus_tasks WHERE idempotency_key=?",
                (idempotency_key,),
            ).fetchone()
            if existing:
                return _task(existing)
        try:
            con.execute(
                """INSERT INTO nexus_tasks
                (id,idempotency_key,title,objective,status,priority,input_json,
                 max_attempts,requires_approval,created_at,updated_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (task_id, idempotency_key, title[:200], objective[:10000],
                 initial_status, priority, json.dumps(payload or {}, sort_keys=True),
                 max_attempts, int(requires_approval), now, now),
            )
        except sqlite3.IntegrityError:
            if not idempotency_key:
                raise
            existing = con.execute(
                "SELECT * FROM nexus_tasks WHERE idempotency_key=?",
                (idempotency_key,),
            ).fetchone()
            return _task(existing)
        _event(con, task_id, "task_created", {
            "status": initial_status, "priority": priority,
            "requires_approval": requires_approval,
        })
        return _task(con.execute("SELECT * FROM nexus_tasks WHERE id=?", (task_id,)).fetchone())


def get_task(db_path: str, task_id: str) -> dict[str, Any] | None:
    with connect(db_path) as con:
        return _task(con.execute("SELECT * FROM nexus_tasks WHERE id=?", (task_id,)).fetchone())



def approve_task(db_path: str, task_id: str, approved_by: str) -> bool:
    """Release a task from its approval hold; caller must enforce user authorization."""
    if not approved_by.strip():
        raise ValueError("approved_by is required")
    now = now_iso()
    with connect(db_path) as con:
        cur = con.execute(
            """UPDATE nexus_tasks SET status='queued',requires_approval=0,updated_at=?
               WHERE id=? AND status='waiting_for_approval' AND requires_approval=1""",
            (now, task_id),
        )
        if cur.rowcount:
            _event(con, task_id, "approval_granted", {"approved_by": approved_by[:200]})
        return cur.rowcount == 1


def list_tasks(db_path: str, status: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    with connect(db_path) as con:
        if status:
            rows = con.execute(
                "SELECT * FROM nexus_tasks WHERE status=? ORDER BY priority DESC,created_at LIMIT ?",
                (status, min(max(limit, 1), 500)),
            ).fetchall()
        else:
            rows = con.execute(
                "SELECT * FROM nexus_tasks ORDER BY created_at DESC LIMIT ?",
                (min(max(limit, 1), 500),),
            ).fetchall()
        return [_task(row) for row in rows]


def claim_task(db_path: str, worker_id: str, lease_seconds: int = 120) -> dict[str, Any] | None:
    """Atomically claim one eligible task; recover expired worker leases first."""
    if not worker_id.strip():
        raise ValueError("worker_id is required")
    lease_seconds = min(max(lease_seconds, 15), 900)
    now = datetime.now(timezone.utc)
    now_s = now.isoformat()
    lease_s = (now + timedelta(seconds=lease_seconds)).isoformat()
    with connect(db_path) as con:
        con.execute("BEGIN IMMEDIATE")
        expired = con.execute(
            """SELECT id,attempts,max_attempts FROM nexus_tasks
               WHERE status IN ('planning','running','verifying') AND lease_until < ?""",
            (now_s,),
        ).fetchall()
        for row in expired:
            next_status = "queued" if row["attempts"] < row["max_attempts"] else "failed"
            con.execute(
                """UPDATE nexus_tasks SET status=?,worker_id=NULL,lease_until=NULL,
                   updated_at=?,error=? WHERE id=?""",
                (next_status, now_s, "Worker lease expired; task recovered." if next_status == "queued"
                 else "Worker lease expired; retry limit reached.", row["id"]),
            )
            _event(con, row["id"], "lease_expired", {"requeued": next_status == "queued"})
        row = con.execute(
            """SELECT * FROM nexus_tasks WHERE status='queued'
               AND attempts < max_attempts
               AND requires_approval=0
               ORDER BY priority DESC,created_at LIMIT 1"""
        ).fetchone()
        if row is None:
            return None
        task_id = row["id"]
        con.execute(
            """UPDATE nexus_tasks SET status='running',worker_id=?,lease_until=?,
               heartbeat_at=?,attempts=attempts+1,started_at=COALESCE(started_at,?),
               updated_at=?,error=NULL WHERE id=? AND status='queued'""",
            (worker_id, lease_s, now_s, now_s, now_s, task_id),
        )
        claimed = con.execute("SELECT * FROM nexus_tasks WHERE id=?", (task_id,)).fetchone()
        _event(con, task_id, "task_claimed", {"worker_id": worker_id, "attempt": claimed["attempts"]})
        return _task(claimed)


def heartbeat(db_path: str, task_id: str, worker_id: str, lease_seconds: int = 120) -> bool:
    lease_seconds = min(max(lease_seconds, 15), 900)
    now = datetime.now(timezone.utc)
    with connect(db_path) as con:
        cur = con.execute(
            """UPDATE nexus_tasks SET heartbeat_at=?,lease_until=?,updated_at=?
               WHERE id=? AND worker_id=? AND status IN ('running','planning','verifying')""",
            (now.isoformat(), (now + timedelta(seconds=lease_seconds)).isoformat(),
             now.isoformat(), task_id, worker_id),
        )
        return cur.rowcount == 1


def complete_task(db_path: str, task_id: str, worker_id: str,
                  result: dict[str, Any], evidence: str) -> bool:
    """Only a worker holding the lease can complete, and evidence is mandatory."""
    if not evidence.strip():
        raise ValueError("completion evidence is required")
    now = now_iso()
    with connect(db_path) as con:
        cur = con.execute(
            """UPDATE nexus_tasks SET status='completed',result_json=?,worker_id=NULL,
               lease_until=NULL,completed_at=?,updated_at=?,error=NULL
               WHERE id=? AND worker_id=? AND status IN ('running','planning','verifying')""",
            (json.dumps(result, sort_keys=True), now, now, task_id, worker_id),
        )
        if cur.rowcount:
            _event(con, task_id, "task_completed", {"evidence": evidence[:2000]})
        return cur.rowcount == 1


def fail_task(db_path: str, task_id: str, worker_id: str, error: str,
              retryable: bool = True) -> bool:
    now = now_iso()
    with connect(db_path) as con:
        row = con.execute(
            "SELECT attempts,max_attempts FROM nexus_tasks WHERE id=? AND worker_id=?",
            (task_id, worker_id),
        ).fetchone()
        if row is None:
            return False
        retry = retryable and row["attempts"] < row["max_attempts"]
        status = "queued" if retry else "failed"
        con.execute(
            """UPDATE nexus_tasks SET status=?,error=?,worker_id=NULL,lease_until=NULL,
               updated_at=? WHERE id=?""",
            (status, error[:2000], now, task_id),
        )
        _event(con, task_id, "task_failed", {"retryable": retry, "error": error[:500]})
        return True


def cancel_task(db_path: str, task_id: str) -> bool:
    now = now_iso()
    with connect(db_path) as con:
        row = con.execute("SELECT status FROM nexus_tasks WHERE id=?", (task_id,)).fetchone()
        if row is None or row["status"] in TERMINAL:
            return False
        con.execute(
            """UPDATE nexus_tasks SET status='cancelled',worker_id=NULL,lease_until=NULL,
               updated_at=?,completed_at=? WHERE id=?""",
            (now, now, task_id),
        )
        _event(con, task_id, "task_cancelled")
        return True


def task_events(db_path: str, task_id: str) -> list[dict[str, Any]]:
    with connect(db_path) as con:
        rows = con.execute(
            "SELECT event_type,detail_json,created_at FROM nexus_task_events WHERE task_id=? ORDER BY id",
            (task_id,),
        ).fetchall()
        return [{"event_type": r["event_type"], "detail": json.loads(r["detail_json"]),
                 "created_at": r["created_at"]} for r in rows]


def register_task_artifact(db_path: str, task_id: str, *, name: str,
                           media_type: str, uri: str, sha256: str,
                           verified: bool = False) -> dict[str, Any]:
    """Persist metadata for a task output; verification is explicit and defaults false."""
    if not name.strip() or not uri.strip():
        raise ValueError("artifact name and URI are required")
    if len(sha256) != 64 or any(ch not in "0123456789abcdef" for ch in sha256.lower()):
        raise ValueError("sha256 must be a 64-character hexadecimal digest")
    artifact_id = str(uuid.uuid4())
    created_at = now_iso()
    with connect(db_path) as con:
        if not con.execute("SELECT 1 FROM nexus_tasks WHERE id=?", (task_id,)).fetchone():
            raise KeyError("task not found")
        # A retry replaces the previous artifact record for the same task output URI.
        con.execute("DELETE FROM nexus_task_artifacts WHERE task_id=? AND uri=?", (task_id, uri))
        con.execute(
            """INSERT INTO nexus_task_artifacts
               (id,task_id,name,media_type,uri,sha256,verified,created_at)
               VALUES(?,?,?,?,?,?,?,?)""",
            (artifact_id, task_id, name[:255], media_type[:120], uri[:1000],
             sha256.lower(), int(verified), created_at),
        )
        _event(con, task_id, "artifact_registered", {
            "artifact_id": artifact_id, "name": name[:255],
            "sha256": sha256.lower(), "verified": bool(verified),
        })
    return {
        "id": artifact_id, "task_id": task_id, "name": name[:255],
        "media_type": media_type[:120], "uri": uri[:1000],
        "sha256": sha256.lower(), "verified": bool(verified),
        "created_at": created_at,
    }


def task_artifacts(db_path: str, task_id: str) -> list[dict[str, Any]]:
    with connect(db_path) as con:
        rows = con.execute(
            """SELECT id,task_id,name,media_type,uri,sha256,verified,created_at
               FROM nexus_task_artifacts WHERE task_id=? ORDER BY created_at,id""",
            (task_id,),
        ).fetchall()
        return [
            {**dict(row), "verified": bool(row["verified"])}
            for row in rows
        ]


def pause_task(db_path: str, task_id: str) -> bool:
    """Pause queued or leased work and revoke the current worker lease."""
    now = now_iso()
    with connect(db_path) as con:
        row = con.execute("SELECT status FROM nexus_tasks WHERE id=?", (task_id,)).fetchone()
        if row is None or row["status"] not in {"queued", "planning", "running", "verifying"}:
            return False
        cur = con.execute(
            """UPDATE nexus_tasks SET status='paused',worker_id=NULL,lease_until=NULL,
               updated_at=? WHERE id=? AND status=?""",
            (now, task_id, row["status"]),
        )
        if cur.rowcount:
            _event(con, task_id, "task_paused", {"previous_status": row["status"]})
        return cur.rowcount == 1


def resume_task(db_path: str, task_id: str) -> bool:
    """Resume paused work by returning it to the approval-aware queue."""
    now = now_iso()
    with connect(db_path) as con:
        cur = con.execute(
            """UPDATE nexus_tasks SET status='queued',updated_at=?,error=NULL
               WHERE id=? AND status='paused'""",
            (now, task_id),
        )
        if cur.rowcount:
            _event(con, task_id, "task_resumed")
        return cur.rowcount == 1


def count_tasks_since(db_path: str, since_iso: str) -> int:
    """Count task submissions since a UTC timestamp for monthly plan enforcement."""
    with connect(db_path) as con:
        row = con.execute(
            "SELECT COUNT(*) AS total FROM nexus_tasks WHERE created_at>=?",
            (since_iso,),
        ).fetchone()
        return int(row["total"])
