# Access review: Dana Whitfield (E1042)

- Move: Sales to Marketing, effective 2026-12-01
- New manager: priya.raman
- HR event: HR-2026-1187
- Workflow status: **COMPLETED**
- Generated: 2026-12-04 09:00 UTC

## Checks

- PASS: No permanent Sales access left
- PASS: Sales access on a transition window (crm-sales-group until 2026-12-15, sales-shared-drive until 2026-12-15)
- PASS: Birthright access intact
- PASS: Marketing role fully granted
- PASS: No separation-of-duties conflicts
- PASS: Ad-hoc access has a manager decision

## Current access

| Entitlement | System | Source | Granted by | Expires | Sensitive |
|---|---|---|---|---|---|
| email | Exchange Online | birthright | seed | - |  |
| vpn | GlobalProtect VPN | birthright | seed | - |  |
| slack | Slack | birthright | seed | - |  |
| hr-portal | Workday | birthright | seed | - |  |
| adobe-cc | Adobe | role | priya.raman | - |  |
| canva | Canva | role | priya.raman | - |  |
| ad-spend-requester | Google Ads | role | priya.raman | - | yes |
| web-analytics | Google Analytics 4 | role | priya.raman | - |  |
| hubspot | HubSpot | role | priya.raman | - |  |
| marketing-shared-drive | SharePoint | role | priya.raman | - |  |
| crm-sales-group | Entra ID | transition | seed | 2026-12-15 |  |
| sales-shared-drive | SharePoint | transition | seed | 2026-12-15 |  |

## Changes made for this event

| Time (UTC) | Action | Entitlement | Reason | Approver |
|---|---|---|---|---|
| 2026-12-04 09:00:00 | REVOKE | commission-reports | Sales-only access, not part of the Marketing role | policy |
| 2026-12-04 09:00:00 | REVOKE | salesforce | Sales-only access, not part of the Marketing role | policy |
| 2026-12-04 09:00:00 | REVOKE | salesforce-admin | ad-hoc access not carried over by the new manager | policy |
| 2026-12-04 09:00:00 | SCHEDULE_REVOKE | crm-sales-group | transition window until 2026-12-15 | policy |
| 2026-12-04 09:00:00 | SCHEDULE_REVOKE | sales-shared-drive | transition window until 2026-12-15 | policy |
| 2026-12-04 09:00:00 | ATTRIBUTE_UPDATE | - | department Sales -> Marketing, manager tom.briggs -> priya.raman | hr-feed |
| 2026-12-04 09:00:00 | GRANT | hubspot | Marketing role access | priya.raman |
| 2026-12-04 09:00:00 | GRANT | adobe-cc | Marketing role access | priya.raman |
| 2026-12-04 09:00:00 | GRANT | canva | Marketing role access | priya.raman |
| 2026-12-04 09:00:00 | GRANT | marketing-shared-drive | Marketing role access | priya.raman |
| 2026-12-04 09:00:00 | GRANT | web-analytics | Marketing role access | priya.raman |
| 2026-12-04 09:00:00 | GRANT | ad-spend-requester | Marketing role access | priya.raman |
