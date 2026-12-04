"""Mock identity provider backed by SQLite. Stands in for Entra ID / Okta.

It only changes state through SCIM style PatchOp payloads, so swapping in a real SCIM client is a
small change in one place.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import scim
from .models import Catalog

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY, username TEXT NOT NULL, display_name TEXT NOT NULL,
    department TEXT NOT NULL, manager TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memberships (
    user_id TEXT NOT NULL REFERENCES users(user_id),
    entitlement_id TEXT NOT NULL,
    source TEXT NOT NULL,
    granted_at TEXT NOT NULL,
    granted_by TEXT NOT NULL,
    expires_at TEXT,
    PRIMARY KEY (user_id, entitlement_id)
);
"""


@dataclass(frozen=True)
class User:
    user_id: str
    username: str
    display_name: str
    department: str
    manager: str


@dataclass(frozen=True)
class Membership:
    user_id: str
    entitlement_id: str
    source: str
    granted_at: str
    granted_by: str
    expires_at: str | None


def connect(path: str | Path = ":memory:") -> sqlite3.Connection:
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


class Directory:
    def __init__(self, conn: sqlite3.Connection, catalog: Catalog):
        self.conn = conn
        self.catalog = catalog
        self._groups = catalog.group_map()

    # --- reads ---
    def get_user(self, user_id: str) -> User | None:
        row = self.conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        return User(**row) if row else None

    def memberships(self, user_id: str) -> dict[str, Membership]:
        rows = self.conn.execute("SELECT * FROM memberships WHERE user_id = ? ORDER BY entitlement_id", (user_id,))
        return {r["entitlement_id"]: Membership(**r) for r in rows}

    def entitlements(self, user_id: str) -> set[str]:
        return set(self.memberships(user_id))

    def expired(self, now: datetime) -> list[Membership]:
        rows = self.conn.execute(
            "SELECT * FROM memberships WHERE expires_at IS NOT NULL AND expires_at <= ? ORDER BY user_id, entitlement_id",
            (now.isoformat(),),
        )
        return [Membership(**r) for r in rows]

    # --- seeding (provisioning outside the mover flow, e.g. the joiner process) ---
    def add_user(self, user: User, entitlements: list[str], now: datetime) -> None:
        self.conn.execute(
            "INSERT INTO users VALUES (?, ?, ?, ?, ?)",
            (user.user_id, user.username, user.display_name, user.department, user.manager),
        )
        for ent in entitlements:
            source = self.catalog.classify(ent)
            self.conn.execute(
                "INSERT INTO memberships VALUES (?, ?, ?, ?, ?, NULL)", (user.user_id, ent, source, now.isoformat(), "seed")
            )
        self.conn.commit()

    # --- writes, SCIM shaped ---
    def patch_group(
        self,
        group_id: str,
        payload: dict,
        *,
        source: str = "role",
        granted_by: str = "",
        now: datetime,
        expires_at: datetime | None = None,
    ) -> None:
        entitlement_id = self._groups[group_id]
        for op, user_id in scim.member_ops(payload):
            if op == "add":
                self.conn.execute(
                    "INSERT OR IGNORE INTO memberships VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        user_id,
                        entitlement_id,
                        source,
                        now.isoformat(),
                        granted_by,
                        expires_at.isoformat() if expires_at else None,
                    ),
                )
            else:
                self.conn.execute("DELETE FROM memberships WHERE user_id = ? AND entitlement_id = ?", (user_id, entitlement_id))
        self.conn.commit()

    def patch_user(self, user_id: str, payload: dict) -> None:
        attrs = scim.user_attributes(payload)
        if "department" in attrs:
            self.conn.execute("UPDATE users SET department = ? WHERE user_id = ?", (attrs["department"], user_id))
        if "manager" in attrs:
            self.conn.execute("UPDATE users SET manager = ? WHERE user_id = ?", (attrs["manager"], user_id))
        self.conn.commit()

    def set_transition(self, user_id: str, entitlement_id: str, expires_at: datetime) -> None:
        self.conn.execute(
            "UPDATE memberships SET source = 'transition', expires_at = ? WHERE user_id = ? AND entitlement_id = ?",
            (expires_at.isoformat(), user_id, entitlement_id),
        )
        self.conn.commit()

    def set_source(self, user_id: str, entitlement_id: str, source: str) -> None:
        self.conn.execute(
            "UPDATE memberships SET source = ? WHERE user_id = ? AND entitlement_id = ?", (source, user_id, entitlement_id)
        )
        self.conn.commit()
