"""Settlement ledger. All financial writes go through accounts_services."""
import uuid
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
from django.db.models import Q, F


def money(default=0, **kwargs):
    return models.DecimalField(max_digits=15, decimal_places=2, default=default,
                               validators=[MinValueValidator(Decimal('0'))], **kwargs)


class MonthlyAccounts(models.Model):
    reporting_month = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(12)])
    reporting_year = models.PositiveSmallIntegerField(validators=[MinValueValidator(1900), MaxValueValidator(9999)])
    opening_balance = money()
    statement_date = models.DateField()
    service_charge_percentage = models.DecimalField(max_digits=5, decimal_places=2, default=10,
        validators=[MinValueValidator(0), MaxValueValidator(100)])
    service_charge_override = money(default=None, null=True, blank=True)
    override_reason = models.TextField(blank=True)
    total_number_of_shares = models.PositiveIntegerField(default=8, validators=[MinValueValidator(1)])
    proposed_distribution_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=12, default='Draft', choices=[(x, x) for x in ('Draft', 'Finalized', 'Distributed')])
    remarks = models.TextField(blank=True)
    loan_policy = models.CharField(max_length=12, default='exclude', choices=[
        ('exclude', 'Exclude outstanding loan liabilities'), ('historical', 'Historical reconciliation: include loans')])
    policy_reason = models.TextField(blank=True)
    opening_liabilities = money()
    opening_service_obligation = money()
    opening_profit_obligation = money()
    opening_adjustment_reason = models.TextField(blank=True)
    previous = models.OneToOneField('self', null=True, blank=True, on_delete=models.PROTECT, related_name='successor')
    profit = models.OneToOneField('kingsapp.kingsProfit', null=True, blank=True, on_delete=models.PROTECT, related_name='monthly_accounts')
    snapshot = models.JSONField(default=dict, blank=True)
    version = models.PositiveIntegerField(default=0)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-reporting_year', '-reporting_month']
        constraints = [
            models.UniqueConstraint(fields=['reporting_year', 'reporting_month'], name='accounts_unique_period'),
            models.CheckConstraint(condition=Q(reporting_month__gte=1, reporting_month__lte=12), name='accounts_valid_month'),
            models.CheckConstraint(condition=Q(total_number_of_shares__gt=0), name='accounts_positive_shares'),
            models.CheckConstraint(condition=Q(opening_balance__gte=0, opening_liabilities__gte=0,
                opening_service_obligation__gte=0, opening_profit_obligation__gte=0), name='accounts_nonnegative_opening'),
            models.CheckConstraint(condition=Q(service_charge_percentage__gte=0, service_charge_percentage__lte=100), name='accounts_charge_range'),
            models.CheckConstraint(condition=Q(service_charge_override__isnull=True) | Q(service_charge_override__gte=0), name='accounts_nonnegative_override'),
        ]
        permissions = [('finalize_monthlyaccounts', 'Can finalize monthly accounts'),
            ('distribute_monthlyaccounts', 'Can pay monthly accounts obligations'),
            ('reopen_monthlyaccounts', 'Can reopen unpaid monthly accounts'),
            ('override_monthlyaccounts', 'Can override charges and opening balances')]

    def clean(self):
        if self.service_charge_override is not None and len(self.override_reason.strip()) < 5:
            raise ValidationError({'override_reason': 'Provide a meaningful override reason (at least 5 characters).'})
        if self.loan_policy == 'historical' and len(self.policy_reason.strip()) < 5:
            raise ValidationError({'policy_reason': 'Explain why historical loan treatment is required.'})

    def __str__(self):
        return f'{self.reporting_year}-{self.reporting_month:02d}'


class AccountsCategory(models.Model):
    name = models.CharField(max_length=100, unique=True)
    transaction_type = models.CharField(max_length=3, choices=[('in', 'Cash In'), ('out', 'Cash Out')])
    role = models.CharField(max_length=20, default='ordinary', choices=[(x, x) for x in
        ('ordinary', 'loan_received', 'loan_repayment', 'other_expenses', 'service', 'profit')])
    active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['role'],
            condition=Q(role__in=['loan_received', 'loan_repayment', 'other_expenses', 'service', 'profit']),
            name='accounts_unique_special_category')]

    def clean(self):
        if self.transaction_type == 'out' and self.name.strip().casefold() == 'equipment payment':
            raise ValidationError('Record equipment payments under Other expenses with a meaningful description.')
        expected = 'in' if self.role == 'loan_received' else 'out'
        if self.role != 'ordinary' and self.transaction_type != expected:
            raise ValidationError('Category role does not match cash direction.')
        if self.pk:
            old = type(self).objects.get(pk=self.pk)
            if old.role in ('service', 'profit', 'loan_received', 'loan_repayment', 'other_expenses') and old.role != self.role:
                raise ValidationError('System category roles cannot be reassigned.')
            if (old.role, old.transaction_type) != (self.role, self.transaction_type) and self.accountstransaction_set.exists():
                raise ValidationError('The financial role of a category with transactions cannot change.')

    def __str__(self):
        return self.name


