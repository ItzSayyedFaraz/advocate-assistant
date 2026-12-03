# Dashboard metrics — definitions

Every number on the dashboard is calculated at request time from stored records (`GET /api/v1/dashboard/`, code in `backend/apps/cases/dashboard.py`). Nothing is typed in or cached as a counter.

## Scope

- **Which cases:** only cases the viewer may see — all chamber cases for the senior advocate (or a member with `cases.view_all`), otherwise only cases assigned to that member.
- **Filters:** court, case type and junior (assigned member) narrow the case set for every figure below.
- **Period** (`from`–`to`, default: 1st of this month → today) applies only to the figures marked *(period)*. Counts by status are a snapshot of today.
- **Today** = the current date in India (Asia/Kolkata).

## Case counts

| Metric | Definition |
|---|---|
| Total cases | Number of cases in scope (any status). |
| Active | Cases with status **Active** — being worked on. |
| Pending | Cases with status **Pending** — not progressing (stayed, sine die, awaiting another matter). Set by the advocate. |
| Disposed | Cases with status **Disposed** (an outcome and disposal date are mandatory). |
| Disposed in period *(period)* | Disposed cases whose **disposal date** falls in the period. |
| Disposed by outcome | Disposed cases counted by outcome: allowed, dismissed, settled, withdrawn, other. |

## Hearings

| Metric | Definition |
|---|---|
| Today's hearings | Hearing entries dated today for cases in scope. |
| Next 7 days | Hearing entries dated tomorrow up to 7 days ahead (max 20 listed). |
| Diary not updated | Hearing entries dated **before today** with nothing recorded (no "what happened", no order, no next date) for cases that are not disposed. This is the "overdue" list. |
| Case "next date" | Earliest hearing entry from today onward; a hearing today stops counting once its outcome is recorded. |

## Fees (only for members with both `fees.view` and `dashboard.view_finance`)

All amounts are records of money paid directly to the advocate. Voided entries are ignored.

| Metric | Definition |
|---|---|
| Fees received in period *(period)* | Sum of payments whose **payment date** is in the period, for cases in scope. |
| Total fees agreed | Sum of "fee agreed" on cases in scope. |
| Outstanding | Total fees agreed + expenses on those cases − all payments on those cases (never shown below ₹0). Payments or expenses not linked to a case are counted on the client's ledger, not here. |

## Tasks and reviews

| Metric | Definition |
|---|---|
| Tasks due today | Open tasks (any status except Done) assigned to the viewer with deadline = today. With the junior filter, a task manager (`tasks.assign`) sees that member's tasks instead. |
| Overdue tasks | Same scope, deadline before today. |
| Waiting for your review | Open review requests the viewer may decide (owner or `reviews.approve`, or the creator of a submitted task), excluding the viewer's own submissions. |

### Workload view (`GET /api/v1/tasks/workload/`)

Per active member: **open** = tasks not Done; **overdue** = open with deadline before today; **in review** = status "Submitted for review"; **done this month** = status Done with completion date in the current calendar month. Managers see every member, others only themselves.

## Not yet available

Today's appointments (Phase 6) returns `null` and is shown as "Coming in a later release" — never as 0.
