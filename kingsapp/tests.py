from datetime import date
from decimal import Decimal

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from .forms import KingsProfitDataForm
from .models import kingsProfit
from .profit_calculations import calculate_profit_per_share


CASES = [
    ('80000.00', '10000.00'), ('100000.00', '12500.00'),
    ('150000.00', '18750.00'), ('100000.05', '12500.01'),
    ('0.00', '0.00'), ('-8000.00', '-1000.00'),
    ('0.04', '0.01'), ('-0.04', '-0.01'),
]


class ProfitTests(TestCase):
    def create_profit(self, amount='80000.00'):
        return kingsProfit.objects.create(month=date(2020, 1, 1), distributionAmount=amount)

    def test_creation_and_rounding(self):
        for index, (amount, expected) in enumerate(CASES, 1):
            with self.subTest(amount=amount):
                profit = kingsProfit.objects.create(
                    month=date(2020, index, 1), distributionAmount=amount,
                    profit_per_share=Decimal('999.00'),
                )
                profit.refresh_from_db()
                self.assertEqual(profit.profit_per_share, Decimal(expected))

    def test_full_and_partial_updates(self):
        profit = self.create_profit()
        profit.distributionAmount = Decimal('150000.00')
        profit.save()
        profit.refresh_from_db()
        self.assertEqual(profit.profit_per_share, Decimal('18750.00'))
        profit.distributionAmount = Decimal('100000.05')
        profit.save(update_fields=['distributionAmount'])
        profit.refresh_from_db()
        self.assertEqual(profit.profit_per_share, Decimal('12500.01'))

    def test_unrelated_partial_save_does_not_write_unsaved_amount(self):
        profit = self.create_profit()
        profit.distributionAmount = Decimal('150000.00')
        profit.profit_per_share = Decimal('999.00')
        profit.remarks = 'Updated'
        profit.save(update_fields=['remarks', 'profit_per_share'])
        profit.refresh_from_db()
        self.assertEqual(profit.distributionAmount, Decimal('80000.00'))
        self.assertEqual(profit.profit_per_share, Decimal('10000.00'))
        self.assertEqual(profit.remarks, 'Updated')

    def test_empty_update_and_direct_calculated_field_write(self):
        profit = self.create_profit()
        profit.distributionAmount = Decimal('0.00')
        profit.save(update_fields=[])
        profit.profit_per_share = Decimal('999.00')
        profit.save(update_fields=['profit_per_share'])
        profit.refresh_from_db()
        self.assertEqual(profit.profit_per_share, Decimal('10000.00'))

    def test_deferred_save(self):
        profit = self.create_profit()
        deferred = kingsProfit.objects.only('remarks').get(pk=profit.pk)
        deferred.remarks = 'Deferred edit'
        deferred.save()
        deferred = kingsProfit.objects.only('distributionAmount').get(pk=profit.pk)
        deferred.distributionAmount = Decimal('100000.05')
        deferred.save()
        profit.refresh_from_db()
        self.assertEqual(profit.profit_per_share, Decimal('12500.01'))
        self.assertEqual(profit.remarks, 'Deferred edit')

    def test_update_or_create(self):
        profit = self.create_profit()
        profit, created = kingsProfit.objects.update_or_create(
            month=profit.month, defaults={'distributionAmount': Decimal('100000.05')})
        self.assertFalse(created)
        profit.refresh_from_db()
        self.assertEqual(profit.profit_per_share, Decimal('12500.01'))

    def test_bulk_guards_and_unrelated_updates(self):
        profit = self.create_profit()
        with self.assertRaises(ValueError):
            kingsProfit.objects.update(distributionAmount=Decimal('0.00'))
        with self.assertRaises(ValueError):
            kingsProfit.objects.update(profit_per_share=Decimal('1.00'))
        with self.assertRaises(ValueError):
            kingsProfit.objects.bulk_update([profit], ['distributionAmount'])
        with self.assertRaises(ValueError):
            kingsProfit.objects.bulk_create([profit])
        kingsProfit.objects.update(remarks='Updated')
        profit.status = 'Not Given'
        kingsProfit.objects.bulk_update([profit], ['status'])
        profit.refresh_from_db()
        self.assertEqual(profit.remarks, 'Updated')
        self.assertEqual(profit.status, 'Not Given')
        self.assertEqual(profit.profit_per_share, Decimal('10000.00'))

    def test_missing_amount_is_required(self):
        with self.assertRaises(ValueError):
            calculate_profit_per_share(None)
        with self.assertRaises(ValueError):
            kingsProfit(month=date(2020, 1, 1)).save()
        form = KingsProfitDataForm(data={'month': '2020-01'})
        self.assertFalse(form.is_valid())
        self.assertIn('distributionAmount', form.errors)

    def test_form_rules_and_readonly_field(self):
        data = {'month': '2020-01', 'distributionAmount': '80000.00',
                'totalProfitAmount': '100000.00', 'profit_per_share': '1.00'}
        form = KingsProfitDataForm(data=data)
        self.assertNotIn('profit_per_share', form.fields)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().profit_per_share, Decimal('10000.00'))
        data.update(month='2020-02', distributionAmount='-8000.00')
        form = KingsProfitDataForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn('distributionAmount', form.errors)
        data['distributionAmount'] = '150000.00'
        self.assertFalse(KingsProfitDataForm(data=data).is_valid())
        field = kingsProfit._meta.get_field('profit_per_share')
        self.assertFalse(field.editable)
        self.assertEqual((field.max_digits, field.decimal_places), (15, 2))
        self.assertIn('profit_per_share', admin.site._registry[kingsProfit].readonly_fields)
        self.assertIn('profit_per_share', admin.site._registry[kingsProfit].list_display)

    def test_create_edit_and_history_pages(self):
        user = get_user_model().objects.create_user(username='profit-test', password='test-password')
        self.client.force_login(user)
        response = self.client.post(reverse('psd'), {
            'month': '2020-01', 'distributionAmount': '80000.00',
            'profit_per_share': '1.00',
        })
        self.assertRedirects(response, reverse('psd'))
        profit = kingsProfit.objects.get()
        response = self.client.get(reverse('psd'))
        self.assertContains(response, '<th scope="col" class="amount">Profit Per Share</th>', html=True)
        self.assertContains(response, '10,000.00')
        self.assertContains(self.client.get(reverse('addprofit')), 'readonly')
        response = self.client.post(reverse('update_profit_distribution', args=[profit.pk]), {
            'month': '2020-01', 'distributionAmount': '100000.05',
            'profit_per_share': '1.00',
        })
        self.assertRedirects(response, reverse('psd'))
        profit.refresh_from_db()
        self.assertEqual(profit.profit_per_share, Decimal('12500.01'))
        response = self.client.get(reverse('update_profit_distribution', args=[profit.pk]))
        self.assertContains(response, '12,500.01')


class ProfitMigrationTests(TransactionTestCase):
    def test_historical_backfill_preserves_original_data(self):
        before = [('kingsapp', '0006_merge_20260729_1704')]
        after = [('kingsapp', '0008_backfill_profit_per_share')]
        executor = MigrationExecutor(connection)
        executor.migrate(before)
        try:
            Profit = executor.loader.project_state(before).apps.get_model('kingsapp', 'kingsProfit')
            for index, (amount, _) in enumerate(CASES, 1):
                Profit.objects.create(month=date(2020, index, 1), distributionAmount=amount,
                                      remarks='Historical record')
            executor = MigrationExecutor(connection)
            executor.migrate(after)
            Profit = executor.loader.project_state(after).apps.get_model('kingsapp', 'kingsProfit')
            self.assertEqual(Profit.objects.count(), len(CASES))
            for profit, (amount, expected) in zip(Profit.objects.order_by('month'), CASES):
                self.assertEqual(profit.distributionAmount, Decimal(amount))
                self.assertEqual(profit.profit_per_share, Decimal(expected))
                self.assertEqual(profit.remarks, 'Historical record')
        finally:
            restore = MigrationExecutor(connection)
            restore.migrate(restore.loader.graph.leaf_nodes())
