# iam-mover-lifecycle

[![ci](https://github.com/ahmedlab8/iam-mover-lifecycle/actions/workflows/ci.yml/badge.svg)](https://github.com/ahmedlab8/iam-mover-lifecycle/actions/workflows/ci.yml)

A small, runnable version of the "mover" part of identity lifecycle management. An employee moves from Sales to Marketing. Their Marketing access has to show up, and their Sales access has to go away.

## The problem

Joiners and leavers get most of the attention. Movers are where access piles up. Someone changes teams, gets the new tools, and keeps the old ones because nobody ever raises a ticket to take them away. A few transfers later they hold access to CRM, commission data and ad spend all at once. Auditors call this privilege creep.

This project handles one department change end to end:

- reads the HR event (who, from, to, new manager, effective date)
- compares what the person has with what the new role should have
- removes everything that belongs to neither the new role nor the common baseline
- grants the new role's access once the new manager approves it
- refuses the move if it would create a separation-of-duties conflict
- writes every change to an audit log and produces an access review

Everything runs locally against a mock directory (SQLite), so there is nothing to sign up for. Changes go to the directory as SCIM style PatchOp payloads, so the connector is the only part you would replace to point it at Entra ID or Okta.

## How it works

```mermaid
flowchart LR
  hr[HR event<br/>Sales to Marketing] --> plan
  roles[(roles.json<br/>birthright + dept roles)] --> plan
  dir[(Directory<br/>current access)] --> plan
  plan{Plan<br/>target vs current} --> sod{SoD check}
  sod -- conflict --> block[Blocked, nothing changes,<br/>logged]
  sod -- clean --> revoke[Revoke old access<br/>or schedule a short window]
  revoke --> grant[Grant new access]
  mgr[Manager approval] --> grant
  grant --> audit[(Audit log)]
  revoke --> audit
  audit --> review[Access review<br/>MD + CSV]
```

The rules, in short:

- **Birthright** (email, Slack, VPN, HR portal) stays. It is granted automatically if it is missing.
- **Role access** is the department's list in `config/roles.json`. Marketing gets HubSpot, Adobe, Canva, the marketing drive, analytics and ad spend requests.
- **Old role access** is revoked. Low-risk items (the Sales drive, the CRM group) can stay for a short transition window set on the HR event, up to 14 days. Sensitive items such as commission reports and Salesforce never get a window.
- **Ad-hoc access** (granted outside the role model, like Salesforce admin) is revoked by default. The new manager can keep it explicitly, and that decision is logged.
- **Approval** is required for all role grants. It only counts if it comes from the manager named on the HR event. Revokes do not wait for anyone.
- **SoD** is checked on what the person would hold afterwards. The sample rule is that nobody both requests and approves ad spend. A violation stops the whole move. Nothing is half applied.
- **Reruns are safe.** The plan comes from what the directory holds right now, so running the same event again changes nothing and writes nothing.

## Run it

Python 3.11 or newer. No runtime dependencies.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest
python -m iam_mover run --reset --as-of 2026-12-04
```

`--as-of` fixes the date so the output matches below. Leave it off to use today. Run the same command without `--reset` to see the rerun do nothing. The command exits with 2 when an event is blocked or rejected, which is what you would want from a scheduled job.

Sample data lives in `data/`: three users, two HR events, and the manager's approvals. Reports and the audit export are written to `out/`.

## Sample output

```
seeded 3 users into out/directory.db

HR-2026-1187  Dana Whitfield: Sales -> Marketing  [COMPLETED]
  revoked: commission-reports, salesforce, salesforce-admin
  on transition window: crm-sales-group, sales-shared-drive
  granted: hubspot, adobe-cc, canva, marketing-shared-drive, web-analytics, ad-spend-requester
  review: out/review-E1042.md

HR-2026-1203  Marcus Hale: Sales -> Marketing  [BLOCKED_SOD]
  note: SOD-01: Nobody both requests and approves ad spend (ad-spend-requester + ad-spend-approver)
  review: out/review-E2210.md

audit log: 13 entries -> out/audit.csv
```

Dana's move goes through. Her Salesforce admin role was ad-hoc and her new manager did not keep it, so it is removed. Marcus holds an ad spend approver role from an old project, and his manager chose to keep it. Marketing includes requesting ad spend, so the move is blocked until someone decides which one he keeps.

Full outputs are in [`docs/sample-output/`](docs/sample-output): Dana's [access review](docs/sample-output/review-E1042.md), Marcus's [blocked review](docs/sample-output/review-E2210.md) and the [audit log](docs/sample-output/audit.csv). The audit log has time, HR event, employee, action, entitlement, system, reason and approver for every change. It is append-only in the database; triggers reject updates and deletes.

## Layout

```
iam_mover/
  models.py      HR event, approval and role catalog types
  workflow.py    the mover logic (plan, SoD, revoke, grant)
  sod.py         separation-of-duties rules
  directory.py   mock directory (SQLite)
  scim.py        SCIM PatchOp payload builders
  audit.py       append-only audit log
  review.py      post-move access review (Markdown and CSV)
  cli.py         python -m iam_mover run
config/          roles.json, sod_rules.json
data/            sample users, HR events, approvals
tests/           36 pytest tests
```

To model another department, add its entitlements and role list to `config/roles.json`. Add conflicting pairs to `config/sod_rules.json`.

## Tests

`pytest` runs 36 tests. They cover revoked and granted access, birthright staying put, no leftover Sales access, approval required (and from the right person), SoD blocking, the transition window and its expiry, idempotent reruns, the audit trail, and the CLI end to end. CI runs ruff and the tests on Python 3.11 to 3.13.

## What this is not

It is a model of the workflow, not a product. There is no real IdP connector, no ticketing integration for approvals (they come from a JSON file), and no scheduler. In a real setup the HR feed would come from Workday or similar, approvals from a ticket or access request tool, and `sweep_expired` would run on a timer.

## License

MIT