class ReserveFund(models.Model):
    monthly_accounts = models.ForeignKey(MonthlyAccounts, related_name='reserves', on_delete=models.PROTECT)
    category = models.CharField(max_length=30, choices=[(x, x) for x in
        ('House rent', 'Electricity bill', 'Maintenance', 'Equipment', 'Emergency fund', 'Other reserves')])
    description = models.CharField(max_length=250)
    reserved_amount = money()
    utilized_amount = money()
    applicable_month = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(12)])
    applicable_year = models.PositiveSmallIntegerField(validators=[MinValueValidator(1900), MaxValueValidator(9999)])
    released = models.BooleanField(default=False)
    source = models.OneToOneField('self', null=True, blank=True, on_delete=models.PROTECT, related_name='carried_to')
    remarks = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(reserved_amount__gte=0, utilized_amount__gte=0,
            utilized_amount__lte=F('reserved_amount')), name='reserve_valid_utilization'),
            models.UniqueConstraint(fields=['monthly_accounts', 'category', 'applicable_year', 'applicable_month', 'description'], name='reserve_unique_allocation')]

    @property
    def outstanding_balance(self):
        return Decimal('0.00') if self.released else self.reserved_amount - self.utilized_amount

    @property
    def status(self):
        if self.released:
            return 'Released'
        if self.utilized_amount == self.reserved_amount:
            return 'Utilized'
        return 'Partially Utilized' if self.utilized_amount else 'Reserved'

    def __str__(self):
        return f'{self.description} ({self.outstanding_balance:,.2f} BDT)'


class AccountsTransaction(models.Model):
    monthly_accounts = models.ForeignKey(MonthlyAccounts, related_name='transactions', on_delete=models.PROTECT)
    transaction_date = models.DateField()
    transaction_type = models.CharField(max_length=3, choices=[('in', 'Cash In'), ('out', 'Cash Out')])
    category = models.ForeignKey(AccountsCategory, on_delete=models.PROTECT)
    particulars = models.CharField(max_length=300)
    amount = money()
    payment_method = models.CharField(max_length=40, choices=[(x, x) for x in ('Cash', 'Bank', 'Mobile banking', 'Other')])
    reference_number = models.CharField(max_length=100, blank=True)
    remarks = models.TextField(blank=True)
    reserve = models.ForeignKey(ReserveFund, null=True, blank=True, on_delete=models.PROTECT)
    submission_key = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    payment_kind = models.CharField(max_length=24, blank=True, default='')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['transaction_date', 'pk']
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name='accounts_positive_transaction'),
            models.UniqueConstraint(fields=['monthly_accounts', 'payment_kind'], condition=~Q(payment_kind=''), name='accounts_unique_payment'),
            models.UniqueConstraint(fields=['payment_method', 'reference_number'], condition=~Q(reference_number=''), name='accounts_unique_reference')]

    def clean(self):
        if self.amount is not None and (not Decimal(self.amount).is_finite() or self.amount <= 0):
            raise ValidationError({'amount': 'Amount must be positive.'})
        if self.category_id:
            if self.category.transaction_type != self.transaction_type:
                raise ValidationError({'category': 'Category does not match cash direction.'})
            if self.category.role == 'other_expenses' and len(self.particulars.strip()) < 5:
                raise ValidationError({'particulars': 'Describe the specific expense (at least 5 characters).'})
        if self.reserve_id and (self.reserve.monthly_accounts_id != self.monthly_accounts_id or self.transaction_type != 'out'):
            raise ValidationError('Reserve must belong to this statement and may only fund a cash-out.')


class AccountsAudit(models.Model):
    monthly_accounts = models.ForeignKey(MonthlyAccounts, related_name='audit_entries', on_delete=models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    action = models.CharField(max_length=40)
    details = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']
