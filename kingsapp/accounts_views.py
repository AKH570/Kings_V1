"""Authenticated monthly accounts pages; all mutations delegate to atomic services."""
from datetime import date
from decimal import Decimal
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, OperationalError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from . import accounts_services as service
from .accounts_forms import PeriodForm, TransactionForm, ReserveForm, WorkflowForm
from .models import MonthlyAccounts, AccountsTransaction, AccountsCategory, ReserveFund


def accounts_access(view):
    @never_cache
    @login_required(login_url='login')
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        service.require(request.user, 'view_monthlyaccounts')
        return view(request, *args, **kwargs)
    return wrapped


def error_text(exc):
    if isinstance(exc, ValidationError):
        return ' '.join(exc.messages)
    if isinstance(exc, IntegrityError):
        return 'Duplicate or conflicting record. Reload the statement and check the reference number.'
    return 'The ledger is busy. Reload and verify whether your submission was saved before retrying.'


def period_url(period, section='dashboard'):
    return reverse('monthly_accounts', kwargs={'section': section}) + f'?month={period.reporting_month}&year={period.reporting_year}'


def metrics(values):
    definitions = [('opening_balance', 'Opening Balance', 'primary'),
        ('total_cash_in', 'Total Cash Received', 'success'), ('total_cash_out', 'Total Actual Expenses', 'danger'),
        ('available_cash', 'Available Cash Balance', 'primary'), ('total_reserve', 'Total Reserve Funds', 'warning'),
        ('gross_distributable_profit', 'Gross Distributable Profit', 'success'), ('service_charge', 'Service Charge', 'warning'),
        ('net_distributable_profit', 'Net Distributable Profit', 'success'), ('profit_per_share', 'Profit Per Share', 'purple'),
        ('actual_closing_balance', 'Closing Cash Balance', 'teal')]
    return [{'label': label, 'value': values[key], 'color': color} for key, label, color in definitions]


def report_context(period):
    values = service.summary(period)
    return {'period': period, 'summary': values, 'cards': metrics(values), 'rows': service.running_ledger(period),
        'reserves': period.reserves.all(),
        'summary_rows': [(key.replace('_', ' ').title(), value) for key, value in values.items()],
        'frozen': MonthlyAccounts.objects.filter(previous=period).exists()}


