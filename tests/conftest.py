from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from iam_mover.audit import AuditLog
from iam_mover.directory import Directory, connect
from iam_mover.models import Approval, Catalog, HREvent, load_approvals, load_events, load_sod_rules
from iam_mover.seed import seed_directory
from iam_mover.workflow import process_event

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 4, 9, 0, tzinfo=UTC)

MARKETING_ROLE = ["hubspot", "adobe-cc", "canva", "marketing-shared-drive", "web-analytics", "ad-spend-requester"]
SALES_ONLY = ["salesforce", "crm-sales-group", "commission-reports", "sales-shared-drive"]
BIRTHRIGHT = ["email", "slack", "vpn", "hr-portal"]


@dataclass
class Env:
    directory: Directory
    audit: AuditLog
    catalog: Catalog
    sod_rules: list

    def move(self, event: HREvent, approvals: dict | None = None, now: datetime = NOW):
        return process_event(self.directory, self.audit, self.catalog, self.sod_rules, event, approvals or {}, now)


@pytest.fixture
def env() -> Env:
    catalog = Catalog.load(ROOT / "config/roles.json")
    conn = connect()
    directory = Directory(conn, catalog)
    seed_directory(directory, ROOT / "data/seed_users.json", NOW)
    return Env(directory, AuditLog(conn), catalog, load_sod_rules(ROOT / "config/sod_rules.json"))


@pytest.fixture
def dana_event() -> HREvent:
    return next(e for e in load_events(ROOT / "data/hr_events.json") if e.employee_id == "E1042")


@pytest.fixture
def marcus_event() -> HREvent:
    return next(e for e in load_events(ROOT / "data/hr_events.json") if e.employee_id == "E2210")


@pytest.fixture
def sample_approvals() -> dict[str, Approval]:
    return load_approvals(ROOT / "data/approvals.json")


def make_event(**overrides) -> HREvent:
    base = {
        "event_id": "HR-TEST-1",
        "employee_id": "E1042",
        "from_department": "Sales",
        "to_department": "Marketing",
        "manager": "priya.raman",
        "effective_date": "2026-12-01",
        "transition_days": 0,
    }
    return HREvent.from_dict({**base, **overrides})


def approval(event_id: str = "HR-TEST-1", approver: str = "priya.raman", grants=None, keep=None) -> dict[str, Approval]:
    raw = {"event_id": event_id, "approver": approver, "grants": MARKETING_ROLE if grants is None else grants, "keep": keep or []}
    return {event_id: Approval.from_dict(raw)}


__all__ = ["BIRTHRIGHT", "MARKETING_ROLE", "NOW", "ROOT", "SALES_ONLY", "approval", "date", "make_event"]
