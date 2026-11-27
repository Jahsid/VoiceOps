from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
import secrets
import sqlite3
import uuid
from pathlib import Path


DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "voiceops.db"
SESSION_LIFETIME = timedelta(hours=8)
CONFIRMATION_LIFETIME = timedelta(minutes=5)

WORK_ORDERS = [
    ("T101", "AC repair", "Floor 2", "Medium", "Ravi", "In Progress"),
    ("T102", "Broken light", "Floor 1", "Low", "Asha", "Pending"),
    ("T103", "Water leak", "Floor 3", "High", None, "Unassigned"),
]

TECHNICIANS = [
    ("Ravi", "Busy"),
    ("Asha", "Busy"),
    ("Imran", "Available"),
]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _timestamp(value: datetime | None = None) -> str:
    return (value or _now()).isoformat(timespec="seconds")


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    db_path = Path(os.environ.get("DB_PATH", str(DEFAULT_DB_PATH)))
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize_database() -> None:
    with get_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS work_orders (
                id TEXT PRIMARY KEY,
                issue TEXT NOT NULL,
                location TEXT NOT NULL,
                priority TEXT NOT NULL,
                technician TEXT,
                status TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS technicians (
                name TEXT PRIMARY KEY,
                availability TEXT NOT NULL
            )
            """
        )
        connection.executemany(
            """
            INSERT OR IGNORE INTO work_orders
                (id, issue, location, priority, technician, status)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            WORK_ORDERS,
        )
        connection.executemany(
            "INSERT OR IGNORE INTO technicians (name, availability) VALUES (?, ?)",
            TECHNICIANS,
        )
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS demo_sessions (
                token_hash TEXT PRIMARY KEY,
                role TEXT NOT NULL CHECK (role IN ('technician', 'supervisor')),
                actor TEXT NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS voice_confirmations (
                token_hash TEXT PRIMARY KEY REFERENCES demo_sessions(token_hash) ON DELETE CASCADE,
                work_order_id TEXT NOT NULL REFERENCES work_orders(id),
                proposed_technician TEXT NOT NULL REFERENCES technicians(name),
                requested_by TEXT NOT NULL,
                reason TEXT NOT NULL,
                current_technician TEXT,
                work_order_status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS approval_requests (
                id TEXT PRIMARY KEY,
                work_order_id TEXT NOT NULL REFERENCES work_orders(id),
                proposed_technician TEXT NOT NULL REFERENCES technicians(name),
                requested_by TEXT NOT NULL,
                reason TEXT NOT NULL,
                current_technician TEXT,
                work_order_status TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('Pending', 'Approved', 'Rejected')),
                requested_at TEXT NOT NULL,
                decided_at TEXT,
                decision_reason TEXT
            );
            CREATE UNIQUE INDEX IF NOT EXISTS one_pending_approval_per_proposal
                ON approval_requests(work_order_id, proposed_technician, requested_by)
                WHERE status = 'Pending';
            CREATE INDEX IF NOT EXISTS approval_requests_status_time
                ON approval_requests(status, requested_at);
            CREATE TABLE IF NOT EXISTS audit_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_type TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                entity_id TEXT NOT NULL,
                actor TEXT NOT NULL,
                details_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )
        _ensure_column(connection, "voice_confirmations", "current_technician", "TEXT")
        _ensure_column(connection, "voice_confirmations", "work_order_status", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(connection, "approval_requests", "current_technician", "TEXT")
        _ensure_column(connection, "approval_requests", "work_order_status", "TEXT NOT NULL DEFAULT ''")


def _ensure_column(
    connection: sqlite3.Connection,
    table: str,
    column: str,
    declaration: str,
) -> None:
    columns = {
        row["name"]
        for row in connection.execute(f"PRAGMA table_info({table})").fetchall()
    }
    if column not in columns:
        connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")


def _record_audit(
    connection: sqlite3.Connection,
    event_type: str,
    entity_type: str,
    entity_id: str,
    actor: str,
    details: dict,
) -> None:
    connection.execute(
        """
        INSERT INTO audit_events
            (event_type, entity_type, entity_id, actor, details_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (event_type, entity_type, entity_id, actor, json.dumps(details), _timestamp()),
    )


def list_work_orders() -> list[dict]:
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT id, issue, location, priority, technician, status
            FROM work_orders
            ORDER BY id
            """
        ).fetchall()
    return [dict(row) for row in rows]


def get_work_order(work_order_id: str) -> dict | None:
    with get_connection() as connection:
        row = connection.execute(
            """
            SELECT id, issue, location, priority, technician, status
            FROM work_orders
            WHERE id = ?
            """,
            (work_order_id,),
        ).fetchone()
    return dict(row) if row else None


def list_technicians() -> list[dict]:
    with get_connection() as connection:
        rows = connection.execute(
            "SELECT name, availability FROM technicians ORDER BY name"
        ).fetchall()
    return [dict(row) for row in rows]


def create_demo_session(role: str, actor: str) -> tuple[str, dict]:
    token = secrets.token_urlsafe(32)
    created_at = _now()
    expires_at = created_at + SESSION_LIFETIME
    token_hash = _token_hash(token)
    session = {
        "role": role,
        "actor": actor,
        "created_at": _timestamp(created_at),
        "expires_at": _timestamp(expires_at),
    }
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO demo_sessions (token_hash, role, actor, created_at, expires_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (token_hash, role, actor, session["created_at"], session["expires_at"]),
        )
    return token, {**session, "token_hash": token_hash}


def get_demo_session(token: str) -> dict | None:
    token_hash = _token_hash(token)
    with get_connection() as connection:
        row = connection.execute(
            """
            SELECT token_hash, role, actor, created_at, expires_at
            FROM demo_sessions
            WHERE token_hash = ?
            """,
            (token_hash,),
        ).fetchone()
    if row is None or row["expires_at"] <= _timestamp():
        return None
    return dict(row)


def create_recommendations() -> list[dict]:
    orders = list_work_orders()
    technicians = list_technicians()
    priority_rank = {"high": 0, "medium": 1, "low": 2}
    orders.sort(key=lambda order: (priority_rank.get(order["priority"].casefold(), 3), order["id"]))
    active_assignments = {
        order["technician"].casefold()
        for order in orders
        if order["technician"]
        and order["status"].casefold() in {"in progress", "pending"}
    }
    candidates = [
        person["name"]
        for person in technicians
        if person["availability"].casefold() == "available"
        and person["name"].casefold() not in active_assignments
    ]

    recommendations = []
    for order in orders:
        is_in_progress = order["status"].casefold() == "in progress"
        eligible = [] if is_in_progress else candidates
        if is_in_progress:
            reason = "This work order is in progress; do not interrupt its existing assignment automatically."
        elif not eligible:
            reason = "No available eligible technician was found; escalate this work order to a supervisor."
        elif len(eligible) > 1:
            reason = (
                f"{', '.join(eligible)} are equally available and eligible; "
                "select a technician explicitly instead of choosing arbitrarily."
            )
        else:
            reason = f"{eligible[0]} is the only available eligible technician."
        recommendations.append(
            {
                "work_order_id": order["id"],
                "issue": order["issue"],
                "location": order["location"],
                "priority": order["priority"],
                "status": order["status"],
                "eligible_technicians": eligible,
                "recommended_technician": eligible[0] if len(eligible) == 1 else None,
                "requires_supervisor_escalation": not eligible,
                "reason": reason,
            }
        )
    return recommendations


def is_technician_eligible(technician_name: str, work_order_id: str) -> tuple[bool, str]:
    with get_connection() as connection:
        technician = connection.execute(
            "SELECT name, availability FROM technicians WHERE name = ? COLLATE NOCASE",
            (technician_name,),
        ).fetchone()
        if technician is None:
            return False, "The proposed technician was not found."
        if technician["availability"].casefold() != "available":
            return False, f"{technician['name']} is not currently available."
        assigned = connection.execute(
            """
            SELECT id FROM work_orders
            WHERE technician = ? COLLATE NOCASE
                AND id != ?
                AND status IN ('In Progress', 'Pending')
            LIMIT 1
            """,
            (technician["name"], work_order_id),
        ).fetchone()
        if assigned is not None:
            return False, f"{technician['name']} already has an active assignment."
    return True, technician["name"]


def _approval_from_row(row: sqlite3.Row) -> dict:
    return dict(row)


def set_voice_confirmation(
    token_hash: str,
    work_order_id: str,
    proposed_technician: str,
    requested_by: str,
    reason: str,
) -> None:
    order = get_work_order(work_order_id)
    if order is None:
        raise ValueError(f"Work order {work_order_id} no longer exists")
    created_at = _now()
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO voice_confirmations
                (token_hash, work_order_id, proposed_technician, requested_by, reason,
                 current_technician, work_order_status, created_at, expires_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(token_hash) DO UPDATE SET
                work_order_id = excluded.work_order_id,
                proposed_technician = excluded.proposed_technician,
                requested_by = excluded.requested_by,
                reason = excluded.reason,
                current_technician = excluded.current_technician,
                work_order_status = excluded.work_order_status,
                created_at = excluded.created_at,
                expires_at = excluded.expires_at
            """,
            (
                token_hash,
                work_order_id,
                proposed_technician,
                requested_by,
                reason,
                order["technician"],
                order["status"],
                _timestamp(created_at),
                _timestamp(created_at + CONFIRMATION_LIFETIME),
            ),
        )


def cancel_voice_confirmation(token_hash: str, actor: str) -> bool:
    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        confirmation = connection.execute(
            "SELECT work_order_id, proposed_technician FROM voice_confirmations WHERE token_hash = ?",
            (token_hash,),
        ).fetchone()
        if confirmation is None:
            return False
        connection.execute("DELETE FROM voice_confirmations WHERE token_hash = ?", (token_hash,))
        _record_audit(
            connection,
            "approval_confirmation_cancelled",
            "work_order",
            confirmation["work_order_id"],
            actor,
            {"proposed_technician": confirmation["proposed_technician"]},
        )
    return True


def submit_voice_confirmation(
    token_hash: str,
    expected_work_order_id: str | None = None,
    expected_technician: str | None = None,
) -> tuple[dict | None, str]:
    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        confirmation = connection.execute(
            "SELECT * FROM voice_confirmations WHERE token_hash = ?", (token_hash,)
        ).fetchone()
        if confirmation is None:
            return None, "no_confirmation"
        if confirmation["expires_at"] <= _timestamp():
            connection.execute("DELETE FROM voice_confirmations WHERE token_hash = ?", (token_hash,))
            return None, "confirmation_expired"
        if (
            expected_work_order_id is not None
            and confirmation["work_order_id"] != expected_work_order_id
        ) or (
            expected_technician is not None
            and confirmation["proposed_technician"].casefold() != expected_technician.casefold()
        ):
            return None, "proposal_mismatch"

        order = connection.execute(
            "SELECT * FROM work_orders WHERE id = ?", (confirmation["work_order_id"],)
        ).fetchone()
        technician = connection.execute(
            "SELECT name, availability FROM technicians WHERE name = ? COLLATE NOCASE",
            (confirmation["proposed_technician"],),
        ).fetchone()
        if order is None or technician is None:
            connection.execute("DELETE FROM voice_confirmations WHERE token_hash = ?", (token_hash,))
            return None, "proposal_no_longer_valid"
        if (
            order["technician"] != confirmation["current_technician"]
            or order["status"] != confirmation["work_order_status"]
        ):
            connection.execute("DELETE FROM voice_confirmations WHERE token_hash = ?", (token_hash,))
            return None, "work_order_changed"
        if order["technician"] and order["technician"].casefold() == technician["name"].casefold():
            connection.execute("DELETE FROM voice_confirmations WHERE token_hash = ?", (token_hash,))
            return None, "already_assigned"
        if technician["availability"].casefold() != "available":
            connection.execute("DELETE FROM voice_confirmations WHERE token_hash = ?", (token_hash,))
            return None, "technician_unavailable"
        assigned = connection.execute(
            """
            SELECT id FROM work_orders WHERE technician = ? COLLATE NOCASE
                AND id != ? AND status IN ('In Progress', 'Pending') LIMIT 1
            """,
            (technician["name"], order["id"]),
        ).fetchone()
        if assigned:
            connection.execute("DELETE FROM voice_confirmations WHERE token_hash = ?", (token_hash,))
            return None, "technician_has_active_assignment"

        duplicate = connection.execute(
            """
            SELECT * FROM approval_requests
            WHERE work_order_id = ? AND proposed_technician = ? COLLATE NOCASE
                AND requested_by = ? AND status = 'Pending'
            """,
            (order["id"], technician["name"], confirmation["requested_by"]),
        ).fetchone()
        if duplicate:
            connection.execute("DELETE FROM voice_confirmations WHERE token_hash = ?", (token_hash,))
            return _approval_from_row(duplicate), "duplicate"

        request_id = str(uuid.uuid4())
        requested_at = _timestamp()
        connection.execute(
            """
            INSERT INTO approval_requests
                (id, work_order_id, proposed_technician, requested_by, reason,
                 current_technician, work_order_status, status, requested_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'Pending', ?)
            """,
            (
                request_id,
                order["id"],
                technician["name"],
                confirmation["requested_by"],
                confirmation["reason"],
                order["technician"],
                order["status"],
                requested_at,
            ),
        )
        _record_audit(
            connection,
            "approval_requested",
            "approval_request",
            request_id,
            confirmation["requested_by"],
            {
                "work_order_id": order["id"],
                "proposed_technician": technician["name"],
                "reason": confirmation["reason"],
            },
        )
        connection.execute("DELETE FROM voice_confirmations WHERE token_hash = ?", (token_hash,))
        request = connection.execute(
            "SELECT * FROM approval_requests WHERE id = ?", (request_id,)
        ).fetchone()
        return _approval_from_row(request), "created"


def list_approval_requests(status: str | None = None, requested_by: str | None = None) -> list[dict]:
    query = """
        SELECT ar.id, ar.work_order_id, ar.proposed_technician, ar.requested_by,
            ar.reason, ar.status, ar.requested_at, ar.decided_at, ar.decision_reason,
            wo.issue, wo.location, wo.priority, wo.technician AS current_technician,
            wo.status AS work_order_status
        FROM approval_requests ar
        JOIN work_orders wo ON wo.id = ar.work_order_id
    """
    clauses = []
    parameters: list[str] = []
    if status:
        clauses.append("ar.status = ?")
        parameters.append(status)
    if requested_by:
        clauses.append("ar.requested_by = ?")
        parameters.append(requested_by)
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY CASE ar.status WHEN 'Pending' THEN 0 ELSE 1 END, ar.requested_at DESC"
    with get_connection() as connection:
        rows = connection.execute(query, parameters).fetchall()
    return [dict(row) for row in rows]


def decide_approval(
    request_id: str,
    decision: str,
    actor: str,
    decision_reason: str = "",
) -> tuple[dict | None, str]:
    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        request = connection.execute(
            "SELECT * FROM approval_requests WHERE id = ?", (request_id,)
        ).fetchone()
        if request is None:
            return None, "not_found"
        if request["status"] != "Pending":
            return _approval_from_row(request), "already_decided"

        if decision == "Approved":
            order = connection.execute(
                "SELECT * FROM work_orders WHERE id = ?", (request["work_order_id"],)
            ).fetchone()
            technician = connection.execute(
                "SELECT name, availability FROM technicians WHERE name = ? COLLATE NOCASE",
                (request["proposed_technician"],),
            ).fetchone()
            if order is None or technician is None:
                _record_audit(
                    connection,
                    "approval_revalidation_failed",
                    "approval_request",
                    request_id,
                    actor,
                    {"reason": "Work order or technician no longer exists."},
                )
                return None, "proposal_no_longer_valid"
            if (
                order["technician"] != request["current_technician"]
                or order["status"] != request["work_order_status"]
            ):
                _record_audit(
                    connection,
                    "approval_revalidation_failed",
                    "approval_request",
                    request_id,
                    actor,
                    {"reason": "Work-order assignment or status changed after this request was submitted."},
                )
                return None, "work_order_changed"
            if order["technician"] and order["technician"].casefold() == technician["name"].casefold():
                _record_audit(
                    connection,
                    "approval_revalidation_failed",
                    "approval_request",
                    request_id,
                    actor,
                    {"reason": "Work order is already assigned to the proposed technician."},
                )
                return None, "already_assigned"
            if technician["availability"].casefold() != "available":
                _record_audit(
                    connection,
                    "approval_revalidation_failed",
                    "approval_request",
                    request_id,
                    actor,
                    {"reason": f"{technician['name']} is no longer available."},
                )
                return None, "technician_unavailable"
            active_assignment = connection.execute(
                """
                SELECT id FROM work_orders WHERE technician = ? COLLATE NOCASE
                    AND id != ? AND status IN ('In Progress', 'Pending') LIMIT 1
                """,
                (technician["name"], order["id"]),
            ).fetchone()
            if active_assignment:
                _record_audit(
                    connection,
                    "approval_revalidation_failed",
                    "approval_request",
                    request_id,
                    actor,
                    {"reason": f"{technician['name']} now has another active assignment."},
                )
                return None, "technician_has_active_assignment"
            if order["status"].casefold() in {"completed", "closed", "cancelled"}:
                _record_audit(
                    connection,
                    "approval_revalidation_failed",
                    "approval_request",
                    request_id,
                    actor,
                    {"reason": "Work order is no longer open."},
                )
                return None, "work_order_not_open"
            connection.execute(
                """
                UPDATE work_orders
                SET technician = ?, status = CASE
                    WHEN status = 'Unassigned' THEN 'Pending' ELSE status END
                WHERE id = ?
                """,
                (technician["name"], order["id"]),
            )
            old_technician = order["technician"]
            for name in {old_technician, technician["name"]} - {None}:
                active_count = connection.execute(
                    """
                    SELECT COUNT(*) AS count FROM work_orders
                    WHERE technician = ? COLLATE NOCASE AND status IN ('In Progress', 'Pending')
                    """,
                    (name,),
                ).fetchone()["count"]
                connection.execute(
                    "UPDATE technicians SET availability = ? WHERE name = ? COLLATE NOCASE",
                    ("Busy" if active_count else "Available", name),
                )

        decided_at = _timestamp()
        connection.execute(
            """
            UPDATE approval_requests
            SET status = ?, decided_at = ?, decision_reason = ?
            WHERE id = ? AND status = 'Pending'
            """,
            (decision, decided_at, decision_reason.strip() or None, request_id),
        )
        _record_audit(
            connection,
            "approval_approved" if decision == "Approved" else "approval_rejected",
            "approval_request",
            request_id,
            actor,
            {
                "work_order_id": request["work_order_id"],
                "proposed_technician": request["proposed_technician"],
                "reason": decision_reason.strip(),
            },
        )
        row = connection.execute(
            "SELECT * FROM approval_requests WHERE id = ?", (request_id,)
        ).fetchone()
        return _approval_from_row(row), "decided"


def list_audit_events(limit: int = 100) -> list[dict]:
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT id, event_type, entity_type, entity_id, actor, details_json, created_at
            FROM audit_events ORDER BY id DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
    events = []
    for row in rows:
        event = dict(row)
        event["details"] = json.loads(event.pop("details_json"))
        events.append(event)
    return events


def reset_demo_data() -> None:
    initialize_database()
    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("DELETE FROM voice_confirmations")
        connection.execute("DELETE FROM approval_requests")
        connection.execute("DELETE FROM audit_events")
        connection.execute("DELETE FROM demo_sessions")
        connection.execute("DELETE FROM work_orders")
        connection.execute("DELETE FROM technicians")
        connection.executemany(
            """
            INSERT INTO work_orders
                (id, issue, location, priority, technician, status)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            WORK_ORDERS,
        )
        connection.executemany(
            "INSERT INTO technicians (name, availability) VALUES (?, ?)",
            TECHNICIANS,
        )


def get_actor_approval_status(actor: str) -> list[dict]:
    requests = list_approval_requests(requested_by=actor)
    return sorted(requests, key=lambda request: request["requested_at"], reverse=True)
