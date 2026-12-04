"""Append-only audit log. SQLite triggers refuse UPDATE and DELETE on it."""

from __future__ import annotations

import csv
import json
import sqlite3
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    event_id TEXT NOT NULL,
    employee_id TEXT NOT NULL,
    action TEXT NOT NULL,
    entitlement TEXT NOT NULL,
    system TEXT NOT NULL,
    reason TEXT NOT NULL,
    approver TEXT NOT NULL,
    actor TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
"""

FIELDS = ["ts", "event_id", "employee_id", "action", "entitlement", "system", "reason", "approver", "actor"]


@dataclass(frozen=True)
class AuditEntry:
    ts: str
    event_id: str
    employee_id: str
    action: str
    entitlement: str
    system: str
    reason: str
    approver: str
    actor: str


class AuditLog:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.conn.executescript(SCHEMA)

    def record(
        self,
        *,
        now: datetime,
        event_id: str,
        employee_id: str,
        action: str,
        entitlement: str,
        system: str = "",
        reason: str = "",
        approver: str = "",
        actor: str = "mover-workflow",
    ) -> None:
        self.conn.execute(
            "INSERT INTO audit_log (ts, event_id, employee_id, action, entitlement, system, reason, approver, actor) VALUES (?,?,?,?,?,?,?,?,?)",
            (now.isoformat(), event_id, employee_id, action, entitlement, system, reason, approver, actor),
        )
        self.conn.commit()

    def exists(self, event_id: str, action: str, entitlement: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM audit_log WHERE event_id = ? AND action = ? AND entitlement = ? LIMIT 1",
            (event_id, action, entitlement),
        ).fetchone()
        return row is not None

    def entries(self, event_id: str | None = None, employee_id: str | None = None) -> list[AuditEntry]:
        query = "SELECT " + ", ".join(FIELDS) + " FROM audit_log"  # noqa: S608 (constant column list)
        clauses, params = [], []
        if event_id:
            clauses.append("event_id = ?")
            params.append(event_id)
        if employee_id:
            clauses.append("employee_id = ?")
            params.append(employee_id)
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        rows = self.conn.execute(query + " ORDER BY id", params)
        return [AuditEntry(**dict(r)) for r in rows]

    def count(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]

    def export(self, out_dir: str | Path) -> None:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        entries = self.entries()
        with (out / "audit.csv").open("w", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(asdict(e) for e in entries)
        (out / "audit.jsonl").write_text("".join(json.dumps(asdict(e)) + "\n" for e in entries))
