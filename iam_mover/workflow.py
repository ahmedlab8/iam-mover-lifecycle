"""The mover workflow.

Plan from state, not from history: the target set is birthright + new department role + anything
the new manager explicitly kept. Everything the person holds that is not in the target set is
removed. Because the plan is computed from what the directory holds right now, running the same
event twice does nothing the second time.

Order of operations: SoD check, revokes, attribute update, grants. Old access goes before new
access arrives so the two never overlap.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from . import scim, sod
from .audit import AuditLog
from .directory import Directory
from .models import Approval, Catalog, HREvent, SodRule

COMPLETED = "COMPLETED"
PENDING_APPROVAL = "PENDING_APPROVAL"
BLOCKED_SOD = "BLOCKED_SOD"
DEFERRED = "DEFERRED"
REJECTED = "REJECTED"
NOOP = "NOOP"


@dataclass
class MoveResult:
    event_id: str
    employee_id: str
    status: str
    message: str = ""
    revoked: list[str] = field(default_factory=list)
    granted: list[str] = field(default_factory=list)
    pending: list[str] = field(default_factory=list)
    scheduled: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)
    violations: list[sod.Violation] = field(default_factory=list)


def _day_start(day) -> datetime:
    return datetime(day.year, day.month, day.day, tzinfo=UTC)


def process_event(
    directory: Directory,
    audit: AuditLog,
    catalog: Catalog,
    sod_rules: list[SodRule],
    event: HREvent,
    approvals: dict[str, Approval],
    now: datetime,
) -> MoveResult:
    result = MoveResult(event.event_id, event.employee_id, NOOP)

    def log(action: str, ent: str, reason: str, approver: str = "") -> None:
        info = catalog.entitlements.get(ent)
        audit.record(
            now=now,
            event_id=event.event_id,
            employee_id=event.employee_id,
            action=action,
            entitlement=ent,
            system=info.system if info else "",
            reason=reason,
            approver=approver,
        )

    def log_once(action: str, ent: str, reason: str, approver: str = "") -> None:
        if not audit.exists(event.event_id, action, ent):
            log(action, ent, reason, approver)

    def reject(message: str) -> MoveResult:
        result.status, result.message = REJECTED, message
        log_once("EVENT_REJECTED", "-", message)
        return result

    if event.effective_date > now.date():
        result.status, result.message = DEFERRED, f"effective {event.effective_date}, not due yet"
        return result

    user = directory.get_user(event.employee_id)
    if user is None:
        return reject(f"unknown employee {event.employee_id}")
    if event.to_department not in catalog.departments or event.from_department not in catalog.departments:
        return reject(f"unknown department in {event.from_department} -> {event.to_department}")
    if user.department not in (event.from_department, event.to_department):
        return reject(f"directory says {user.department}, HR event says {event.from_department} -> {event.to_department}")

    # The approval only counts if it comes from the manager named on the HR event.
    approval = approvals.get(event.event_id)
    if approval and approval.approver.lower() != event.manager.lower():
        log_once("APPROVAL_REJECTED", "-", f"{approval.approver} is not the new manager ({event.manager})", approval.approver)
        approval = None
    approver = approval.approver if approval else ""

    current = directory.memberships(user.user_id)
    role_items = catalog.role(event.to_department)
    kept_adhoc = [e for e in current if catalog.classify(e) == "adhoc" and approval and e in approval.keep]
    target = set(catalog.birthright) | set(role_items) | set(kept_adhoc)

    # What goes away, and what gets a short transition window instead of an immediate cut.
    transition_end = _day_start(event.effective_date + timedelta(days=event.transition_days))
    to_revoke: list[tuple[str, str]] = []
    to_schedule: list[str] = []
    still_open: list[str] = []
    for ent, membership in sorted(current.items()):
        if ent in target:
            continue
        info = catalog.entitlements.get(ent)
        if membership.expires_at is not None:
            if now >= datetime.fromisoformat(membership.expires_at):
                to_revoke.append((ent, "transition window ended"))
            else:
                still_open.append(ent)
        elif info and info.transition_ok and event.transition_days and now < transition_end:
            to_schedule.append(ent)
        elif catalog.classify(ent) == "adhoc":
            to_revoke.append((ent, "ad-hoc access not carried over by the new manager"))
        else:
            to_revoke.append((ent, f"{event.from_department}-only access, not part of the {event.to_department} role"))

    # SoD runs on everything the person would hold afterwards, approved or not.
    would_hold = target | set(to_schedule) | set(still_open)
    violations = sod.check(would_hold, sod_rules)
    if violations:
        result.status, result.violations = BLOCKED_SOD, violations
        result.message = "; ".join(str(v) for v in violations)
        for v in violations:
            log_once("BLOCKED_SOD", " + ".join(v.entitlements), str(v), approver)
        return result

    changed = False
    for ent, reason in to_revoke:
        directory.patch_group(catalog.entitlements[ent].group_id, scim.remove_member(user.user_id), now=now)
        log("REVOKE", ent, reason, "policy")
        result.revoked.append(ent)
        changed = True

    for ent in to_schedule:
        directory.set_transition(user.user_id, ent, transition_end)
        log("SCHEDULE_REVOKE", ent, f"transition window until {transition_end.date()}", "policy")
        result.scheduled.append(ent)
        changed = True

    for ent in kept_adhoc:
        if current[ent].source != "adhoc-kept":
            directory.set_source(user.user_id, ent, "adhoc-kept")
            log("KEEP", ent, f"manager kept ad-hoc access through the move to {event.to_department}", approver)
            changed = True
    result.kept = list(kept_adhoc)

    if user.department != event.to_department or user.manager != event.manager:
        directory.patch_user(user.user_id, scim.update_user(event.to_department, event.manager))
        log(
            "ATTRIBUTE_UPDATE",
            "-",
            f"department {user.department} -> {event.to_department}, manager {user.manager} -> {event.manager}",
            "hr-feed",
        )
        changed = True

    # Birthright is automatic. Role access needs the manager's yes.
    for ent in catalog.birthright:
        if ent not in current:
            directory.patch_group(
                catalog.entitlements[ent].group_id,
                scim.add_member(user.user_id),
                source="birthright",
                granted_by="policy",
                now=now,
            )
            log("GRANT", ent, "birthright access", "policy")
            result.granted.append(ent)
            changed = True
    for ent in role_items:
        if ent in current:
            continue
        if approval and approval.allows_grant(ent):
            directory.patch_group(
                catalog.entitlements[ent].group_id, scim.add_member(user.user_id), source="role", granted_by=approver, now=now
            )
            log("GRANT", ent, f"{event.to_department} role access", approver)
            result.granted.append(ent)
            changed = True
        else:
            log_once("PENDING_APPROVAL", ent, f"waiting for {event.manager} to approve", "")
            result.pending.append(ent)

    if result.pending:
        result.status = PENDING_APPROVAL
        result.message = f"{len(result.pending)} grant(s) waiting for approval from {event.manager}"
    elif changed:
        result.status = COMPLETED
    return result


def sweep_expired(directory: Directory, audit: AuditLog, catalog: Catalog, now: datetime) -> list[str]:
    """Remove transition access whose window has closed. Safe to run on a schedule."""
    removed = []
    for m in directory.expired(now):
        info = catalog.entitlements.get(m.entitlement_id)
        directory.patch_group(info.group_id, scim.remove_member(m.user_id), now=now)
        audit.record(
            now=now,
            event_id="SWEEP",
            employee_id=m.user_id,
            action="REVOKE",
            entitlement=m.entitlement_id,
            system=info.system,
            reason=f"transition window ended {m.expires_at}",
            approver="policy",
        )
        removed.append(f"{m.user_id}:{m.entitlement_id}")
    return removed
