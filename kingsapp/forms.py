from django import forms
from .models import kingsSale, kingsProfit
from .profit_calculations import TOTAL_SHARES
from django.core.exceptions import ValidationError
from datetime import date

class SaleDataForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Set a fixed initial value for the entity and make it read-only
        self.initial['entity'] = 'Kings Confectionery'
        self.fields['entity'].widget.attrs['readonly'] = True
        self.fields['entity'].label = "Entity Name"

        # Remove the default '0' from the form fields for a cleaner UI
        if not self.instance.pk:
            self.initial['FMP_sale'] = ''
            self.initial['foodpanda'] = ''

        for field_name, field in self.fields.items():
            field.widget.attrs.update({'class': 'form-input'})

    def clean(self):
        data = super().clean()
        from .models import kingsSalesArchv
        for name in ('FMP_sale', 'foodpanda'):
            if data.get(name) is not None and data[name] < 0:
                self.add_error(name, 'Sales amounts cannot be negative.')
        if data.get('entity') != 'Kings Confectionery':
            self.add_error('entity', 'Invalid sales entity.')
        if data.get('create_date') and data.get('entity'):
            lookup = {'create_date': data['create_date'], 'entity': data['entity']}
            current = kingsSale.objects.filter(**lookup).exclude(pk=self.instance.pk)
            if current.exists() or kingsSalesArchv.objects.filter(**lookup).exists():
                self.add_error('create_date', 'Sales data already exists for the selected date.')
        return data

    class Meta:
        model = kingsSale
        fields = ['entity', 'FMP_sale', 'foodpanda', 'create_date']
        widgets = {
            'create_date': forms.DateInput(attrs={'type': 'date'}),
        }
        labels = {
            'FMP_sale': 'FMP Sale',
            'foodpanda': 'Foodpanda Sale',
        }


from django import forms
from django.core.exceptions import ValidationError
from datetime import date

from .models import kingsProfit


class KingsProfitDataForm(forms.ModelForm):
    total_shares = TOTAL_SHARES

    # ✅ Explicitly define month field to accept YYYY-MM
    month = forms.DateField(
        input_formats=['%Y-%m'],
        widget=forms.DateInput(attrs={
            'type': 'month',
            'class': 'form-control'
        })
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # ✅ Add form-control class to remaining fields
        for field_name, field in self.fields.items():
            field.widget.attrs.setdefault('class', 'form-control')

        # ✅ Disburse date input
        self.fields['disburseDate'].widget.attrs.update({'type': 'date'})

        # ✅ Remarks textarea
        self.fields['remarks'].widget = forms.Textarea(attrs={
            'rows': 2,
            'class': 'form-control',
            'placeholder': 'Enter any additional remarks...'
        })

        # ✅ Default status
        if not self.instance.pk:
            self.initial['status'] = 'Given'

    def clean_month(self):
        month = self.cleaned_data.get('month')

        if month:
            # ✅ Always normalize to first day of month
            month = month.replace(day=1)

            # ✅ Prevent future months
            if month > date.today().replace(day=1):
                raise ValidationError("Cannot add data for future months.")

            # ✅ Duplicate month check (year + month)
            if not self.instance.pk:
                if kingsProfit.objects.filter(
                    month__year=month.year,
                    month__month=month.month
                ).exists():
                    raise ValidationError(
                        f"An entry for {month.strftime('%B %Y')} already exists."
                    )

        return month

    def clean_distributionAmount(self):
        amount = self.cleaned_data.get('distributionAmount')
        if amount is not None and amount < 0:
            raise ValidationError("Distribution amount cannot be negative.")
        return amount

    def clean_totalProfitAmount(self):
        amount = self.cleaned_data.get('totalProfitAmount')
        if amount is not None and amount < 0:
            raise ValidationError("Total profit amount cannot be negative.")
        return amount

    def clean_receiveFromPizza(self):
        amount = self.cleaned_data.get('receiveFromPizza')
        if amount is not None and amount < 0:
            raise ValidationError("Amount received from Pizza cannot be negative.")
        return amount

    def clean(self):
        cleaned_data = super().clean()
        if self.instance.pk and hasattr(self.instance, 'monthly_accounts'):
            raise ValidationError('Manage this linked record through Monthly Accounts.')
        distribution = cleaned_data.get('distributionAmount')
        total = cleaned_data.get('totalProfitAmount')

        if distribution is not None and total is not None:
            if distribution > total:
                self.add_error(
                    'distributionAmount',
                    "Distribution amount cannot be greater than total profit."
                )

        return cleaned_data

    class Meta:
        model = kingsProfit
        fields = [
            'month',
            'totalProfitAmount',
            'receiveFromPizza',
            'distributionAmount',
            'disburseDate',
            'status',
            'remarks',
        ]
        labels = {
            'totalProfitAmount': 'Total Profit Amount',
            'receiveFromPizza': 'Received from Pizza',
            'distributionAmount': 'Distribution Amount',
            'disburseDate': 'Disburse Date',
        }
