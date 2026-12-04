"""Command line entry point: python -m iam_mover run"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, date, datetime
from pathlib import Path

from .audit import AuditLog
from .directory import Directory, connect
from .models import Catalog, InputError, load_approvals, load_events, load_sod_rules
from .review import write_review
from .seed import seed_directory
from .workflow import process_event, sweep_expired

ROOT = Path(__file__).resolve().parent.parent


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="iam-mover", description="Process HR mover events against a mock directory.")
    sub = p.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="process the HR feed")
    run.add_argument("--events", default=str(ROOT / "data/hr_events.json"))
    run.add_argument("--approvals", default=str(ROOT / "data/approvals.json"))
    run.add_argument("--seed", default=str(ROOT / "data/seed_users.json"))
    run.add_argument("--roles", default=str(ROOT / "config/roles.json"))
    run.add_argument("--sod", default=str(ROOT / "config/sod_rules.json"))
    run.add_argument("--db", default="out/directory.db", help="SQLite file for the mock directory and audit log")
    run.add_argument("--out", default="out", help="where reports and audit exports go")
    run.add_argument("--as-of", help="pretend today is this date (YYYY-MM-DD)")
    run.add_argument("--reset", action="store_true", help="rebuild the directory from the seed file first")
    return p


def run(args: argparse.Namespace) -> int:
    now = (
        datetime.now(UTC)
        if not args.as_of
        else datetime.combine(date.fromisoformat(args.as_of), datetime.min.time(), UTC).replace(hour=9)
    )
    db = Path(args.db)
    db.parent.mkdir(parents=True, exist_ok=True)
    if args.reset and db.exists():
        db.unlink()
    fresh = not db.exists()

    catalog = Catalog.load(args.roles)
    sod_rules = load_sod_rules(args.sod)
    events = sorted(load_events(args.events), key=lambda e: (e.effective_date, e.event_id))
    approvals = load_approvals(args.approvals)

    conn = connect(db)
    directory, audit = Directory(conn, catalog), AuditLog(conn)
    if fresh:
        print(f"seeded {seed_directory(directory, args.seed, now)} users into {db}")

    exit_code = 0
    for event in events:
        result = process_event(directory, audit, catalog, sod_rules, event, approvals, now)
        user = directory.get_user(event.employee_id)
        who = user.display_name if user else event.employee_id
        print(f"\n{event.event_id}  {who}: {event.from_department} -> {event.to_department}  [{result.status}]")
        for label, items in (
            ("revoked", result.revoked),
            ("on transition window", result.scheduled),
            ("kept ad-hoc", result.kept),
            ("granted", result.granted),
            ("waiting for approval", result.pending),
        ):
            if items:
                print(f"  {label}: {', '.join(items)}")
        if result.message:
            print(f"  note: {result.message}")
        if result.status in ("BLOCKED_SOD", "REJECTED"):
            exit_code = 2
        if result.status not in ("DEFERRED", "REJECTED"):
            md, _ = write_review(args.out, directory, audit, catalog, sod_rules, event, result, now)
            print(f"  review: {md}")

    swept = sweep_expired(directory, audit, catalog, now)
    if swept:
        print(f"\nexpired transition access removed: {', '.join(swept)}")
    audit.export(args.out)
    print(f"\naudit log: {audit.count()} entries -> {Path(args.out) / 'audit.csv'}")
    return exit_code


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return run(args)
    except (InputError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
