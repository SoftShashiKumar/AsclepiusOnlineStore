from datetime import date
from decimal import Decimal
import importlib
from django.apps import apps as django_apps
from django.test import TestCase
from rest_framework.test import APIRequestFactory

from store.models import Customers, Sales, ReceiptVoucher
from store.views.customers_views import compute_customer_balance, get_customer_ledger

migration_0040 = importlib.import_module('store.migrations.0040_move_rec13_advance_to_puja_s125fer')


class CustomerLedgerIsolationTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.puja_3664 = Customers.objects.create(
            cname='Puja',
            mobile1='9631556881',
            referance='3664',
            address='BGP',
            credit=0,
            advanced_sp=50,
            firm_id='SHREE',
        )
        self.puja_s125 = Customers.objects.create(
            cname='Puja',
            mobile1='8409024969',
            referance='s125fer',
            address='',
            credit=0,
            advanced_sp=0,
            firm_id='SHREE',
        )
        self.puja_no_ds = Customers.objects.create(
            cname='Puja',
            mobile1='9988776655',
            referance=None,
            address='Patna',
            credit=0,
            advanced_sp=0,
            firm_id='SHREE',
        )

        # Sale for s125fer (Cash Rs 1939)
        Sales.objects.create(
            invoice=82,
            asclepius_id='s125fer',
            customer='Puja',
            mobile='8409024969',
            bill_date=date(2026, 12, 5),
            payment_mode='Cash',
            bill_grand_total=1939,
            cash=1939,
            upi=0,
            credit=0,
            tsp=13,
            tsp_status='Earned',
            firm_id='SHREE',
        )
        # Sale for 3664 (Adjust Rs 3155, 18 SP)
        Sales.objects.create(
            invoice=107,
            asclepius_id='3664',
            customer='Puja',
            mobile='9631556881',
            bill_date=date(2026, 12, 13),
            payment_mode='Adjust',
            bill_grand_total=3155,
            cash=0,
            upi=0,
            credit=0,
            tsp=18,
            tsp_status='Adjusted',
            firm_id='SHREE',
        )
        # Advance Receipt for 3664 (Rs 10,000, 50 SP)
        ReceiptVoucher.objects.create(
            customer_id=self.puja_3664.id,
            customer_name='Puja',
            paid_in='Cash',
            amount=10000,
            paid_against='Advanced',
            buy_sp=50,
            firm_id='SHREE',
        )

    def test_balances_do_not_bleed_across_same_name(self):
        bal_3664 = compute_customer_balance(self.puja_3664, 'SHREE')
        bal_s125 = compute_customer_balance(self.puja_s125, 'SHREE')
        bal_no_ds = compute_customer_balance(self.puja_no_ds, 'SHREE')

        # 3664: 3155 billed - 10000 receipt = -6845 (Advance)
        self.assertEqual(bal_3664, -6845.0)
        # s125fer: 1939 billed - 1939 cash = 0
        self.assertEqual(bal_s125, 0.0)
        # no-DS Puja: 0 transactions = 0
        self.assertEqual(bal_no_ds, 0.0)

    def test_ledgers_only_include_matching_customer_transactions(self):
        req_3664 = self.factory.get(f'/api/customers/ledger/{self.puja_3664.id}/?firm_id=SHREE')
        res_3664 = get_customer_ledger(req_3664, self.puja_3664.id)
        docs_3664 = [t['doc_no'] for t in res_3664.data['transactions']]
        self.assertEqual(docs_3664, ['Invoice #107', f'REC-{ReceiptVoucher.objects.first().r_id}'])
        self.assertEqual(res_3664.data['customer_info']['advanced_sp'], 50.0)

        req_s125 = self.factory.get(f'/api/customers/ledger/{self.puja_s125.id}/?firm_id=SHREE')
        res_s125 = get_customer_ledger(req_s125, self.puja_s125.id)
        docs_s125 = [t['doc_no'] for t in res_s125.data['transactions']]
        self.assertEqual(docs_s125, ['Invoice #82'])
        self.assertEqual(res_s125.data['customer_info']['advanced_sp'], 0.0)

        req_no_ds = self.factory.get(f'/api/customers/ledger/{self.puja_no_ds.id}/?firm_id=SHREE')
        res_no_ds = get_customer_ledger(req_no_ds, self.puja_no_ds.id)
        self.assertEqual(res_no_ds.data['transactions'], [])

    def test_legacy_sale_without_ds_code_matches_only_matching_mobile_and_name(self):
        Sales.objects.create(
            invoice=55,
            asclepius_id='',
            customer='Puja',
            mobile='9988776655',
            bill_date=date(2026, 12, 1),
            payment_mode='Credit',
            bill_grand_total=500,
            cash=0,
            upi=0,
            credit=500,
            tsp=5,
            firm_id='SHREE',
        )
        self.assertEqual(compute_customer_balance(self.puja_no_ds, 'SHREE'), 500.0)
        self.assertEqual(compute_customer_balance(self.puja_3664, 'SHREE'), -6845.0)
        self.assertEqual(compute_customer_balance(self.puja_s125, 'SHREE'), 0.0)


class MoveRec13MigrationTests(TestCase):
    def test_move_rec13_updates_customer_and_sp_balances(self):
        c66 = Customers.objects.create(
            id=66,
            cname='Puja',
            mobile1='9631556881',
            referance='3664',
            advanced_sp=50,
            firm_id='SHREE',
        )
        c92 = Customers.objects.create(
            id=92,
            cname='Puja',
            mobile1='8409024969',
            referance='s125fer',
            advanced_sp=0,
            firm_id='SHREE',
        )
        Sales.objects.create(
            invoice=82,
            asclepius_id='3664',
            customer='Puja',
            bill_date=date(2026, 12, 5),
            payment_mode='Cash',
            bill_grand_total=1939,
            cash=1939,
            tsp=13,
            tsp_status='Earned',
            firm_id='SHREE',
        )
        Sales.objects.create(
            invoice=84,
            asclepius_id='3664',
            customer='Puja',
            bill_date=date(2026, 12, 6),
            payment_mode='Cash & UPI',
            bill_grand_total=11852,
            cash=8500,
            upi=3352,
            tsp=68,
            tsp_status='Hold',
            firm_id='SHREE',
        )
        Sales.objects.create(
            invoice=107,
            asclepius_id='s125fer',
            customer='Puja',
            bill_date=date(2026, 12, 13),
            payment_mode='Adjust',
            bill_grand_total=3155,
            cash=0,
            tsp=18,
            tsp_status='Adjusted',
            firm_id='SHREE',
        )
        ReceiptVoucher.objects.create(
            r_id=13,
            customer_id=66,
            customer_name='Puja',
            paid_in='Cash',
            amount=10000,
            paid_against='Advanced',
            buy_sp=50,
            firm_id='SHREE',
        )

        migration_0040.move_rec13_to_s125fer(django_apps, None)

        c66.refresh_from_db()
        c92.refresh_from_db()
        rec13 = ReceiptVoucher.objects.get(r_id=13)

        self.assertEqual(rec13.customer_id, 92)
        self.assertEqual(c66.advanced_sp, Decimal('0.00'))
        self.assertEqual(c92.advanced_sp, Decimal('32.00'))
        self.assertEqual(compute_customer_balance(c66, 'SHREE'), 0.0)
        self.assertEqual(compute_customer_balance(c92, 'SHREE'), -6845.0)

