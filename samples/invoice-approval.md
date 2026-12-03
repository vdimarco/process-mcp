# Invoice approval: step table

FICTIONAL DATA for the demo. It is the same process as `invoice-approval.mmd`, written as a table. `parse_map` must return the same steps from both files.

Work is touch time. Wait is queue time before the step starts. Volume is per month. Rules is how rule-bound the step is.

| ID | Step | Who | Work | Wait | Volume | Rules | Judgment | Inputs | Outputs | System | Next |
|---|---|---|---|---|---|---|---|---|---|---|---|
| S1 | Vendor emails invoice PDF | Vendor | | | 900/mo | | | | invoice PDF | email | S2 |
| S2 | Key invoice header into ERP | AP Clerk | 6m | 1d | 900/mo | high | no | invoice PDF | ERP invoice draft | shared inbox, ERP | S3 |
| S3 | Three-way match: PO, receipt, invoice | AP Clerk | 8m | 4h | 900/mo | high | no | ERP invoice draft, PO, goods receipt | match result | ERP | D1 |
| D1 | Match OK? | AP Clerk | | | 900/mo | high | no | | | | yes: S6; no: S4 |
| S4 | Email buyer about mismatch | AP Clerk | 5m | 1d | 180/mo | medium | no | match result | mismatch email | email | S5 |
| S5 | Resolve mismatch with vendor and warehouse | Buyer | 20m | 3d | 180/mo | low | yes | mismatch email | corrected PO or credit note | email, phone, ERP | S3 |
| S6 | Route for approval by amount | AP Clerk | 2m | 2h | 900/mo | high | no | matched invoice | approval request | ERP | up to 5k: S7; over 5k: S8 |
| S7 | Approve invoice up to 5k | Department Manager | 3m | 2d | 760/mo | medium | yes | approval request | approval | email | S9 |
| S8 | Approve invoice over 5k | Controller | 10m | 3d | 140/mo | low | yes | approval request, budget report | approval | email, spreadsheet | S9 |
| S9 | Code GL account and tax | AP Clerk | 4m | 1d | 900/mo | high | no | approved invoice | coded invoice | ERP | S10 |
| S10 | Run weekly payment batch | AP Manager | 30m | 5d | 4/mo | medium | yes | coded invoices, cash position | payment batch | ERP, bank portal | S11 |
| S11 | Send remittance email | AP Clerk | 2m | 1d | 900/mo | high | no | payment batch | remittance email | email | E1 |
| E1 | Invoice paid | AP Manager | | | | | | | | | |

## What the demo should show

Touch time per invoice is about 25 minutes. Elapsed time is about 10 days on the happy path and up to 15 with a mismatch. Nearly all of the elapsed time is waiting. The best agent candidates are S2 and S3 (rule-bound, high volume, a day of queue time), then S9 and S11. S5, S7 and S8 need human judgment, so the agent drafts and a person approves. The main pitch: the cost is in the waits and handoffs, which you only see once the process is mapped.
