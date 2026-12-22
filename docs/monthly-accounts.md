# Monthly Accounts Summary

Implemented for King's Confectionery in the existing SalesLook Django application.

## Local use

The new module is at **http://127.0.0.1:8000/kingsapp/monthly-accounts/**.

```powershell
# From E:\Project-django\KingConf
env\Scripts\python.exe -m pip install -r requirements.txt
env\Scripts\python.exe -B manage.py migrate
env\Scripts\python.exe -B manage.py check
env\Scripts\python.exe -B manage.py test --noinput
env\Scripts\python.exe -B manage.py runserver
```

Migrations 0009, 0010 and 0011 have already been applied to this workspace's local database. A pre-migration backup is at `backups/monthly-accounts-before-20261214T161432Z.sqlite3`. Every existing Kings and Pizza business row was compared before/after migration using its original columns; all were unchanged. Only schema, category defaults, content types and permissions were added. No sample accounts or transactions were inserted.

Use an existing superuser, or assign permissions to existing users/groups through Django admin. No existing account was automatically granted financial privileges.

| Role / task | Required `kingsapp` permissions |
|---|---|
| Shareholder reports, charts, exports and audit history | `view_monthlyaccounts` |
| Create periods | above + `add_monthlyaccounts` |
| Edit draft settings | above + `change_monthlyaccounts` |
| Income/expense entry and changes | above + `add_accountstransaction`, `change_accountstransaction` |
| Delete draft transactions with reason | above + `delete_accountstransaction` |
| Allocate/edit/release reserves | above + `add_reservefund`, `change_reservefund` |
| Finalize | above + `finalize_monthlyaccounts` |
| Record completed payments | above + `distribute_monthlyaccounts` |
| Reopen an unpaid finalized statement | above + `reopen_monthlyaccounts` |
| Manual service charge, opening balance adjustment, historical loan policy | above + `override_monthlyaccounts` |
| Configure categories in admin | staff access + category view/add/change permissions |

An initial nonzero opening balance/liability/obligation requires override permission and an explanation. Later openings are suggested from the latest finalized/distributed period's actual cash. Create periods in chronological order. A draft predecessor must be finalized before the next period is created.

## Workflow

1. Create a statement, confirm its actual opening balances, statement date, reporting period and loan policy.
2. Add actual receipts/payments. Dates are explicitly entered and may be later than the reporting month. Use external reference numbers when available.
3. Allocate reserves separately. To utilize a reserve, select it on an actual cash-out. Cash payment and reserve utilization are committed together.
4. Review the statement and distribution summary, then confirm finalization. This stores an audit snapshot and creates/updates the linked `kingsProfit` record.
5. Record actual service charge and profit payments independently, with payment date, method and reference. The statement becomes Distributed when both current-period obligations are settled. A zero-value allocation can be explicitly completed without creating a fictitious transaction.
6. An unpaid finalized statement can be reopened with permission and a reason. Its old snapshot remains in audit history; its linked distribution amount is set to zero until re-finalized. Statements with completed current-period payments cannot be reopened.
7. Create the next period to carry forward actual cash, outstanding reserve balances, liabilities and unpaid obligations. The source period is frozen. Pay inherited obligations in the successor period, rather than changing its source cash history.

The old Revenue Overview displays linked profits only to accounts viewers. Its edit links route linked records to Monthly Accounts. Existing unlinked legacy profit records retain their old behavior.

## Financial policy and calculations

All money uses Decimal/DecimalField. SQLite totals are summed from individually converted Decimal amounts because SQLite SQL SUM uses binary floating point; databases with native exact numeric aggregation use ORM SUM. Service charges use half-up currency rounding. Per-share allocations round down to cents, and the residual is explicitly allocated to the final share. Legacy, unlinked `kingsProfit` records retain their existing half-up calculation and default eight shares.

