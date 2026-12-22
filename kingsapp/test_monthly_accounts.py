"""Synthetic dates only: the supplied Excel statement did not establish transaction dates."""
import uuid
from datetime import date
from decimal import Decimal
from io import BytesIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase, Client
from django.urls import reverse

from . import accounts_services as svc
from .accounts_forms import TransactionForm
from .models import MonthlyAccounts, AccountsTransaction, AccountsCategory, ReserveFund, AccountsAudit, kingsProfit

D = Decimal


class MonthlyAccountsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_superuser('accountant', 'a@example.com', 'test-pass')
        cls.reader = get_user_model().objects.create_user('shareholder', password='test-pass')
        cls.reader.user_permissions.add(Permission.objects.get(codename='view_monthlyaccounts'))

    def period(self, **kwargs):
        values = dict(reporting_month=10, reporting_year=2026, opening_balance=D('1000'),
            opening_adjustment_reason='Verified starting cash balance', statement_date=date(2026, 12, 9))
        values.update(kwargs)
        return svc.create_period(self.user, MonthlyAccounts(**values))

    def entry(self, period, amount, direction='in', category=None, **kwargs):
        if category is None:
            category = AccountsCategory.objects.get(name='Other income' if direction == 'in' else 'Other expenses')
        values = dict(monthly_accounts=period, transaction_date=date(2026, 12, 1),
            transaction_type=direction, category=category, particulars='Specific transaction reason',
            amount=D(amount), payment_method='Cash')
        values.update(kwargs)
        return svc.save_entry(self.user, AccountsTransaction(**values))

    def reserve(self, period, amount='200', **kwargs):
        values = dict(monthly_accounts=period, category='House rent', description='Next rent',
                      reserved_amount=D(amount), applicable_month=12, applicable_year=2026)
        values.update(kwargs)
        return svc.save_reserve(self.user, ReserveFund(**values))

    def test_income_expense_late_date_and_running_balance(self):
        p = self.period()
        self.entry(p, '100')
        self.entry(p, '70', 'out')
        self.assertEqual([r['balance'] for r in svc.running_ledger(p)], [D('1100'), D('1030')])
        s = svc.summary(p)
        self.assertEqual(s['total_cash_in'], D('100'))
        self.assertEqual(s['total_cash_out'], D('70'))
        self.assertEqual(s['actual_closing_balance'], D('1030'))

    def test_categories_and_other_expense_validation(self):
        p = self.period()
        form = TransactionForm(period=p)
        out_names = set(form.fields['category'].queryset.filter(transaction_type='out').values_list('name', flat=True))
        self.assertEqual(out_names, {'House rent paid', 'Electricity bill paid', 'Maintenance expense', 'Loan repayment', 'Other expenses'})
        for reason in ['', '   ', 'abc']:
            with self.assertRaises(ValidationError):
                self.entry(p, '20', 'out', particulars=reason)
        self.entry(p, '20', 'out', particulars='Oven Sinmag due payment')
        with self.assertRaises(ValidationError):
            AccountsCategory(name='Equipment payment', transaction_type='out').full_clean()
        with self.assertRaises(ValidationError):
            self.entry(p, '10', 'out', category=AccountsCategory.objects.get(name='Other income'))

    def test_reserve_utilization_is_not_double_deducted(self):
        p = self.period()
        r = self.reserve(p)
        before = svc.summary(p)
        self.entry(p, '60', 'out', reserve=r)
        after = svc.summary(p)
        r.refresh_from_db()
        self.assertEqual(r.utilized_amount, D('60'))
        self.assertEqual(r.outstanding_balance, D('140'))
        self.assertEqual(after['available_cash'], D('940'))
        self.assertEqual(before['gross_distributable_profit'], after['gross_distributable_profit'])
        self.assertEqual(r.status, 'Partially Utilized')
        with self.assertRaises(ValidationError):
            self.entry(p, '150', 'out', reserve=r)
        self.assertEqual(p.transactions.count(), 1)

    def test_edit_delete_reserve_transaction_and_audit(self):
        p = self.period()
        r = self.reserve(p)
        e = self.entry(p, '40', 'out', reserve=r)
        e.amount = D('60')
        svc.save_entry(self.user, e)
        r.refresh_from_db()
        self.assertEqual(r.utilized_amount, D('60'))
        p.refresh_from_db()
        svc.delete_entry(self.user, e.pk, p.version, 'Incorrect payment entry')
        r.refresh_from_db()
        self.assertEqual(r.utilized_amount, D('0'))
        self.assertTrue(p.audit_entries.filter(action='delete_transaction').exists())

    def test_auto_charge_override_shares_and_residual(self):
        p = self.period(opening_balance=D('1000.01'), total_number_of_shares=3)
        s = svc.summary(p)
        self.assertEqual(s['calculated_service_charge'], D('100.00'))
        self.assertEqual(s['net_distributable_profit'], D('900.01'))
        self.assertEqual(s['profit_per_share'], D('300.00'))
        self.assertEqual(s['rounding_residual'], D('.01'))
        self.assertEqual(s['final_share_amount'], D('300.01'))
        finalized = svc.finalize(self.user, p.pk)
        self.assertEqual(finalized.profit.profit_per_share, D('300.00'))
        self.assertEqual(finalized.profit.total_shares, 3)

    def test_override_requires_reason_and_permission(self):
        with self.assertRaises(ValidationError):
            self.period(service_charge_override=D('50'))
        p = self.period(service_charge_override=D('50'), override_reason='Agreed management fee')
        self.assertEqual(svc.summary(p)['service_charge'], D('50'))
        self.reader.user_permissions.add(Permission.objects.get(codename='change_monthlyaccounts'))
        user = get_user_model().objects.get(pk=self.reader.pk)
        with self.assertRaises(PermissionDenied):
            svc.update_period(user, p, p.version)

    def test_loan_receipts_excluded_and_repayments(self):
        p = self.period()
        self.entry(p, '500', category=AccountsCategory.objects.get(role='loan_received'))
        self.entry(p, '100', 'out', category=AccountsCategory.objects.get(role='loan_repayment'))
        s = svc.summary(p)
        self.assertEqual(s['available_cash'], D('1400'))
        self.assertEqual(s['outstanding_liabilities'], D('400'))
        self.assertEqual(s['gross_distributable_profit'], D('1000'))
        self.assertEqual(s['earned_receipts'], D('0'))
        with self.assertRaises(ValidationError):
            self.entry(p, '401', 'out', category=AccountsCategory.objects.get(role='loan_repayment'))

    def test_finalization_and_separate_payments(self):
        p = self.period()
        self.reserve(p)
        finalized = svc.finalize(self.user, p.pk)
        self.assertEqual(finalized.status, 'Finalized')
        self.assertEqual(finalized.profit.distributionAmount, D('720'))
        self.assertEqual(svc.summary(finalized)['actual_closing_balance'], D('1000'))
        self.assertEqual(svc.summary(finalized)['outstanding_obligations'], D('800'))
        paid = svc.pay_obligation(self.user, p.pk, 'profit', date(2026, 12, 10), 'Bank')
        self.assertEqual(paid.status, 'Finalized')
        self.assertEqual(svc.summary(paid)['actual_closing_balance'], D('280'))
        paid = svc.pay_obligation(self.user, p.pk, 'service', date(2026, 12, 10), 'Bank')
        self.assertEqual(paid.status, 'Distributed')
        self.assertEqual(svc.summary(paid)['actual_closing_balance'], D('200'))
        self.assertEqual(svc.summary(paid)['net_distributable_profit'], D('720'))
        with self.assertRaises(ValidationError):
            svc.pay_obligation(self.user, p.pk, 'profit', date(2026, 12, 10), 'Bank')
        with self.assertRaises(ValidationError):
            self.entry(paid, '100')
        self.assertEqual(p.transactions.count(), 2)

    def test_duplicate_submissions_references_and_stale_versions(self):
        p = self.period()
        key = uuid.uuid4()
        self.entry(p, '10', submission_key=key, reference_number='BANK-001')
        for kwargs in ({'submission_key': key}, {'reference_number': 'BANK-001'}):
            with self.assertRaises(ValidationError):
                self.entry(p, '10', **kwargs)
        with self.assertRaises(ValidationError):
            svc.finalize(self.user, p.pk, version=0)
        self.assertEqual(p.transactions.count(), 1)

    def test_carry_actual_cash_reserves_liabilities_and_unpaid_obligations(self):
        p = self.period()
        self.reserve(p)
        self.entry(p, '100', category=AccountsCategory.objects.get(role='loan_received'))
        svc.finalize(self.user, p.pk)
        nxt = self.period(reporting_month=11, opening_balance=D('1100'))
        self.assertEqual(nxt.opening_service_obligation, D('80'))
        self.assertEqual(nxt.opening_profit_obligation, D('720'))
        self.assertEqual(nxt.opening_liabilities, D('100'))
        self.assertEqual(svc.summary(nxt)['total_reserve'], D('200'))
        self.assertEqual(svc.summary(nxt)['gross_distributable_profit'], D('0'))
        with self.assertRaises(ValidationError):
            svc.reopen(self.user, p.pk, 'Need a correction')
        with self.assertRaises(ValidationError):
            self.period(reporting_month=12)
        svc.finalize(self.user, nxt.pk)
        svc.pay_obligation(self.user, nxt.pk, 'inherited_profit', date(2026, 12, 10), 'Bank')
        paid = svc.pay_obligation(self.user, nxt.pk, 'inherited_service', date(2026, 12, 10), 'Bank')
        self.assertEqual(svc.summary(paid)['actual_closing_balance'], D('300'))
        self.assertEqual(svc.summary(paid)['outstanding_obligations'], D('0'))

    def test_reopen_requires_reason_and_preserves_audit(self):
        p = self.period()
        svc.finalize(self.user, p.pk)
        with self.assertRaises(ValidationError):
            svc.reopen(self.user, p.pk, '')
        reopened = svc.reopen(self.user, p.pk, 'Correct expense allocation')
        self.assertEqual(reopened.status, 'Draft')
        self.assertEqual(reopened.profit.distributionAmount, D('0'))
        svc.finalize(self.user, p.pk)
        self.assertEqual(kingsProfit.objects.count(), 1)
        self.assertEqual(p.audit_entries.filter(action='finalize').count(), 2)

    def test_legacy_profit_collision_and_linked_protection(self):
        legacy = kingsProfit.objects.create(month=date(2026, 10, 15), distributionAmount=D('80'))
        p = self.period()
        with self.assertRaises(ValidationError):
            svc.finalize(self.user, p.pk)
        self.assertEqual(kingsProfit.objects.get(pk=legacy.pk).distributionAmount, D('80'))
        legacy.delete()
        finalized = svc.finalize(self.user, p.pk)
        profit = kingsProfit.objects.get(pk=finalized.profit_id)
        profit.distributionAmount = D('999')
        with self.assertRaises(ValidationError):
            profit.save()
        with self.assertRaises(ValueError):
            kingsProfit.objects.filter(pk=profit.pk).update(status='Given')

    def test_negative_profit_zero_shares_and_money(self):
        p = self.period()
        self.reserve(p, amount='1100')
        with self.assertRaises(ValidationError):
            svc.finalize(self.user, p.pk)
        p.total_number_of_shares = 0
        with self.assertRaises(ValidationError):
            svc.summary(p)
        with self.assertRaises(ValidationError):
            p.full_clean()
        for amount in ['-1', '0', 'NaN', 'Infinity', '1.001']:
            with self.assertRaises((ValidationError, ArithmeticError)):
                self.entry(p, amount)

    def test_historical_excel_reconciliation(self):
        p = self.period(opening_balance=D('510000'), loan_policy='historical',
            policy_reason='Reconcile historical Excel with loan included',
            service_charge_override=D('36000'), override_reason='Historical agreed service fee',
            proposed_distribution_date=date(2026, 12, 9))
        for name, amount in [('Loan received', '5000'), ('Pizza income', '48000'),
                             ("King's monthly income", '677381'), ('House rent received', '36000')]:
            self.entry(p, amount, category=AccountsCategory.objects.get(name=name))
        for name, amount, description in [('Other expenses','100000','Oven Sinmag due payment'),
            ('House rent paid','206000','November 2026 house rent paid'),
            ('Electricity bill paid','142103','September 2026 electricity bill paid'),
            ('Maintenance expense','11000','Maintenance withdrawal by Hasib')]:
            self.entry(p, amount, 'out', category=AccountsCategory.objects.get(name=name), particulars=description)
        for category, amount in [('House rent', '206000'), ('Electricity bill', '145401'), ('Maintenance','98277')]:
            self.reserve(p, amount, category=category, description=category + ' reserve')
        expected = dict(total_cash_in='766381', total_cash_out='459103', available_cash='817278',
            total_reserve='449678', gross_distributable_profit='367600', calculated_service_charge='36760',
            service_charge='36000', net_distributable_profit='331600', profit_per_share='41450',
            projected_closing_balance='449678', actual_closing_balance='817278')
        s = svc.summary(p)
        for key, value in expected.items():
            self.assertEqual(s[key], D(value), key)
        self.assertEqual(s['outstanding_liabilities'], D('5000'))
        p.loan_policy = 'exclude'
        self.assertEqual(svc.summary(p)['gross_distributable_profit'], D('362600'))

    def test_authentication_permissions_csrf_and_readonly_reports(self):
        p = self.period()
        url = reverse('monthly_accounts_home')
        self.assertEqual(self.client.get(url).status_code, 302)
        outsider = get_user_model().objects.create_user('outsider')
        self.client.force_login(outsider)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.reader)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.get(reverse('accounts_entry_add', args=[p.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('accounts_workflow', args=[p.pk]),
            {'action':'finalize', 'version':0, 'payment_method':'Cash'}).status_code, 403)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.user)
        self.assertEqual(csrf.post(reverse('accounts_workflow', args=[p.pk]), {}).status_code, 403)

    def test_pages_filtering_and_exports(self):
        from openpyxl import load_workbook
        p = self.period()
        self.entry(p, '100', particulars='First incoming cash')
        self.entry(p, '40', 'out', particulars='=SUM(A1:A2) formula-like description')
        self.reserve(p)
        self.client.force_login(self.user)
        for section in ('dashboard', 'transactions', 'statement', 'reserves', 'distribution', 'history'):
            response = self.client.get(reverse('monthly_accounts', args=[section]))
            self.assertEqual(response.status_code, 200, section)
        response = self.client.get(reverse('monthly_accounts', args=['statement']), {'q':'formula-like', 'sort':'amount'})
        self.assertContains(response, '1,060.00')
        self.assertEqual(len(response.context['page_obj']), 1)
        for name, args in [('accounts_create', []), ('accounts_settings', [p.pk]),
                           ('accounts_entry_add', [p.pk]), ('accounts_reserve_add', [p.pk])]:
            self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 200)
        for extension in ('print', 'pdf', 'xlsx'):
            response = self.client.get(reverse('accounts_export', args=[p.pk, extension]))
            self.assertEqual(response.status_code, 200, extension)
            self.assertIn('no-store', response.headers['Cache-Control'])
            if extension == 'pdf':
                self.assertTrue(response.content.startswith(b'%PDF-'))
            if extension == 'xlsx':
                book = load_workbook(BytesIO(response.content))
                cells = [c for row in book['Statement'] for c in row if str(c.value).startswith('=SUM')]
                self.assertEqual(len(cells), 1)
                self.assertEqual(cells[0].data_type, 's')

    def test_http_transaction_submission_and_validation(self):
        p = self.period()
        self.client.force_login(self.user)
        url = reverse('accounts_entry_add', args=[p.pk])
        data = {'version': p.version, 'submission_key': str(uuid.uuid4()), 'transaction_date':'2026-12-01',
            'transaction_type':'out', 'category':AccountsCategory.objects.get(role='other_expenses').pk,
            'particulars':'Oven due payment', 'amount':'100.00', 'payment_method':'Cash'}
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(p.transactions.count(), 1)
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(p.transactions.count(), 1)
        data['particulars'] = '   '
        self.assertEqual(self.client.post(url, data).status_code, 200)

    def test_atomic_rollback_on_bad_reserve_entry(self):
        p = self.period()
        r = self.reserve(p)
        with self.assertRaises(ValidationError):
            self.entry(p, '30', 'out', reserve=r, particulars='')
        r.refresh_from_db()
        self.assertEqual(r.utilized_amount, D('0'))
        self.assertEqual(p.transactions.count(), 0)

    def test_no_future_or_backdated_completed_payment(self):
        p = self.period()
        svc.finalize(self.user, p.pk)
        for when in (date(2099, 1, 1), date(2026, 11, 1)):
            with self.assertRaises(ValidationError):
                svc.pay_obligation(self.user, p.pk, 'profit', when, 'Bank')

    def test_linked_profit_does_not_leak_through_legacy_views(self):
        p = self.period()
        p = svc.finalize(self.user, p.pk)
        outsider = get_user_model().objects.create_user('legacy-viewer')
        self.client.force_login(outsider)
        response = self.client.get(reverse('psd'))
        self.assertNotContains(response, 'Monthly Accounts 2026-10')
        self.assertEqual(self.client.get(reverse('update_profit_distribution', args=[p.profit_id])).status_code, 403)
        self.client.force_login(self.reader)
        self.assertEqual(self.client.get(reverse('update_profit_distribution', args=[p.profit_id])).status_code, 302)

    def test_stale_reserve_and_illegal_opening_adjustment(self):
        p = self.period()
        self.reserve(p)
        with self.assertRaises(ValidationError):
            svc.save_reserve(self.user, ReserveFund(monthly_accounts=p, category='Maintenance', description='Another reserve',
                reserved_amount=D('10'), applicable_month=12, applicable_year=2026), version=0)
        svc.finalize(self.user, p.pk)
        with self.assertRaises(ValidationError):
            self.period(reporting_month=11, opening_balance=D('800'), opening_adjustment_reason='')
        self.assertEqual(MonthlyAccounts.objects.count(), 1)


    def test_zero_value_distribution_completes_without_cash_transaction(self):
        p = self.period(opening_balance=D('0'))
        svc.finalize(self.user, p.pk)
        completed = svc.complete_distribution(self.user, p.pk)
        self.assertEqual(completed.status, 'Distributed')
        self.assertEqual(p.transactions.count(), 0)
        with self.assertRaises(ValidationError):
            svc.complete_distribution(self.user, p.pk)

    def test_system_category_role_is_immutable(self):
        category = AccountsCategory.objects.get(role='profit')
        category.role = 'ordinary'
        with self.assertRaises(ValidationError):
            category.full_clean()


    def test_future_cash_is_not_counted_as_completed(self):
        p = self.period()
        with self.assertRaises(ValidationError):
            self.entry(p, '50', transaction_date=date(2099, 1, 1))
        self.assertEqual(svc.summary(p)['actual_closing_balance'], D('1000'))

    def test_existing_sales_commission_and_archive_are_independent(self):
        from io import StringIO
        from django.core.management import call_command
        from .models import kingsSale, kingsSalesArchv, kingsArchvSummary
        kingsSale.objects.create(entity='Kings Confectionery', FMP_sale=D('1000'), foodpanda=D('500'), create_date=date(2026, 9, 1))
        self.client.force_login(self.user)
        before = self.client.get(reverse('showdata'))
        self.assertEqual(before.context['foodpanda_commission'], D('110'))
        self.assertEqual(before.context['net_total_sale'], D('1390'))
        p = self.period()
        self.entry(p, '5000')
        svc.finalize(self.user, p.pk)
        after = self.client.get(reverse('showdata'))
        self.assertEqual(after.context['grand_total_sale'], D('1500'))
        self.assertEqual(after.context['net_total_sale'], before.context['net_total_sale'])
        call_command('archive_sales', year=2026, month=9, stdout=StringIO())
        archived = kingsArchvSummary.objects.get(month=date(2026, 9, 1))
        self.assertEqual(archived.net_total_sale, D('1390'))
        self.assertEqual(kingsSalesArchv.objects.count(), 1)
        self.assertEqual(kingsSale.objects.count(), 0)
        self.assertEqual(p.transactions.count(), 1)
        call_command('archive_sales', year=2026, month=9, stdout=StringIO())
        self.assertEqual(kingsSalesArchv.objects.count(), 1)
        self.assertEqual(self.client.get(reverse('show_archive')).status_code, 200)


    def test_cent_precision_survives_aggregation_and_finalization(self):
        p = self.period(opening_balance=D('100.01'))
        for amount in ('0.11', '0.23', '1.01'):
            self.entry(p, amount)
        self.entry(p, '0.17', 'out')
        values = svc.summary(p)
        self.assertEqual(values['total_cash_in'], D('1.35'))
        self.assertEqual(values['available_cash'], D('101.19'))
        finalized = svc.finalize(self.user, p.pk)
        self.assertEqual(finalized.profit.distributionAmount, D('91.07'))


from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from django.db import close_old_connections, OperationalError
from django.test import TransactionTestCase


class ConcurrentAccountsTests(TransactionTestCase):
    def test_concurrent_finalization_creates_one_profit_record(self):
        user = get_user_model().objects.create_superuser('concurrent', 'c@example.com', 'test')
        p = svc.create_period(user, MonthlyAccounts(reporting_month=1, reporting_year=2026,
            opening_balance=D('100'), opening_adjustment_reason='Verified starting balance', statement_date=date(2026, 1, 31)))
        barrier = Barrier(2)
        def attempt():
            close_old_connections()
            barrier.wait(timeout=10)
            try:
                svc.finalize(user, p.pk, version=0)
                return 'saved'
            except (ValidationError, OperationalError):
                return 'conflict'
            finally:
                close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: attempt(), range(2)))
        self.assertEqual(results.count('saved'), 1)
        self.assertEqual(kingsProfit.objects.count(), 1)
        p.refresh_from_db()
        self.assertEqual(p.status, 'Finalized')