@accounts_access
@require_http_methods(['GET'])
def home(request, section='dashboard'):
    if section not in ('dashboard', 'transactions', 'statement', 'reserves', 'distribution', 'history'):
        from django.http import Http404
        raise Http404
    periods = MonthlyAccounts.objects.select_related('profit').all()
    selected = periods
    try:
        if request.GET.get('month'):
            selected = selected.filter(reporting_month=int(request.GET['month']))
        if request.GET.get('year'):
            selected = selected.filter(reporting_year=int(request.GET['year']))
    except ValueError:
        selected = periods.none()
    period = selected.first()
    context = {'section': section, 'periods': periods, 'months': range(1, 13),
               'selected_month': request.GET.get('month', ''), 'selected_year': request.GET.get('year', '')}
    if period:
        context.update(report_context(period))
        rows = context['rows']
        query = request.GET.get('q', '').strip().casefold()
        direction = request.GET.get('direction', '')
        if query:
            rows = [row for row in rows if query in (row['entry'].particulars + ' ' + row['entry'].category.name + ' ' + row['entry'].reference_number).casefold()]
        if direction in ('in', 'out'):
            rows = [row for row in rows if row['entry'].transaction_type == direction]
        sort = request.GET.get('sort', 'date')
        if sort == 'amount':
            rows = sorted(rows, key=lambda row: (row['entry'].amount, row['entry'].pk))
        elif sort == 'newest':
            rows = list(reversed(rows))
        context['page_obj'] = Paginator(rows, 25).get_page(request.GET.get('page'))
        params = request.GET.copy()
        params.pop('page', None)
        context['page_query'] = params.urlencode()
        context['workflow_form'] = WorkflowForm(initial={'version': period.version, 'payment_method': 'Bank'})
        context['audit_entries'] = period.audit_entries.select_related('actor')[:100]
        if section == 'dashboard':
            end_index = period.reporting_year * 12 + period.reporting_month - 1
            first_year, first_month = divmod(end_index - 11, 12)
            from django.db.models import Q
            trend = periods.filter(Q(reporting_year__gt=first_year) | Q(reporting_year=first_year, reporting_month__gte=first_month+1))
            trend = trend.filter(Q(reporting_year__lt=period.reporting_year) | Q(reporting_year=period.reporting_year, reporting_month__lte=period.reporting_month))
            trend = list(trend.order_by('reporting_year', 'reporting_month').prefetch_related('reserves'))
            trend_values = [service.summary(p) for p in trend]
            breakdown = {}
            for row in context['rows']:
                entry = row['entry']
                if entry.transaction_type == 'out':
                    breakdown[entry.category.name] = breakdown.get(entry.category.name, Decimal('0')) + entry.amount
            context['charts'] = {
                'labels': [str(p) for p in trend],
                'income': [str(s['total_cash_in']) for s in trend_values],
                'expenses': [str(s['total_cash_out']) for s in trend_values],
                'profit': [str(s['net_distributable_profit']) if p.status != 'Draft' else None for p, s in zip(trend, trend_values)],
                'closing': [str(s['actual_closing_balance']) for s in trend_values],
                'expenseLabels': list(breakdown), 'expenseValues': [str(v) for v in breakdown.values()],
                'reserveLabels': [r.description for r in context['reserves']],
                'reserveValues': [str(r.outstanding_balance) for r in context['reserves']],
            }
    return render(request, 'kings/accounts/home.html', context)


@accounts_access
@require_http_methods(['GET', 'POST'])
def period_form(request, pk=None):
    service.require(request.user, 'change_monthlyaccounts' if pk else 'add_monthlyaccounts')
    instance = get_object_or_404(MonthlyAccounts, pk=pk) if pk else None
    today = timezone.localdate()
    initial = {'reporting_year': today.year, 'reporting_month': today.month, 'statement_date': today}
    previous = MonthlyAccounts.objects.first() if not pk else None
    if previous and previous.status != 'Draft':
        values = service.summary(previous)
        initial.update(opening_balance=values['actual_closing_balance'], opening_liabilities=values['outstanding_liabilities'],
            opening_service_obligation=values['outstanding_service_charge'] + values['inherited_service_due'],
            opening_profit_obligation=values['outstanding_profit'] + values['inherited_profit_due'])
    form = PeriodForm(request.POST or None, instance=instance, initial=initial)
    if previous:
        for field in ('opening_liabilities', 'opening_service_obligation', 'opening_profit_obligation'):
            form.fields[field].disabled = True
    if request.method == 'POST' and form.is_valid():
        try:
            proposed = form.save(commit=False)
            period = service.update_period(request.user, proposed, form.cleaned_data['version']) if pk else service.create_period(request.user, proposed)
            messages.success(request, 'Monthly statement saved.')
            return redirect(period_url(period))
        except (ValidationError, IntegrityError, OperationalError) as exc:
            form.add_error(None, error_text(exc))
    return render(request, 'kings/accounts/form.html', {'form': form, 'title': 'Edit statement settings' if pk else 'Create monthly statement', 'period': instance, 'previous': previous})


