"""Decimal-only calculations and atomic, permission-checked ledger commands."""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP, ROUND_DOWN

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connections, transaction
from django.db.models import F, Sum
from django.forms.models import model_to_dict
from django.utils import timezone

from .models import (MonthlyAccounts, AccountsTransaction, AccountsCategory,
                     AccountsAudit, ReserveFund, kingsProfit)

ZERO = Decimal('0.00')
CENT = Decimal('0.01')


def rounded(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def require(user, permission):
    if not user.is_authenticated or not user.has_perm('kingsapp.' + permission):
        raise PermissionDenied


def audit(period, user, action, **details):
    def serial(value):
        if isinstance(value, dict):
            return {k: serial(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [serial(v) for v in value]
        return str(value) if value is not None else None
    AccountsAudit.objects.create(monthly_accounts=period, actor=user, action=action, details=serial(details))


def lock_period(pk, version=None, draft=False):
    # A write first also serializes SQLite writers, where SELECT FOR UPDATE is a no-op.
    query = MonthlyAccounts.objects.filter(pk=pk)
    if version is not None:
        query = query.filter(version=version)
    if query.update(version=F('version') + 1, updated_at=timezone.now()) != 1:
        raise ValidationError('This statement changed. Reload before submitting again.')
    period = MonthlyAccounts.objects.select_for_update().get(pk=pk)
    if MonthlyAccounts.objects.filter(previous_id=pk).exists():
        raise ValidationError('This period has been carried forward and is frozen. Use its successor period.')
    if draft and period.status != 'Draft':
        raise ValidationError('Only draft statements can be edited.')
    return period


def summary(period):
    """Payments settle obligations; they must not reduce the profit base a second time."""
    keys = ('transaction_type', 'payment_kind', 'category__role')
    if connections[period._state.db or 'default'].vendor == 'sqlite':
        # SQLite SUM uses binary floating point even for DecimalField. Sum the
        # individually converted, cent-precision values in Decimal instead.
        grouped = {}
        for row in period.transactions.values(*keys, 'amount'):
            key = tuple(row[name] for name in keys)
            grouped[key] = grouped.get(key, ZERO) + row['amount']
        totals = [dict(zip(keys, key), total=amount) for key, amount in grouped.items()]
    else:
        totals = list(period.transactions.values(*keys).annotate(total=Sum('amount')))

    cash_in = sum((r['total'] for r in totals if r['transaction_type'] == 'in'), ZERO)
    cash_out = sum((r['total'] for r in totals if r['transaction_type'] == 'out'), ZERO)
    payments = {r['payment_kind']: r['total'] for r in totals if r['payment_kind']}
    operating_out = sum((r['total'] for r in totals if r['transaction_type'] == 'out' and not r['payment_kind']), ZERO)
    loans = period.opening_liabilities + sum((r['total'] for r in totals if r['category__role'] == 'loan_received'), ZERO)
    loans -= sum((r['total'] for r in totals if r['category__role'] == 'loan_repayment'), ZERO)
    reserves = sum((r.outstanding_balance for r in period.reserves.all()), ZERO)
    actual = period.opening_balance + cash_in - cash_out
    base = period.opening_balance + cash_in - operating_out
    inherited = period.opening_service_obligation + period.opening_profit_obligation
    excluded = max(loans, ZERO) if period.loan_policy == 'exclude' else ZERO
    gross = base - reserves - excluded - inherited
    calculated = rounded(gross * period.service_charge_percentage / Decimal('100'))
    charge = period.service_charge_override if period.service_charge_override is not None else calculated
    net = gross - charge
    if not period.total_number_of_shares:
        raise ValidationError('Number of shares must be greater than zero.')
    per_share = (net / period.total_number_of_shares).quantize(CENT, rounding=ROUND_DOWN)
    residual = net - per_share * period.total_number_of_shares
    # Finalized profit and reserve allocation remain the audited agreement.
    if period.status != 'Draft' and period.snapshot:
        gross, calculated, charge, net, per_share, residual = (
            Decimal(period.snapshot[k]) for k in ('gross_distributable_profit', 'calculated_service_charge',
                'service_charge', 'net_distributable_profit', 'profit_per_share', 'rounding_residual'))
    service_due = max(charge - payments.get('service', ZERO), ZERO)
    profit_due = max(net - payments.get('profit', ZERO), ZERO)
    inherited_service_due = period.opening_service_obligation - payments.get('inherited_service', ZERO)
    inherited_profit_due = period.opening_profit_obligation - payments.get('inherited_profit', ZERO)
    obligations = service_due + profit_due + inherited_service_due + inherited_profit_due
    return dict(opening_balance=period.opening_balance, total_cash_in=cash_in,
        total_cash_out=cash_out, operating_expenses=operating_out,
        available_cash=actual, allocation_cash=base, total_reserve=reserves,
        outstanding_liabilities=loans, excluded_liabilities=excluded,
        earned_receipts=cash_in - sum((r['total'] for r in totals if r['category__role'] == 'loan_received'), ZERO),
        gross_distributable_profit=gross, calculated_service_charge=calculated,
        service_charge=charge, net_distributable_profit=net, profit_per_share=per_share,
        rounding_residual=residual, final_share_amount=per_share+residual, actual_closing_balance=actual,
        projected_closing_balance=actual-obligations, outstanding_service_charge=service_due,
        outstanding_profit=profit_due, inherited_service_due=inherited_service_due,
        inherited_profit_due=inherited_profit_due, outstanding_obligations=obligations,
        freely_available_cash=actual-reserves-excluded-obligations)


def running_ledger(period):
    balance = period.opening_balance
    rows = []
    for entry in period.transactions.select_related('category', 'reserve').order_by('transaction_date', 'pk'):
        balance += entry.amount if entry.transaction_type == 'in' else -entry.amount
        rows.append({'entry': entry, 'balance': balance, 'sequence': len(rows) + 1})
    return rows


def check_override(period, user):
    if period.service_charge_override is not None or period.loan_policy == 'historical':
        require(user, 'override_monthlyaccounts')


@transaction.atomic
def create_period(user, period):
    require(user, 'add_monthlyaccounts')
    check_override(period, user)
    # Only append periods: a linear chain makes ownership of cash and reserves unambiguous.
    last = MonthlyAccounts.objects.order_by('-reporting_year', '-reporting_month').first()
    if last:
        last = lock_period(last.pk)
        if (period.reporting_year, period.reporting_month) <= (last.reporting_year, last.reporting_month):
            raise ValidationError('Create periods in chronological order; backdated overlapping periods are not allowed.')
        if last.status == 'Draft':
            raise ValidationError('Finalize the preceding statement before carrying it forward.')
        values = summary(last)
        expected = values['actual_closing_balance']
        if period.opening_balance != expected:
            require(user, 'override_monthlyaccounts')
            if len(period.opening_adjustment_reason.strip()) < 5:
                raise ValidationError('Explain the opening balance adjustment (at least 5 characters).')
        period.previous = last
        period.opening_liabilities = values['outstanding_liabilities']
        period.opening_service_obligation = values['outstanding_service_charge'] + values['inherited_service_due']
        period.opening_profit_obligation = values['outstanding_profit'] + values['inherited_profit_due']
    elif any((period.opening_balance, period.opening_liabilities,
              period.opening_service_obligation, period.opening_profit_obligation)):
        require(user, 'override_monthlyaccounts')
        if len(period.opening_adjustment_reason.strip()) < 5:
            raise ValidationError('Explain the initial opening balances and obligations.')
    period.created_by = user
    period.full_clean()
    period.save()
    if last:
        for reserve in last.reserves.all():
            if reserve.outstanding_balance:
                ReserveFund.objects.create(monthly_accounts=period, source=reserve,
                    category=reserve.category, description=reserve.description,
                    reserved_amount=reserve.outstanding_balance, applicable_month=reserve.applicable_month,
                    applicable_year=reserve.applicable_year, remarks='Carried forward from ' + str(last))
        audit(last, user, 'carry_forward', successor=period.pk, closing=expected)
    audit(period, user, 'create', values=model_to_dict(period))
    return period


@transaction.atomic
def update_period(user, proposed, version):
    require(user, 'change_monthlyaccounts')
    period = lock_period(proposed.pk, version, draft=True)
    check_override(proposed, user)
    before = model_to_dict(period)
    for field in ('statement_date', 'service_charge_percentage', 'service_charge_override',
                  'override_reason', 'total_number_of_shares', 'proposed_distribution_date',
                  'remarks', 'loan_policy', 'policy_reason'):
        setattr(period, field, getattr(proposed, field))
    period.full_clean()
    period.save()
    audit(period, user, 'update_settings', before=before, after=model_to_dict(period))
    return period


@transaction.atomic
def save_entry(user, entry, version=None):
    require(user, 'change_accountstransaction' if entry.pk else 'add_accountstransaction')
    period = lock_period(entry.monthly_accounts_id, version, draft=True)
    before = None
    if entry.pk:
        old = AccountsTransaction.objects.select_for_update().get(pk=entry.pk, monthly_accounts=period)
        if old.payment_kind:
            raise ValidationError('Workflow payments cannot be edited.')
        before = model_to_dict(old)
        if old.reserve_id:
            reserve = ReserveFund.objects.get(pk=old.reserve_id)
            reserve.utilized_amount -= old.amount
            reserve.save()
        entry.created_by = old.created_by
        entry.submission_key = old.submission_key
    else:
        entry.created_by = user
    if entry.payment_kind or entry.category.role in ('service', 'profit') or not entry.category.active:
        raise ValidationError('Use the payment workflow for service charges and distributions.')
    if period.previous_id:
        last_date = period.previous.transactions.order_by('-transaction_date').values_list('transaction_date', flat=True).first()
        if last_date and entry.transaction_date < last_date:
            raise ValidationError('Transaction date precedes the carried-forward cash cutoff.')
    if entry.transaction_date and entry.transaction_date > timezone.localdate():
        raise ValidationError('Cash entries must represent completed transactions, not future payments.')
    entry.reference_number = entry.reference_number.strip()
    entry.particulars = entry.particulars.strip()
    entry.full_clean()
    if entry.reserve_id:
        reserve = ReserveFund.objects.select_for_update().get(pk=entry.reserve_id, monthly_accounts=period)
        if reserve.released or entry.amount > reserve.outstanding_balance:
            raise ValidationError('Payment exceeds the outstanding reserve.')
        reserve.utilized_amount += entry.amount
        reserve.full_clean()
        reserve.save()
    entry.save()
    values = summary(period)
    if values['outstanding_liabilities'] < ZERO:
        raise ValidationError('Loan repayments exceed recorded loan liabilities.')
    if any(row['balance'] < ZERO for row in running_ledger(period)):
        raise ValidationError('This transaction would make the chronological cash balance negative.')
    audit(period, user, 'edit_transaction' if before else 'add_transaction', before=before, after=model_to_dict(entry))
    return entry


@transaction.atomic
def delete_entry(user, pk, version, reason):
    require(user, 'delete_accountstransaction')
    entry = AccountsTransaction.objects.get(pk=pk)
    period = lock_period(entry.monthly_accounts_id, version, draft=True)
    if len(reason.strip()) < 5 or entry.payment_kind:
        raise ValidationError('Provide a meaningful deletion reason; workflow payments cannot be deleted.')
    before = model_to_dict(entry)
    if entry.reserve_id:
        reserve = ReserveFund.objects.get(pk=entry.reserve_id)
        reserve.utilized_amount -= entry.amount
        reserve.save()
    entry.delete()
    if summary(period)['outstanding_liabilities'] < ZERO or any(r['balance'] < ZERO for r in running_ledger(period)):
        raise ValidationError('Deletion would leave a negative cash balance or loan liability.')
    audit(period, user, 'delete_transaction', before=before, reason=reason)


@transaction.atomic
def save_reserve(user, reserve, version=None):
    require(user, 'change_reservefund' if reserve.pk else 'add_reservefund')
    period = lock_period(reserve.monthly_accounts_id, version, draft=True)
    before = None
    if reserve.pk:
        old = ReserveFund.objects.get(pk=reserve.pk, monthly_accounts=period)
        before = model_to_dict(old)
        reserve.utilized_amount = old.utilized_amount
        reserve.source = old.source
        if old.source_id and reserve.reserved_amount != old.reserved_amount:
            raise ValidationError('Carried reserves may be utilized or released, but not reallocated.')
    reserve.full_clean()
    reserve.save()
    audit(period, user, 'save_reserve', before=before, after=model_to_dict(reserve))
    return reserve


@transaction.atomic
def finalize(user, pk, version=None):
    require(user, 'finalize_monthlyaccounts')
    period = lock_period(pk, version, draft=True)
    period.full_clean()
    check_override(period, user)
    values = summary(period)
    if values['gross_distributable_profit'] < ZERO or values['net_distributable_profit'] < ZERO or values['service_charge'] < ZERO:
        raise ValidationError('Distributable profit and service charge must be nonnegative.')
    if values['freely_available_cash'] < ZERO or values['outstanding_liabilities'] < ZERO:
        raise ValidationError('Cash is insufficient to cover reserves, liabilities and obligations.')
    conflicts = kingsProfit.objects.filter(month__year=period.reporting_year, month__month=period.reporting_month)
    if period.profit_id:
        conflicts = conflicts.exclude(pk=period.profit_id)
    if conflicts.exists():
        raise ValidationError('An existing legacy profit record conflicts with this period. Reconcile it before finalizing; it has not been overwritten.')
    profit = period.profit or kingsProfit(month=date(period.reporting_year, period.reporting_month, 1))
    profit.distributionAmount = values['net_distributable_profit']
    profit.totalProfitAmount = values['gross_distributable_profit']
    profit.total_shares = period.total_number_of_shares
    profit.status = 'Not Given'
    profit.disburseDate = None
    profit.remarks = 'Monthly Accounts ' + str(period)
    profit._accounts_write = True
    profit.full_clean()
    profit.save()
    period.profit = profit
    period.snapshot = {k: str(v) for k, v in values.items()}
    period.status = 'Finalized'
    period.save()
    audit(period, user, 'finalize', snapshot=period.snapshot, profit=profit.pk)
    return period


@transaction.atomic
def pay_obligation(user, pk, kind, payment_date, method, reference='', version=None):
    require(user, 'distribute_monthlyaccounts')
    period = lock_period(pk, version)
    if period.status not in ('Finalized', 'Distributed'):
        raise ValidationError('Finalize this statement before paying obligations.')
    key = {'service': 'outstanding_service_charge', 'profit': 'outstanding_profit',
           'inherited_service': 'inherited_service_due', 'inherited_profit': 'inherited_profit_due'}.get(kind)
    if not key:
        raise ValidationError('Invalid payment type.')
    values = summary(period)
    amount = values[key]
    if amount <= ZERO or period.transactions.filter(payment_kind=kind).exists():
        raise ValidationError('This obligation is zero or has already been paid.')
    if amount > values['actual_closing_balance'] - values['total_reserve'] - values['excluded_liabilities']:
        raise ValidationError('Insufficient unreserved cash for this payment.')
    if payment_date > timezone.localdate():
        raise ValidationError('A completed payment cannot be dated in the future.')
    latest = period.transactions.order_by('-transaction_date').values_list('transaction_date', flat=True).first()
    if payment_date < period.statement_date or (latest and payment_date < latest):
        raise ValidationError('Payment must be on or after the statement date and latest cash transaction.')
    role = 'service' if 'service' in kind else 'profit'
    category = AccountsCategory.objects.get(role=role)
    entry = AccountsTransaction(monthly_accounts=period, transaction_date=payment_date,
        transaction_type='out', category=category, particulars=('Carried-forward ' if kind.startswith('inherited') else '') + category.name,
        amount=amount, payment_method=method, reference_number=reference.strip(),
        created_by=user, payment_kind=kind)
    entry.full_clean()
    entry.save()
    if kind == 'profit':
        period.profit.status = 'Given'
        period.profit.disburseDate = payment_date
        period.profit._accounts_write = True
        period.profit.save()
    after = summary(period)
    if after['outstanding_service_charge'] == ZERO and after['outstanding_profit'] == ZERO:
        period.status = 'Distributed'
        period.save()
    audit(period, user, 'payment', transaction=model_to_dict(entry), after=after)
    return period


@transaction.atomic
def reopen(user, pk, reason, version=None):
    require(user, 'reopen_monthlyaccounts')
    period = lock_period(pk, version)
    if period.status != 'Finalized' or period.transactions.filter(payment_kind__in=['service', 'profit']).exists():
        raise ValidationError('Only finalized statements with no current-period payments can be reopened.')
    if len(reason.strip()) < 5:
        raise ValidationError('Provide a meaningful reopening reason.')
    audit(period, user, 'reopen', reason=reason, snapshot=period.snapshot)
    period.status = 'Draft'
    period.snapshot = {}
    period.profit.distributionAmount = ZERO
    period.profit.status = 'Not Given'
    period.profit._accounts_write = True
    period.profit.save()
    period.save()
    return period


@transaction.atomic
def complete_distribution(user, pk, version=None):
    """Finish a zero-value distribution without inventing a cash transaction."""
    require(user, 'distribute_monthlyaccounts')
    period = lock_period(pk, version)
    if period.status != 'Finalized':
        raise ValidationError('Only finalized statements can complete distribution.')
    values = summary(period)
    if values['outstanding_service_charge'] or values['outstanding_profit']:
        raise ValidationError('Pay outstanding current-period service charges and profit first.')
    period.status = 'Distributed'
    period.profit.status = 'Given'
    period.profit._accounts_write = True
    period.profit.save()
    period.save()
    audit(period, user, 'complete_distribution', summary=values)
    return period
