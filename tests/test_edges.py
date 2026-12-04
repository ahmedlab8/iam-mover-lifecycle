import csv
import json

import pytest

from iam_mover import cli, scim, sod
from iam_mover.models import Approval, InputError, SodRule

from conftest import ROOT, approval, make_event


def test_scim_group_patch_round_trip():
    assert scim.member_ops(scim.add_member("E1")) == [("add", "E1")]
    assert scim.member_ops(scim.remove_member("E1")) == [("remove", "E1")]
    assert scim.remove_member("E1")["schemas"] == [scim.PATCH_OP]


def test_scim_rejects_non_patchop_payload():
    with pytest.raises(ValueError, match="PatchOp"):
        scim.member_ops({"schemas": ["something-else"], "Operations": []})


def test_scim_user_patch_carries_department_and_manager():
    attrs = scim.user_attributes(scim.update_user("Marketing", "priya.raman"))
    assert attrs == {"department": "Marketing", "manager": "priya.raman"}


def test_sod_check_finds_pairs_only_when_both_present():
    rules = [SodRule("R1", "x", ("a", "b"))]
    assert sod.check(["a"], rules) == []
    assert [v.entitlements for v in sod.check(["a", "b", "c"], rules)] == [("a", "b")]


def test_wildcard_approval_grants_everything(env):
    raw = Approval.from_dict({"event_id": "HR-TEST-1", "approver": "priya.raman", "grants": "*"})
    assert env.move(make_event(), {"HR-TEST-1": raw}).status == "COMPLETED"


def test_roles_file_references_only_defined_entitlements(tmp_path):
    bad = json.loads((ROOT / "config/roles.json").read_text())
    bad["departments"]["Sales"].append("ghost-app")
    path = tmp_path / "roles.json"
    path.write_text(json.dumps(bad))
    from iam_mover.models import Catalog

    with pytest.raises(InputError, match="ghost-app"):
        Catalog.load(path)


def test_review_report_passes_after_clean_move(env, tmp_path):
    from iam_mover.review import run_checks, write_review

    from conftest import NOW

    event = make_event(transition_days=7)
    result = env.move(event, approval())
    assert all(c.passed for c in run_checks(env.directory, env.catalog, env.sod_rules, event))
    md, csv_path = write_review(tmp_path, env.directory, env.audit, env.catalog, env.sod_rules, event, result, NOW)
    text = md.read_text()
    assert "FAIL" not in text and "Dana Whitfield" in text
    rows = list(csv.DictReader(csv_path.open()))
    assert {r["entitlement"] for r in rows} >= {"email", "hubspot", "crm-sales-group"}
    assert "salesforce" not in {r["entitlement"] for r in rows}


def test_review_flags_leftover_sales_access(env):
    from iam_mover.review import run_checks

    event = make_event()
    checks = run_checks(env.directory, env.catalog, env.sod_rules, event)  # before the move runs
    leftover = next(c for c in checks if c.label.startswith("No permanent"))
    assert not leftover.passed and "salesforce" in leftover.detail


def test_cli_end_to_end_and_rerun(tmp_path, capsys):
    args = ["run", "--db", str(tmp_path / "d.db"), "--out", str(tmp_path / "out"), "--as-of", "2026-12-04", "--reset"]
    assert cli.main(args) == 2  # Marcus is blocked by SoD, so the exit code says so
    first = capsys.readouterr().out
    assert "HR-2026-1187" in first and "[COMPLETED]" in first and "[BLOCKED_SOD]" in first
    assert (tmp_path / "out/review-E1042.md").exists()
    rows = list(csv.DictReader((tmp_path / "out/audit.csv").open()))
    assert len(rows) == 13

    assert cli.main(args[:-1]) == 2  # same run again, no --reset
    second = capsys.readouterr().out
    assert "[NOOP]" in second
    assert len(list(csv.DictReader((tmp_path / "out/audit.csv").open()))) == 13


def test_cli_reports_bad_input(tmp_path, capsys):
    bad = tmp_path / "events.json"
    bad.write_text(json.dumps([{"event_id": "X"}]))
    assert cli.main(["run", "--events", str(bad), "--db", str(tmp_path / "d.db"), "--out", str(tmp_path)]) == 1
    assert "missing" in capsys.readouterr().err
