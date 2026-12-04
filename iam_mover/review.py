"""Post-move access review: what the person holds now, why, and whether anything looks wrong."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import sod
from .audit import AuditLog
from .directory import Directory
from .models import Catalog, HREvent, SodRule
from .workflow import MoveResult


@dataclass(frozen=True)
class AccessRow:
    entitlement: str
    system: str
    name: str
    source: str
    granted_at: str
    granted_by: str
    expires_at: str
    sensitive: bool


@dataclass(frozen=True)
class Check:
    label: str
    passed: bool
    detail: str = ""


def access_rows(directory: Directory, catalog: Catalog, user_id: str) -> list[AccessRow]:
    rows = []
    for ent, m in directory.memberships(user_id).items():
        info = catalog.entitlements[ent]
        rows.append(
            AccessRow(ent, info.system, info.name, m.source, m.granted_at, m.granted_by, m.expires_at or "", info.sensitive)
        )
    return sorted(rows, key=lambda r: (r.source, r.system, r.entitlement))


def run_checks(directory: Directory, catalog: Catalog, sod_rules: list[SodRule], event: HREvent) -> list[Check]:
    held = directory.memberships(event.employee_id)
    old_only = [e for e in catalog.role(event.from_department) if e not in catalog.role(event.to_department) and e in held]
    permanent_old = [e for e in old_only if held[e].expires_at is None]
    windowed_old = [e for e in old_only if held[e].expires_at is not None]
    missing_birthright = [e for e in catalog.birthright if e not in held]
    missing_role = [e for e in catalog.role(event.to_department) if e not in held]
    violations = sod.check(held, sod_rules)
    adhoc = [e for e in held if catalog.classify(e) == "adhoc"]
    return [
        Check(f"No permanent {event.from_department} access left", not permanent_old, ", ".join(permanent_old)),
        Check(
            f"{event.from_department} access on a transition window",
            True,
            ", ".join(f"{e} until {held[e].expires_at[:10]}" for e in windowed_old) or "none",
        ),
        Check("Birthright access intact", not missing_birthright, ", ".join(missing_birthright)),
        Check(
            f"{event.to_department} role fully granted",
            not missing_role,
            "pending: " + ", ".join(missing_role) if missing_role else "",
        ),
        Check("No separation-of-duties conflicts", not violations, "; ".join(str(v) for v in violations)),
        Check("Ad-hoc access has a manager decision", all(held[e].source == "adhoc-kept" for e in adhoc), ", ".join(adhoc)),
    ]


def write_review(
    out_dir: str | Path,
    directory: Directory,
    audit: AuditLog,
    catalog: Catalog,
    sod_rules: list[SodRule],
    event: HREvent,
    result: MoveResult,
    now: datetime,
) -> tuple[Path, Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    user = directory.get_user(event.employee_id)
    rows = access_rows(directory, catalog, event.employee_id)
    checks = run_checks(directory, catalog, sod_rules, event)
    changes = [e for e in audit.entries(event_id=event.event_id)]

    csv_path = out / f"review-{event.employee_id}.csv"
    with csv_path.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            ["employee_id", "entitlement", "system", "name", "source", "granted_at", "granted_by", "expires_at", "sensitive"]
        )
        for r in rows:
            writer.writerow(
                [
                    event.employee_id,
                    r.entitlement,
                    r.system,
                    r.name,
                    r.source,
                    r.granted_at,
                    r.granted_by,
                    r.expires_at,
                    r.sensitive,
                ]
            )

    lines = [
        f"# Access review: {user.display_name} ({event.employee_id})",
        "",
        f"- Move: {event.from_department} to {event.to_department}, effective {event.effective_date}",
        f"- New manager: {event.manager}",
        f"- HR event: {event.event_id}",
        f"- Workflow status: **{result.status}**",
        f"- Generated: {now.strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        "## Checks",
        "",
    ]
    for c in checks:
        mark = "PASS" if c.passed else "FAIL"
        lines.append(f"- {mark}: {c.label}" + (f" ({c.detail})" if c.detail else ""))
    lines += [
        "",
        "## Current access",
        "",
        "| Entitlement | System | Source | Granted by | Expires | Sensitive |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r.entitlement} | {r.system} | {r.source} | {r.granted_by} | {r.expires_at[:10] or '-'} | {'yes' if r.sensitive else ''} |"
        )
    lines += [
        "",
        "## Changes made for this event",
        "",
        "| Time (UTC) | Action | Entitlement | Reason | Approver |",
        "|---|---|---|---|---|",
    ]
    for e in changes:
        lines.append(f"| {e.ts[:19].replace('T', ' ')} | {e.action} | {e.entitlement} | {e.reason} | {e.approver or '-'} |")
    lines.append("")
    md_path = out / f"review-{event.employee_id}.md"
    md_path.write_text("\n".join(lines))
    return md_path, csv_path
