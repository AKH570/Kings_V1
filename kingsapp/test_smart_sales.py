from django.test import TestCase, Client
from django.contrib.auth import get_user_model
from django.urls import reverse
from .smart_sales import parse_sales_message
from .models import kingsSale
from .forms import SaleDataForm

class SmartSalesTests(TestCase):
    def test_formats(self):
        for amount in ('0', '00', '73,371', '73371.25'):
            result = parse_sales_message(f' 08.fmp: {amount}/-\n\n Food Panda:0/-', '2026-12-31')
            self.assertEqual(result['date'], '2026-12-08')
        self.assertEqual(parse_sales_message('08.Fodpd:2\nFMP:1', '2027-01-01')['fields']['foodpanda'], '2.00')

    def test_invalid(self):
        for message in ('08.FMP:1', '08.FMP:1\nFodpd:2\nFoodpanda:3', '08.FMP:1,23\nFodpd:0', '08.FMP:-1\nFodpd:0', '31.FMP:1\nFodpd:0', 'FMP:1\nFodpd:0'):
            with self.assertRaises(ValueError):
                parse_sales_message(message, '2026-02-01')

    def test_sample(self):
        result = parse_sales_message('08.FMP:73,371/-\nCITY:38,555/-\nDBBL:00/-\nFodpd:7,020/-\nCL.SK:-166,845/-\nRW:169,337/-\nLOR:2095/-\nRgds:Rezwan', '2026-12-01')
        self.assertEqual(result['extracted']['CL.SK'], '-166845.00')
        self.assertIn('ambiguous', result['warnings'][0])

    def test_endpoint_and_submission(self):
        url = reverse('parse_sales_message')
        payload = {'message': '08.FMP:1\nFodpd:0', 'reference_date': '2026-12-01'}
        self.assertEqual(self.client.post(url, payload).status_code, 401)
        user = get_user_model().objects.create_user(username='smart', password='test')
        self.client.force_login(user)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url, payload).status_code, 200)
        self.assertEqual(kingsSale.objects.count(), 0)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(user)
        self.assertEqual(csrf.post(url, payload).status_code, 403)
        data = {'entity': 'Kings Confectionery', 'FMP_sale': '1', 'foodpanda': '0', 'create_date': '2026-12-08'}
        self.assertTrue(SaleDataForm(data).is_valid())
        self.assertEqual(self.client.post(reverse('entrypage'), data).status_code, 302)
        self.assertEqual(kingsSale.objects.count(), 1)
        self.assertFalse(SaleDataForm(data).is_valid())
        self.assertEqual(self.client.post(url, payload).status_code, 400)
        self.client.post(reverse('entrypage'), data)
        self.assertEqual(kingsSale.objects.count(), 1)