@accounts_access
@require_http_methods(['GET', 'POST'])
def entry_form(request, period_pk, pk=None):
    service.require(request.user, 'change_accountstransaction' if pk else 'add_accountstransaction')
    period = get_object_or_404(MonthlyAccounts, pk=period_pk)
    instance = get_object_or_404(AccountsTransaction, pk=pk, monthly_accounts=period) if pk else None
    form = TransactionForm(request.POST or None, instance=instance, period=period)
    if request.method == 'POST' and form.is_valid():
        try:
            entry = form.save(commit=False)
            entry.submission_key = form.cleaned_data['submission_key']
            service.save_entry(request.user, entry, form.cleaned_data['version'])
            messages.success(request, 'Transaction saved and balances updated.')
            return redirect(period_url(period, 'transactions'))
        except (ValidationError, IntegrityError, OperationalError) as exc:
            form.add_error(None, error_text(exc))
    categories = list(form.fields['category'].queryset.values('id', 'transaction_type', 'role'))
    return render(request, 'kings/accounts/form.html', {'form': form, 'title': 'Edit income / expense' if pk else 'Add income / expense', 'period': period, 'categories': categories})


@accounts_access
@require_http_methods(['POST'])
def entry_delete(request, pk):
    entry = get_object_or_404(AccountsTransaction.objects.select_related('monthly_accounts'), pk=pk)
    try:
        version = int(request.POST.get('version', ''))
        service.delete_entry(request.user, pk, version, request.POST.get('reason', ''))
        messages.success(request, 'Transaction deleted; the previous values remain in audit history.')
    except (ValidationError, IntegrityError, OperationalError, ValueError) as exc:
        messages.error(request, 'Invalid statement version.' if isinstance(exc, ValueError) else error_text(exc))
    return redirect(period_url(entry.monthly_accounts, 'transactions'))


@accounts_access
@require_http_methods(['GET', 'POST'])
def reserve_form(request, period_pk, pk=None):
    service.require(request.user, 'change_reservefund' if pk else 'add_reservefund')
    period = get_object_or_404(MonthlyAccounts, pk=period_pk)
    instance = get_object_or_404(ReserveFund, pk=pk, monthly_accounts=period) if pk else None
    form = ReserveForm(request.POST or None, instance=instance, period=period,
        initial={'applicable_month': period.reporting_month, 'applicable_year': period.reporting_year})
    if request.method == 'POST' and form.is_valid():
        try:
            service.save_reserve(request.user, form.save(commit=False), form.cleaned_data['version'])
            messages.success(request, 'Reserve saved. No cash expense has been recorded.')
            return redirect(period_url(period, 'reserves'))
        except (ValidationError, IntegrityError, OperationalError) as exc:
            form.add_error(None, error_text(exc))
    return render(request, 'kings/accounts/form.html', {'form': form, 'title': 'Manage reserve', 'period': period})


@accounts_access
@require_http_methods(['POST'])
def workflow(request, pk):
    period = get_object_or_404(MonthlyAccounts, pk=pk)
    form = WorkflowForm(request.POST)
    if form.is_valid():
        data = form.cleaned_data
        try:
            if data['action'] == 'finalize':
                service.finalize(request.user, pk, data['version'])
            elif data['action'] == 'complete':
                service.complete_distribution(request.user, pk, data['version'])
            elif data['action'] == 'reopen':
                service.reopen(request.user, pk, data['reason'], data['version'])
            else:
                service.pay_obligation(request.user, pk, data['action'], data['payment_date'],
                    data['payment_method'], data['reference_number'], data['version'])
            messages.success(request, 'Workflow completed and audit history updated.')
        except (ValidationError, IntegrityError, OperationalError) as exc:
            messages.error(request, error_text(exc))
    else:
        messages.error(request, form.errors.as_text())
    return redirect(period_url(period, 'distribution'))


@accounts_access
@require_http_methods(['GET'])
def export(request, pk, format):
    period = get_object_or_404(MonthlyAccounts.objects.select_related('profit'), pk=pk)
    context = report_context(period)
    if format == 'print':
        return render(request, 'kings/accounts/print.html', context)
    from .accounts_exports import excel_report, pdf_report
    if format == 'xlsx':
        response = HttpResponse(excel_report(context), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    elif format == 'pdf':
        response = HttpResponse(pdf_report(context), content_type='application/pdf')
    else:
        from django.http import Http404
        raise Http404
    response['Content-Disposition'] = f'attachment; filename="Kings-Accounts-{period}.{format}"'
    return response
