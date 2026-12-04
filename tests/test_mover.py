from datetime import UTC, datetime, timedelta

import pytest

from iam_mover import workflow

from conftest import BIRTHRIGHT, MARKETING_ROLE, NOW, SALES_ONLY, approval, make_event


def test_sales_only_access_is_revoked(env):
    event = make_event()
    env.move(event, approval())
    held = env.directory.entitlements("E1042")
    for ent in ("salesforce", "commission-reports"):
        assert ent not in held


def test_marketing_access_is_granted(env):
    result = env.move(make_event(), approval())
    held = env.directory.entitlements("E1042")
    assert set(MARKETING_ROLE) <= held
    assert result.status == workflow.COMPLETED
    assert sorted(result.granted) == sorted(MARKETING_ROLE)


def test_birthright_access_is_kept(env):
    env.move(make_event(), approval())
    assert set(BIRTHRIGHT) <= env.directory.entitlements("E1042")
    assert not any(e.action == "REVOKE" and e.entitlement in BIRTHRIGHT for e in env.audit.entries())


def test_no_leftover_sales_access(env):
    env.move(make_event(), approval())
    held = env.directory.entitlements("E1042")
    assert not set(SALES_ONLY) & held
    assert "salesforce-admin" not in held  # ad-hoc admin rights do not follow the person


def test_department_and_manager_updated(env):
    env.move(make_event(), approval())
    user = env.directory.get_user("E1042")
    assert (user.department, user.manager) == ("Marketing", "priya.raman")


def test_marketing_grants_need_manager_approval(env):
    result = env.move(make_event(), {})
    assert result.status == workflow.PENDING_APPROVAL
    assert sorted(result.pending) == sorted(MARKETING_ROLE)
    assert not set(MARKETING_ROLE) & env.directory.entitlements("E1042")
    # old access is still cut, approval only gates the new access
    assert not set(SALES_ONLY) & env.directory.entitlements("E1042")


def test_partial_approval_grants_only_what_was_approved(env):
    result = env.move(make_event(), approval(grants=["hubspot", "canva"]))
    held = env.directory.entitlements("E1042")
    assert {"hubspot", "canva"} <= held
    assert "ad-spend-requester" not in held
    assert result.status == workflow.PENDING_APPROVAL


def test_approval_from_wrong_person_is_ignored_and_logged(env):
    result = env.move(make_event(), approval(approver="tom.briggs"))
    assert result.status == workflow.PENDING_APPROVAL
    assert not set(MARKETING_ROLE) & env.directory.entitlements("E1042")
    assert any(e.action == "APPROVAL_REJECTED" for e in env.audit.entries())


def test_pending_grants_are_applied_when_approval_arrives(env):
    event = make_event()
    env.move(event, {})
    result = env.move(event, approval(), NOW + timedelta(days=1))
    assert result.status == workflow.COMPLETED
    assert set(MARKETING_ROLE) <= env.directory.entitlements("E1042")


def test_pending_is_logged_once_across_reruns(env):
    event = make_event()
    env.move(event, {})
    env.move(event, {})
    pending = [e for e in env.audit.entries() if e.action == "PENDING_APPROVAL"]
    assert len(pending) == len(MARKETING_ROLE)


def test_sod_violation_blocks_the_move(env, marcus_event, sample_approvals):
    before = env.directory.memberships("E2210")
    result = env.move(marcus_event, sample_approvals)
    assert result.status == workflow.BLOCKED_SOD
    assert result.violations[0].rule_id == "SOD-01"
    assert env.directory.memberships("E2210") == before  # nothing half-applied
    assert env.directory.get_user("E2210").department == "Sales"
    assert [e.action for e in env.audit.entries()] == ["BLOCKED_SOD"]


def test_sod_clears_when_manager_does_not_keep_the_conflicting_access(env, marcus_event):
    approvals = approval(event_id=marcus_event.event_id, keep=[])
    result = env.move(marcus_event, approvals)
    assert result.status == workflow.COMPLETED
    held = env.directory.entitlements("E2210")
    assert "ad-spend-approver" not in held
    assert "ad-spend-requester" in held


def test_kept_adhoc_access_is_logged_with_approver(env):
    env.move(make_event(), approval(keep=["salesforce-admin"]))
    assert "salesforce-admin" in env.directory.entitlements("E1042")
    keep = [e for e in env.audit.entries() if e.action == "KEEP"]
    assert keep and keep[0].approver == "priya.raman"


