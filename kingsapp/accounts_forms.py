import uuid
from django import forms
from django.utils import timezone
from .models import MonthlyAccounts, AccountsTransaction, AccountsCategory, ReserveFund


class StyledForm(forms.ModelForm):
    version = forms.IntegerField(widget=forms.HiddenInput, initial=0)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'form-control')
            if isinstance(field, forms.DateField):
                field.widget = forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}, format='%Y-%m-%d')
            if isinstance(field.widget, forms.Textarea):
                field.widget.attrs['rows'] = 2


class PeriodForm(StyledForm):
    class Meta:
        model = MonthlyAccounts
        fields = ['reporting_month', 'reporting_year', 'opening_balance', 'opening_liabilities',
                  'opening_service_obligation', 'opening_profit_obligation', 'opening_adjustment_reason',
                  'statement_date', 'service_charge_percentage', 'service_charge_override', 'override_reason',
                  'total_number_of_shares', 'proposed_distribution_date', 'loan_policy', 'policy_reason', 'remarks']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            for name in ('reporting_month', 'reporting_year', 'opening_balance', 'opening_liabilities',
                         'opening_service_obligation', 'opening_profit_obligation', 'opening_adjustment_reason'):
                self.fields[name].disabled = True
            self.initial['version'] = self.instance.version


class TransactionForm(StyledForm):
    submission_key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)

    class Meta:
        model = AccountsTransaction
        fields = ['transaction_date', 'transaction_type', 'category', 'particulars', 'amount',
                  'payment_method', 'reference_number', 'reserve', 'remarks']

    def __init__(self, *args, period, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.monthly_accounts = period
        self.initial['version'] = period.version
        self.fields['category'].queryset = AccountsCategory.objects.filter(active=True).exclude(role__in=['service', 'profit'])
        self.fields['reserve'].queryset = period.reserves.filter(released=False)
        self.fields['particulars'].widget.attrs.update(minlength=5, placeholder='Describe the income or specific expense')
        self.fields['amount'].widget.attrs['min'] = '0.01'
        self.fields['transaction_date'].initial = timezone.localdate
        self.fields['transaction_date'].widget.attrs['max'] = timezone.localdate().isoformat()
        if self.instance.pk:
            self.initial['submission_key'] = self.instance.submission_key

    def clean_particulars(self):
        value = self.cleaned_data['particulars'].strip()
        if len(value) < 5:
            raise forms.ValidationError('Describe the transaction in at least 5 characters.')
        return value


class ReserveForm(StyledForm):
    class Meta:
        model = ReserveFund
        fields = ['category', 'description', 'reserved_amount', 'applicable_month', 'applicable_year', 'released', 'remarks']

    def __init__(self, *args, period, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.monthly_accounts = period
        self.initial['version'] = period.version


class WorkflowForm(forms.Form):
    version = forms.IntegerField(widget=forms.HiddenInput)
    action = forms.ChoiceField(choices=[('finalize', 'Finalize'), ('reopen', 'Reopen'), ('complete', 'Complete zero-value distribution'),
        ('service', 'Pay service charge'), ('profit', 'Pay profit distribution'),
        ('inherited_service', 'Pay carried service charge'), ('inherited_profit', 'Pay carried profit')])
    payment_date = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}))
    payment_method = forms.ChoiceField(choices=AccountsTransaction._meta.get_field('payment_method').choices)
    reference_number = forms.CharField(max_length=100, required=False)
    reason = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 2, 'class': 'form-control'}))

    def clean(self):
        data = super().clean()
        if data.get('action') not in ('finalize', 'reopen', 'complete') and not data.get('payment_date'):
            self.add_error('payment_date', 'Enter the actual completed payment date.')
        return data
