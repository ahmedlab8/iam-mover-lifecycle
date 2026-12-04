"""Plain data types and loaders for the HR feed, approvals and the role catalog."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

MAX_TRANSITION_DAYS = 14


class InputError(ValueError):
    """Bad HR event, approval or config file."""


@dataclass(frozen=True)
class HREvent:
    event_id: str
    employee_id: str
    from_department: str
    to_department: str
    manager: str
    effective_date: date
    transition_days: int = 0
    reason: str = ""

    @classmethod
    def from_dict(cls, raw: dict) -> HREvent:
        missing = [
            k
            for k in ("event_id", "employee_id", "from_department", "to_department", "manager", "effective_date")
            if not raw.get(k)
        ]
        if missing:
            raise InputError(f"HR event is missing {', '.join(missing)}")
        days = int(raw.get("transition_days", 0))
        if not 0 <= days <= MAX_TRANSITION_DAYS:
            raise InputError(f"{raw['event_id']}: transition_days must be 0-{MAX_TRANSITION_DAYS}, got {days}")
        if raw["from_department"] == raw["to_department"]:
            raise InputError(f"{raw['event_id']}: from and to department are the same")
        try:
            effective = date.fromisoformat(raw["effective_date"])
        except ValueError as exc:
            raise InputError(f"{raw['event_id']}: bad effective_date {raw['effective_date']!r}") from exc
        return cls(
            event_id=raw["event_id"],
            employee_id=raw["employee_id"],
            from_department=raw["from_department"],
            to_department=raw["to_department"],
            manager=raw["manager"],
            effective_date=effective,
            transition_days=days,
            reason=raw.get("reason", ""),
        )


@dataclass(frozen=True)
class Approval:
    """The new manager's decision for one HR event."""

    event_id: str
    approver: str
    approved_at: str = ""
    grants: frozenset[str] = frozenset()
    grant_all: bool = False
    keep: frozenset[str] = frozenset()

    def allows_grant(self, entitlement_id: str) -> bool:
        return self.grant_all or entitlement_id in self.grants

    @classmethod
    def from_dict(cls, raw: dict) -> Approval:
        if not raw.get("event_id") or not raw.get("approver"):
            raise InputError("approval needs event_id and approver")
        grants = raw.get("grants", [])
        return cls(
            event_id=raw["event_id"],
            approver=raw["approver"],
            approved_at=raw.get("approved_at", ""),
            grants=frozenset() if grants == "*" else frozenset(grants),
            grant_all=grants == "*",
            keep=frozenset(raw.get("keep", [])),
        )


@dataclass(frozen=True)
class Entitlement:
    entitlement_id: str
    name: str
    system: str
    group_id: str
    sensitive: bool = False
    transition_ok: bool = False


@dataclass(frozen=True)
class SodRule:
    rule_id: str
    description: str
    conflicts: tuple[str, ...]


@dataclass
class Catalog:
    birthright: tuple[str, ...]
    departments: dict[str, tuple[str, ...]]
    entitlements: dict[str, Entitlement] = field(default_factory=dict)

    def role(self, department: str) -> tuple[str, ...]:
        if department not in self.departments:
            raise InputError(f"unknown department {department!r}")
        return self.departments[department]

    def classify(self, entitlement_id: str) -> str:
        """birthright, role (belongs to some department) or adhoc (granted outside the role model)."""
        if entitlement_id in self.birthright:
            return "birthright"
        if any(entitlement_id in items for items in self.departments.values()):
            return "role"
        return "adhoc"

    def group_map(self) -> dict[str, str]:
        return {e.group_id: e.entitlement_id for e in self.entitlements.values()}

    @classmethod
    def load(cls, path: str | Path) -> Catalog:
        raw = json.loads(Path(path).read_text())
        entitlements = {
            key: Entitlement(
                entitlement_id=key,
                name=val["name"],
                system=val["system"],
                group_id=val["group_id"],
                sensitive=val.get("sensitive", False),
                transition_ok=val.get("transition_ok", False),
            )
            for key, val in raw["entitlements"].items()
        }
        catalog = cls(
            birthright=tuple(raw["birthright"]),
            departments={d: tuple(items) for d, items in raw["departments"].items()},
            entitlements=entitlements,
        )
        referenced = set(catalog.birthright) | {i for items in catalog.departments.values() for i in items}
        unknown = referenced - set(entitlements)
        if unknown:
            raise InputError(f"roles.json references undefined entitlements: {sorted(unknown)}")
        return catalog


def load_events(path: str | Path) -> list[HREvent]:
    return [HREvent.from_dict(item) for item in json.loads(Path(path).read_text())]


def load_approvals(path: str | Path) -> dict[str, Approval]:
    approvals = [Approval.from_dict(item) for item in json.loads(Path(path).read_text())]
    return {a.event_id: a for a in approvals}


def load_sod_rules(path: str | Path) -> list[SodRule]:
    return [SodRule(r["id"], r["description"], tuple(r["conflicts"])) for r in json.loads(Path(path).read_text())]


def parse_ts(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))