def test_only_the_approved_manager_can_keep_adhoc_access(env):
    env.move(make_event(), approval(approver="tom.briggs", keep=["salesforce-admin"]))
    assert "salesforce-admin" not in env.directory.entitlements("E1042")


def test_rerun_changes_nothing(env):
    event = make_event(transition_days=7)
    env.move(event, approval())
    snapshot = env.directory.memberships("E1042")
    entries = env.audit.count()
    result = env.move(event, approval())
    assert result.status == workflow.NOOP
    assert env.directory.memberships("E1042") == snapshot
    assert env.audit.count() == entries


def test_other_employees_are_untouched(env):
    before = env.directory.memberships("E3001")
    env.move(make_event(), approval())
    assert env.directory.memberships("E3001") == before


def test_transition_window_keeps_low_risk_items_only_until_it_ends(env):
    event = make_event(transition_days=7)  # effective 12-01, window closes 12-08
    result = env.move(event, approval())
    assert sorted(result.scheduled) == ["crm-sales-group", "sales-shared-drive"]
    held = env.directory.memberships("E1042")
    assert held["sales-shared-drive"].expires_at == "2026-12-08T00:00:00+00:00"
    assert "commission-reports" not in held  # sensitive items never get a window

    assert workflow.sweep_expired(env.directory, env.audit, env.catalog, datetime(2026, 12, 7, 23, 0, tzinfo=UTC)) == []
    removed = workflow.sweep_expired(env.directory, env.audit, env.catalog, datetime(2026, 12, 8, 0, 0, tzinfo=UTC))
    assert sorted(removed) == ["E1042:crm-sales-group", "E1042:sales-shared-drive"]
    assert not set(SALES_ONLY) & env.directory.entitlements("E1042")


def test_no_transition_window_when_hr_event_asks_for_none(env):
    result = env.move(make_event(transition_days=0), approval())
    assert result.scheduled == []
    assert "sales-shared-drive" not in env.directory.entitlements("E1042")


def test_event_processed_after_window_revokes_immediately(env):
    event = make_event(transition_days=3)  # window closed 12-04 at 00:00
    result = env.move(event, approval())
    assert "sales-shared-drive" in result.revoked


def test_future_dated_event_is_deferred(env):
    before = env.directory.memberships("E1042")
    result = env.move(make_event(effective_date="2026-12-20"), approval())
    assert result.status == workflow.DEFERRED
    assert env.directory.memberships("E1042") == before
    assert env.audit.count() == 0


def test_event_for_employee_already_in_target_department_is_a_noop(env):
    env.move(make_event(), approval())
    entries = env.audit.count()
    again = make_event(event_id="HR-TEST-9")  # duplicate feed record under a new id
    assert env.move(again, approval("HR-TEST-9")).status == workflow.NOOP
    assert env.audit.count() == entries


def test_event_for_unknown_employee_or_department_is_rejected(env):
    assert env.move(make_event(employee_id="E9999")).status == workflow.REJECTED
    assert env.move(make_event(event_id="HR-TEST-3", to_department="Legal")).status == workflow.REJECTED
    wrong_from = make_event(event_id="HR-TEST-4", from_department="Finance", to_department="Marketing")
    assert env.move(wrong_from).status == workflow.REJECTED  # Dana is in Sales, not Finance


def test_every_change_is_audited_with_who_what_when_why(env):
    env.move(make_event(), approval())
    entries = env.audit.entries(employee_id="E1042")
    changes = [e for e in entries if e.action in ("GRANT", "REVOKE")]
    assert len(changes) == len(MARKETING_ROLE) + 5  # grants + the five Sales items that were cut
    for e in changes:
        assert e.ts == NOW.isoformat()
        assert e.reason and e.system and e.event_id == "HR-TEST-1" and e.actor == "mover-workflow"
    grants = [e for e in changes if e.action == "GRANT"]
    assert {e.approver for e in grants} == {"priya.raman"}


def test_audit_log_is_append_only(env):
    env.move(make_event(), approval())
    with pytest.raises(Exception, match="append-only"):
        env.audit.conn.execute("DELETE FROM audit_log")
    with pytest.raises(Exception, match="append-only"):
        env.audit.conn.execute("UPDATE audit_log SET reason = 'edited'")


@pytest.mark.parametrize("days", [-1, 15])
def test_transition_days_outside_policy_are_rejected(days):
    with pytest.raises(ValueError, match="transition_days"):
        make_event(transition_days=days)
