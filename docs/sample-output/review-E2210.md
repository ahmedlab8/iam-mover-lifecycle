# Access review: Marcus Hale (E2210)

- Move: Sales to Marketing, effective 2026-12-02
- New manager: priya.raman
- HR event: HR-2026-1203
- Workflow status: **BLOCKED_SOD**
- Generated: 2026-12-04 09:00 UTC

## Checks

- FAIL: No permanent Sales access left (salesforce, crm-sales-group, commission-reports, sales-shared-drive)
- PASS: Sales access on a transition window (none)
- PASS: Birthright access intact
- FAIL: Marketing role fully granted (pending: hubspot, adobe-cc, canva, marketing-shared-drive, web-analytics, ad-spend-requester)
- PASS: No separation-of-duties conflicts
- FAIL: Ad-hoc access has a manager decision (ad-spend-approver)

## Current access

| Entitlement | System | Source | Granted by | Expires | Sensitive |
|---|---|---|---|---|---|
| ad-spend-approver | Google Ads | adhoc | seed | - | yes |
| email | Exchange Online | birthright | seed | - |  |
| vpn | GlobalProtect VPN | birthright | seed | - |  |
| slack | Slack | birthright | seed | - |  |
| hr-portal | Workday | birthright | seed | - |  |
| crm-sales-group | Entra ID | role | seed | - |  |
| commission-reports | Power BI | role | seed | - | yes |
| salesforce | Salesforce | role | seed | - |  |
| sales-shared-drive | SharePoint | role | seed | - |  |

## Changes made for this event

| Time (UTC) | Action | Entitlement | Reason | Approver |
|---|---|---|---|---|
| 2026-12-04 09:00:00 | BLOCKED_SOD | ad-spend-requester + ad-spend-approver | SOD-01: Nobody both requests and approves ad spend (ad-spend-requester + ad-spend-approver) | priya.raman |