- **Actual cash** = opening cash + all actual receipts - all actual payments.
- **Outstanding reserves** = reserved amounts - utilized amounts; released reserves contribute zero.
- **Outstanding loans** = opening liabilities + loan receipts - principal repayments. Repayments cannot exceed recorded liabilities.
- **Allocation cash** = opening cash + receipts - ordinary cash-outs. Workflow payments are excluded from this base to prevent calculating a second profit deduction when an existing obligation is paid.
- **Gross distributable surplus** = allocation cash - outstanding reserves - excluded outstanding loans - opening unpaid obligations.
- **Calculated service charge** = gross surplus x service percentage / 100, rounded to cents.
- **Applied service charge** = authorized manual override, if provided; otherwise calculated charge. Both are visible.
- **Net distributable profit** = gross surplus - applied charge.
- **Actual closing cash** reflects completed payments only.
- **Projected closing cash** = actual cash - all outstanding service/profit obligations.
- **Freely available cash** = actual cash - outstanding reserves - excluded loans - outstanding obligations.

After finalization, profit allocations use the immutable financial snapshot. Cash and outstanding payment obligations continue to reflect completed payments. Draft obligations are clearly labeled as estimates.

The default excludes outstanding loans from distributable funds. Historical reconciliation mode requires override permission and a reason, displays a warning, and includes loan cash in the allocation while continuing to show the liability. This reproduces the supplied Excel figures without silently applying that policy to new periods. This module reports a cash-basis settlement surplus, not accrual accounting profit.

The October fixture reproduces receipts 766,381; actual expenses 459,103; cash 817,278; reserves 449,678; gross surplus 367,600; automatic charge 36,760; override 36,000; net distribution 331,600; per share 41,450; projected closing cash 449,678. Test dates are synthetic and are not asserted as historical source dates.

## Integrity and audit

- Unique reporting year/month; one successor per source period; one carry-forward per source reserve; unique reserve allocation identity.
- UUID submission keys and global nonblank payment-method/reference uniqueness prevent repeated submissions or reuse across settlement periods. When no external reference exists, semantic duplication of manually re-entered transactions cannot be inferred; the audit trail and statement review remain necessary.
- One payment per obligation kind and period. Payments settle the full selected obligation; partial shareholder disbursements are not supported.
- Atomic service operations use a write/version check plus row locks. The write first also protects SQLite, whose `SELECT FOR UPDATE` alone does not lock rows. Stale submissions fail with a reload message. SQLite busy errors roll back and require checking/retrying the submission.
- A multi-threaded test verifies concurrent finalization creates exactly one profit record.
- Changes record actor, timestamp, action and previous/new values. Deleted draft transactions remain reconstructible in audit history. Finalization/reopening snapshots are retained.
- Financial models are not exposed for unrestricted editing in Django admin. Categories are configurable there; financial roles cannot be reassigned once used, and reserved system roles cannot be reassigned at all.
- Default expense choices exclude Equipment payment. Equipment payments use Other expenses, with a meaningful description validated in both browser and backend. Equipment remains a valid reserve category.
- Report views require authentication and view permission, mutation services enforce their specific permissions, POSTs use CSRF, and financial responses are marked no-store.
- Running balances are computed over the complete date/primary-key ordered ledger before filtering, sorting or pagination. Exports always include the complete ledger.

## Exports and presentation

The shared AdminLTE layout, local Bootstrap assets/icons and local Chart.js are reused. No duplicate Bootstrap or Chart.js packages were introduced. There are ten summary cards, five charts, month/year selection, ledger search/sort/pagination, reserve controls, audit history, and a Revenue > Monthly Accounts menu.

Excel exports use openpyxl and PDF exports use ReportLab. Both are listed in requirements. Spreadsheet user strings are explicitly stored as text to prevent formula execution. PDF/print use A4 landscape with company, dates, full cash ledger, reserves and full financial summary. Charts use JavaScript numbers only for plotting; financial amounts are computed on the server.

## Endpoints

All paths below are relative to `/kingsapp/monthly-accounts/`.

| Endpoint | Purpose |
|---|---|
| `/` or `dashboard/` | Accounts dashboard |
| `transactions/` | Income/expense list and entry links |
| `statement/` | Detailed statement |
| `reserves/` | Reserve management |
| `distribution/` | Review and authorized workflow |
| `history/` | Monthly statements and audit events |
| `new/` | Create a period |
| `<period_id>/settings/` | Draft settings |
| `<period_id>/transactions/add/` | Add transaction |
| `<period_id>/transactions/<id>/edit/` | Edit transaction |
| `transactions/<id>/delete/` | POST-only authorized deletion |
| `<period_id>/reserves/add/` | Allocate reserve |
| `<period_id>/reserves/<id>/edit/` | Edit/release reserve |
| `<period_id>/workflow/` | POST-only finalization, payments, completion, reopening |
| `<period_id>/export/print/` | Printable statement |
| `<period_id>/export/pdf/` | PDF download |
| `<period_id>/export/xlsx/` | Excel download |

Section pages accept `?month=10&year=2026`. Ledger pages also accept `q`, `direction`, `sort` and `page`.

## Migrations

- `0009_accountscategory_kingsprofit_total_shares_and_more`: five ledger/category/audit models, ledger constraints and permissions; adds `kingsProfit.total_shares` defaulting to eight. Existing primary key types are explicitly preserved in models rather than changed.
- `0010_accounts_categories`: seeds only the ten entry categories and two workflow payment categories. Reverse migration preserves category rows to avoid destroying referenced configuration.
- `0011_accountscategory_accounts_unique_special_category`: unique system category roles.

No existing sales, archive or profit amounts are backfilled or recalculated. Deployment to another environment requires the normal migration command. Do not reverse ledger schema migrations after live entries without a deliberate backup/recovery plan.

## Files

Created:

- `.gitignore` (local runtime/bytecode/backup exclusions)
- `kingsapp/accounts_models.py`
- `kingsapp/accounts_services.py`
- `kingsapp/accounts_forms.py`
- `kingsapp/accounts_views.py`
- `kingsapp/accounts_urls.py`
- `kingsapp/accounts_exports.py`
- `kingsapp/templatetags/accounts_filters.py`
- `kingsapp/test_monthly_accounts.py`
- The three migrations listed above
- `templates/kings/accounts/{base,home,form,ledger,summaries,print}.html`
- `static/css/monthly-accounts.css`
- `static/js/monthly-accounts.js`
- `docs/monthly-accounts.md`

Modified:

- `kingsapp/models.py`: imports ledger models, preserves original IDs, supports share count and protects linked profits.
- `kingsapp/profit_calculations.py`: optional share count; legacy default/rounding unchanged.
- `kingsapp/forms.py`, `kingsapp/views.py`, `kingsapp/admin.py`: protect linked profits; category administration.
- `kingsapp/urls.py`: includes accounts routes.
- `kingsapp/tests.py`: aligns an outdated markup assertion with the current template and restores the current migration graph after the historical migration test.
- `templates/base_adminlte.html`: sidebar integration.
- `requirements.txt`: Excel/PDF dependencies.
- Local `db.sqlite3`: additive migrations only, with backup and original-business-row verification.

## Validation and remaining limitations

Automated coverage includes entry/edit/delete, meaningful expense descriptions, running balances, reserve rollback/utilization, service charges, override permission, per-share residual, loan exclusion/repayment, actual-cash carry-forward, freeze/reopening, finalization/payments, stale versions/duplicate references, simultaneous finalization, authorization/CSRF, legacy-view privacy, negative balances/zero shares, Excel reconciliation and PDF/XLSX/print responses. The existing profit, sales entry and migration regression tests also run. Additional regression coverage checks Foodpanda commission, dashboard totals and repeated archival after accounts finalization.

**Final validation: 42 automated tests passed.** Django system checks and `makemigrations kingsapp --check --dry-run` pass. Repository-wide `makemigrations --check` reports pre-existing AutoField/BigAutoField drift in `pizzapp`; it was deliberately not changed. Browser pixel-level/mobile interaction review has not been performed in this environment; responsive markup and all page responses have been exercised by tests.

Existing legacy profits that conflict with a reporting month are never overwritten or silently adopted. Finalization stops for explicit reconciliation. Paid statement reversals are not implemented; only unpaid finalized statements can be reopened. Carry-forward preserves the source's historical snapshot/status and moves responsibility for unpaid obligations to its successor; source reports are historical and must not be summed with successor balances. Periods cannot be inserted before the latest existing period.

These policies are explicit implementation choices, not pending permission requests. If you need retrospective insertion, partial payments or reversal of already-paid distributions, those require additional workflows.
