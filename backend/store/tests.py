import json
from datetime import date
from decimal import Decimal
import importlib
from unittest.mock import patch
from django.apps import apps as django_apps
from django.test import TestCase
from rest_framework.test import APIRequestFactory

from store.models import Customers, Sales, ReceiptVoucher, BillwiseSPSettlement, FirmProfile
from store.views.customers_views import compute_customer_balance, compute_customer_sp_balance, get_customer_ledger, get_customers
from store.views.sales_views_new import save_invoice_mysql
from store.views.receipt_views import save_receipt_voucher
from store.views.sp_views import get_hold_sales, submit_unhold_sale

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
        self.assertEqual(res_3664.data['customer_info']['advanced_sp'], 32.0)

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


class AdvanceAndPartialSPAdjustmentTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        FirmProfile.objects.create(firm_id='SHREE', subdomain='shree', firm_name='Shree Wellness Center')
        self.customer = Customers.objects.create(
            cname='Puja',
            mobile1='8409024969',
            referance='s125fer',
            credit=-10000,
            advanced_sp=Decimal('50.00'),
            firm_id='SHREE',
        )
        ReceiptVoucher.objects.create(
            r_id=13,
            customer_id=self.customer.id,
            customer_name='Puja',
            paid_in='Cash',
            amount=Decimal('10000.00'),
            paid_against='Advanced',
            buy_sp=Decimal('50.00'),
            firm_id='SHREE',
        )

    def _post_sale(self, payload):
        req = self.factory.post(
            '/api/save-invoice/?firm_id=SHREE',
            data=json.dumps(payload),
            content_type='application/json',
            HTTP_X_FIRM_ID='SHREE',
        )
        with patch('store.views.sales_views_new.render_weasyprint_pdf', return_value=b'%PDF-1.4\n'):
            return save_invoice_mysql(req)

    def test_condition_1_advance_exhausted_with_remaining_cash(self):
        # Bill 112: 5490 Rs, 36 SP -> leaves 4510 Rs Advance and 14 SP
        res1 = self._post_sale({
            'invoiceNumber': 112,
            'billDate': '2026-12-15',
            'firm_id': 'SHREE',
            'selectedCustomerId': self.customer.id,
            'asclepiusId': 's125fer',
            'customerName': 'Puja',
            'mobile': '8409024969',
            'paymentMode': 'Adjust',
            'spCalculationType': 'Adjust',
            'overallBillTotal': 5490,
            'overallSPTotal': 36,
            'items': [{'itemName': 'ZINC TABLET', 'group': 'Wellroot', 'quantity': 18, 'rate': 305, 'sp': 2, 'itemTotal': 5490, 'itemTotalSP': 36}],
        })
        self.assertEqual(res1.status_code, 200)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.advanced_sp, Decimal('14.00'))
        self.assertEqual(compute_customer_balance(self.customer, 'SHREE'), -4510.0)

        # Bill 113: 6000 Rs, 10 SP -> uses 4510 Advance + 1490 Cash
        res2 = self._post_sale({
            'invoiceNumber': 113,
            'billDate': '2026-12-16',
            'firm_id': 'SHREE',
            'selectedCustomerId': self.customer.id,
            'asclepiusId': 's125fer',
            'customerName': 'Puja',
            'mobile': '8409024969',
            'paymentMode': 'Adjust & Cash',
            'advanceAdjustedAmount': 4510,
            'cashAmount': 1490,
            'spCalculationType': 'Adjust',
            'adjustedSPAmount': 10,
            'overallBillTotal': 6000,
            'overallSPTotal': 10,
            'items': [{'itemName': 'ITEM B', 'group': 'Wellroot', 'quantity': 1, 'rate': 6000, 'sp': 10, 'itemTotal': 6000, 'itemTotalSP': 10}],
        })
        self.assertEqual(res2.status_code, 200)
        sale = Sales.objects.get(invoice=113, firm_id='SHREE')
        self.assertEqual(sale.advance_adjusted, Decimal('4510.00'))
        self.assertEqual(sale.cash, Decimal('1490.00'))
        self.assertEqual(sale.adjusted_sp, Decimal('10.00'))
        self.assertEqual(sale.tsp_status, 'Adjusted')

        self.customer.refresh_from_db()
        self.assertEqual(self.customer.advanced_sp, Decimal('4.00'))
        self.assertEqual(compute_customer_balance(self.customer, 'SHREE'), 0.0)

    def test_condition_2_sp_exhausted_but_money_advance_remains_for_next_bill(self):
        # Bill 201: 8500 Rs, full 50 SP used -> leaves 1500 Rs Advance and 0 SP
        res1 = self._post_sale({
            'invoiceNumber': 201,
            'billDate': '2026-12-15',
            'firm_id': 'SHREE',
            'selectedCustomerId': self.customer.id,
            'asclepiusId': 's125fer',
            'customerName': 'Puja',
            'mobile': '8409024969',
            'paymentMode': 'Adjust',
            'spCalculationType': 'Adjust',
            'overallBillTotal': 8500,
            'overallSPTotal': 50,
            'items': [{'itemName': 'COMBO', 'group': 'Wellroot', 'quantity': 1, 'rate': 8500, 'sp': 50, 'itemTotal': 8500, 'itemTotalSP': 50}],
        })
        self.assertEqual(res1.status_code, 200)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.advanced_sp, Decimal('0.00'))
        self.assertEqual(compute_customer_balance(self.customer, 'SHREE'), -1500.0)

        # Bill 202: 2200 Rs, 10 SP -> adjusts 1500 Rs Advance + 700 UPI, SP settled via Regular
        res2 = self._post_sale({
            'invoiceNumber': 202,
            'billDate': '2026-12-16',
            'firm_id': 'SHREE',
            'selectedCustomerId': self.customer.id,
            'asclepiusId': 's125fer',
            'customerName': 'Puja',
            'mobile': '8409024969',
            'paymentMode': 'UPI',
            'advanceAdjustedAmount': 1500,
            'upiAmount': 700,
            'spCalculationType': 'Regular',
            'overallBillTotal': 2200,
            'overallSPTotal': 10,
            'customerActions': [{'forId': 's125fer', 'forName': 'Puja', 'types': ['Repurchase'], 'repurchaseSubType': 'SAO', 'useSP': 10}],
            'items': [{'itemName': 'PROD', 'group': 'Wellroot', 'quantity': 1, 'rate': 2200, 'sp': 10, 'itemTotal': 2200, 'itemTotalSP': 10}],
        })
        self.assertEqual(res2.status_code, 200)
        sale = Sales.objects.get(invoice=202, firm_id='SHREE')
        self.assertEqual(sale.payment_mode, 'Adjust & UPI')
        self.assertEqual(sale.advance_adjusted, Decimal('1500.00'))
        self.assertEqual(sale.upi, Decimal('700.00'))
        self.assertEqual(sale.tsp_status, 'Earned')
        self.assertEqual(compute_customer_balance(self.customer, 'SHREE'), 0.0)
        sp_row = BillwiseSPSettlement.objects.get(inv_no='202', firm_id='SHREE')
        self.assertEqual(sp_row.used_sp, Decimal('10.00'))
        self.assertEqual(sp_row.status, 'Pending')

    def test_partial_sp_14_remaining_vs_20_sp_bill_regular_and_hold(self):
        # Bring customer to 14 SP remaining and 4510 Rs advance
        self.customer.advanced_sp = Decimal('14.00')
        self.customer.save()
        Sales.objects.create(
            invoice=112,
            asclepius_id='s125fer',
            customer='Puja',
            bill_date=date(2026, 12, 15),
            payment_mode='Adjust',
            bill_grand_total=5490,
            advance_adjusted=Decimal('5490.00'),
            adjusted_sp=Decimal('36.00'),
            tsp=Decimal('36.00'),
            tsp_status='Adjusted',
            firm_id='SHREE',
        )

        # Subcase A: 20 SP bill -> 14 SP from Advance + 6 SP assigned via Regular
        res = self._post_sale({
            'invoiceNumber': 114,
            'billDate': '2026-12-16',
            'firm_id': 'SHREE',
            'selectedCustomerId': self.customer.id,
            'asclepiusId': 's125fer',
            'customerName': 'Puja',
            'mobile': '8409024969',
            'paymentMode': 'Adjust & Cash',
            'advanceAdjustedAmount': 4510,
            'cashAmount': 1990,
            'spCalculationType': 'Adjust',
            'adjustedSPAmount': 14,
            'spRemainderMode': 'Regular',
            'overallBillTotal': 6500,
            'overallSPTotal': 20,
            'customerActions': [{'forId': 's125fer', 'forName': 'Puja', 'types': ['Repurchase'], 'repurchaseSubType': 'SAO', 'useSP': 6}],
            'items': [{'itemName': 'PROD20', 'group': 'Wellroot', 'quantity': 1, 'rate': 6500, 'sp': 20, 'itemTotal': 6500, 'itemTotalSP': 20}],
        })
        self.assertEqual(res.status_code, 200)
        sale = Sales.objects.get(invoice=114, firm_id='SHREE')
        self.assertEqual(sale.adjusted_sp, Decimal('14.00'))
        self.assertEqual(sale.tsp, Decimal('20.00'))
        self.assertEqual(sale.tsp_status, 'Partial Adjusted')
        self.assertEqual(sale.advance_adjusted, Decimal('4510.00'))
        self.assertEqual(sale.cash, Decimal('1990.00'))

        self.customer.refresh_from_db()
        self.assertEqual(self.customer.advanced_sp, Decimal('0.00'))
        self.assertEqual(compute_customer_balance(self.customer, 'SHREE'), 0.0)

        sp_row = BillwiseSPSettlement.objects.get(inv_no='114', firm_id='SHREE')
        self.assertEqual(sp_row.used_sp, Decimal('6.00'))
        self.assertEqual(sp_row.used_in, 'Repurchase SAO')
        self.assertEqual(sp_row.status, 'Pending')

        # Subcase B: Hold remainder when Adv. SP = 5 and Bill TSP = 12
        ReceiptVoucher.objects.create(
            r_id=14,
            customer_id=self.customer.id,
            customer_name='Puja',
            paid_in='Cash',
            amount=Decimal('1000.00'),
            paid_against='Advanced',
            buy_sp=Decimal('5.00'),
            firm_id='SHREE',
        )
        self.customer.advanced_sp = Decimal('5.00')
        self.customer.save()
        res_hold = self._post_sale({
            'invoiceNumber': 115,
            'billDate': '2026-12-16',
            'firm_id': 'SHREE',
            'selectedCustomerId': self.customer.id,
            'asclepiusId': 's125fer',
            'customerName': 'Puja',
            'mobile': '8409024969',
            'paymentMode': 'Cash',
            'spCalculationType': 'Adjust',
            'adjustedSPAmount': 5,
            'spRemainderMode': 'Hold',
            'overallBillTotal': 3000,
            'overallSPTotal': 12,
            'items': [{'itemName': 'PROD12', 'group': 'Wellroot', 'quantity': 1, 'rate': 3000, 'sp': 12, 'itemTotal': 3000, 'itemTotalSP': 12}],
        })
        self.assertEqual(res_hold.status_code, 200)
        sale_hold = Sales.objects.get(invoice=115, firm_id='SHREE')
        self.assertEqual(sale_hold.tsp_status, 'Adj+Hold')
        self.assertEqual(sale_hold.adjusted_sp, Decimal('5.00'))
        sp_hold_row = BillwiseSPSettlement.objects.get(inv_no='115', firm_id='SHREE')
        self.assertEqual(sp_hold_row.used_sp, Decimal('7.00'))
        self.assertEqual(sp_hold_row.status, 'Hold')

    def test_rejects_excess_advance_money_adjustment(self):
        res = self._post_sale({
            'invoiceNumber': 116,
            'billDate': '2026-12-16',
            'firm_id': 'SHREE',
            'selectedCustomerId': self.customer.id,
            'asclepiusId': 's125fer',
            'customerName': 'Puja',
            'mobile': '8409024969',
            'paymentMode': 'Adjust & Cash',
            'advanceAdjustedAmount': 12000,
            'cashAmount': 0,
            'spCalculationType': 'Regular',
            'overallBillTotal': 12000,
            'overallSPTotal': 10,
            'customerActions': [{'forId': 's125fer', 'forName': 'Puja', 'types': ['Bill Approved'], 'useSP': 10}],
            'items': [{'itemName': 'PROD', 'group': 'Wellroot', 'quantity': 1, 'rate': 12000, 'sp': 10, 'itemTotal': 12000, 'itemTotalSP': 10}],
        })
        self.assertEqual(res.status_code, 400)
        self.assertFalse(Sales.objects.filter(invoice=116, firm_id='SHREE').exists())


class ReceiptVoucherAutoAdvanceTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        FirmProfile.objects.create(firm_id='SHREE', subdomain='shree', firm_name='Shree Wellness Center')
        self.customer = Customers.objects.create(
            cname='Puja',
            mobile1='8409024969',
            referance='s125fer',
            credit=1000,
            advanced_sp=Decimal('0.00'),
            firm_id='SHREE',
        )
        # Create ₹1,000 outstanding due via a Credit sale
        Sales.objects.create(
            invoice=120,
            asclepius_id='s125fer',
            customer='Puja',
            mobile='8409024969',
            bill_date=date(2026, 12, 15),
            payment_mode='Credit',
            bill_grand_total=1000,
            cash=0,
            upi=0,
            credit=1000,
            tsp=5,
            tsp_status='Earned',
            firm_id='SHREE',
        )

    def _post_receipt(self, payload):
        req = self.factory.post(
            '/api/receipts/save/?firm_id=SHREE',
            data=payload,
            format='json',
            HTTP_X_FIRM_ID='SHREE',
        )
        with patch('store.views.receipt_views.render_weasyprint_pdf', return_value=b'%PDF-1.4\n'):
            return save_receipt_voucher(req)

    def test_15000_paid_with_1000_due_and_zero_buy_sp(self):
        res = self._post_receipt({
            'customer_id': self.customer.id,
            'customer_name': 'Puja',
            'mode': 'Cash',
            'amount': 15000,
            'buy_sp': 0,
            'date': '2026-12-16',
            'firm_id': 'SHREE',
        })
        self.assertEqual(res.status_code, 200)
        self.customer.refresh_from_db()
        # 1000 due settled, 14000 becomes Advance
        self.assertEqual(compute_customer_balance(self.customer, 'SHREE'), -14000.0)
        self.assertEqual(self.customer.credit, -14000)
        self.assertEqual(self.customer.advanced_sp, Decimal('0.00'))

        rec = ReceiptVoucher.objects.filter(customer_id=self.customer.id, firm_id='SHREE').last()
        self.assertEqual(rec.paid_against, 'Advanced')
        self.assertEqual(rec.buy_sp, Decimal('0.00'))
        # Zero Buy SP must NOT create any row in BillwiseSPSettlement (adjust-sp)
        self.assertFalse(BillwiseSPSettlement.objects.filter(inv_no=f'REC-{rec.r_id}').exists())

    def test_15000_paid_with_1000_due_and_positive_buy_sp_adds_to_adjust_sp(self):
        res = self._post_receipt({
            'customer_id': self.customer.id,
            'customer_name': 'Puja',
            'mode': 'UPI',
            'amount': 15000,
            'buy_sp': 50,
            'date': '2026-12-16',
            'customerActions': [
                {'forId': 's125fer', 'forName': 'Puja', 'types': ['Repurchase'], 'repurchaseSubType': 'SAO', 'useSP': 50}
            ],
            'firm_id': 'SHREE',
        })
        self.assertEqual(res.status_code, 200)
        self.customer.refresh_from_db()
        self.assertEqual(compute_customer_balance(self.customer, 'SHREE'), -14000.0)
        self.assertEqual(self.customer.advanced_sp, Decimal('50.00'))

        rec = ReceiptVoucher.objects.filter(customer_id=self.customer.id, firm_id='SHREE').last()
        sp_row = BillwiseSPSettlement.objects.get(inv_no=f'REC-{rec.r_id}', firm_id='SHREE')
        self.assertEqual(sp_row.used_sp, Decimal('50.00'))
        self.assertEqual(sp_row.used_in, 'Repurchase SAO')
        self.assertEqual(sp_row.status, 'Pending')

    def test_partial_due_payment_without_advance_stays_old_bill(self):
        res = self._post_receipt({
            'customer_id': self.customer.id,
            'customer_name': 'Puja',
            'mode': 'Cash',
            'amount': 600,
            'buy_sp': 0,
            'date': '2026-12-16',
            'firm_id': 'SHREE',
        })
        self.assertEqual(res.status_code, 200)
        self.customer.refresh_from_db()
        self.assertEqual(compute_customer_balance(self.customer, 'SHREE'), 400.0)
        rec = ReceiptVoucher.objects.filter(customer_id=self.customer.id, firm_id='SHREE').last()
        self.assertEqual(rec.paid_against, 'Old Bill')
        self.assertFalse(BillwiseSPSettlement.objects.filter(inv_no=f'REC-{rec.r_id}').exists())


class UnholdSalesTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        FirmProfile.objects.create(firm_id='SHREE', subdomain='shree', firm_name='Shree Wellness Center')
        self.customer = Customers.objects.create(
            cname='Ramesh',
            mobile1='9876543210',
            referance='DS100',
            credit=0,
            advanced_sp=Decimal('5.00'),
            firm_id='SHREE',
        )

    def _post_sale(self, payload):
        req = self.factory.post(
            '/api/save-invoice/?firm_id=SHREE',
            data=json.dumps(payload),
            content_type='application/json',
            HTTP_X_FIRM_ID='SHREE',
        )
        with patch('store.views.sales_views_new.render_weasyprint_pdf', return_value=b'%PDF-1.4\n'):
            return save_invoice_mysql(req)

    def test_hold_sale_lists_and_unholds_to_adjust_sp_with_remark(self):
        res_sale = self._post_sale({
            'invoiceNumber': 150,
            'billDate': '2026-12-14',
            'firm_id': 'SHREE',
            'selectedCustomerId': self.customer.id,
            'asclepiusId': 'DS100',
            'customerName': 'Ramesh',
            'mobile': '9876543210',
            'paymentMode': 'Cash',
            'spCalculationType': 'Hold',
            'overallBillTotal': 4200,
            'overallSPTotal': 25,
            'items': [{'itemName': 'HERBAL SYRUP', 'group': 'Wellroot', 'quantity': 2, 'rate': 2100, 'sp': 12.5, 'itemTotal': 4200, 'itemTotalSP': 25}],
        })
        self.assertEqual(res_sale.status_code, 200)

        # 1. Verify Hold bill appears in get_hold_sales
        req_list = self.factory.get('/api/unhold-sales/?firm_id=SHREE', HTTP_X_FIRM_ID='SHREE')
        res_list = get_hold_sales(req_list)
        self.assertEqual(res_list.status_code, 200)
        list_data = json.loads(res_list.content)
        self.assertEqual(len(list_data['data']), 1)
        self.assertEqual(list_data['data'][0]['inv_no'], '150')
        self.assertEqual(list_data['data'][0]['hold_sp'], 25.0)

        # 2. Submit mismatched SP -> rejected (400)
        req_bad = self.factory.post(
            '/api/unhold-sales/submit/?firm_id=SHREE',
            data=json.dumps({
                'inv_no': '150',
                'unhold_date': '2026-12-16',
                'customerActions': [
                    {'forId': 'DS101', 'forName': 'Suresh', 'types': ['Repurchase'], 'repurchaseSubType': 'SAO', 'useSP': 20}
                ],
            }),
            content_type='application/json',
            HTTP_X_FIRM_ID='SHREE',
        )
        self.assertEqual(submit_unhold_sale(req_bad).status_code, 400)

        # 3. Submit full 25 SP split across two IDs
        req_ok = self.factory.post(
            '/api/unhold-sales/submit/?firm_id=SHREE',
            data=json.dumps({
                'inv_no': '150',
                'unhold_date': '2026-12-16',
                'customerActions': [
                    {'forId': 'DS101', 'forName': 'Suresh', 'types': ['Repurchase'], 'repurchaseSubType': 'SAO', 'useSP': 15},
                    {'forId': 'DS102', 'forName': 'Mahesh', 'types': ['Activation'], 'activationSubType': '27', 'useSP': 10, 'remarks': 'Urgent'},
                ],
            }),
            content_type='application/json',
            HTTP_X_FIRM_ID='SHREE',
        )
        res_ok = submit_unhold_sale(req_ok)
        self.assertEqual(res_ok.status_code, 200)

        # Hold row replaced with 2 Pending rows with "Unhold on 16-12-2026"
        self.assertFalse(BillwiseSPSettlement.objects.filter(inv_no='150', status='Hold').exists())
        pending_rows = list(BillwiseSPSettlement.objects.filter(inv_no='150', firm_id='SHREE', status='Pending').order_by('id'))
        self.assertEqual(len(pending_rows), 2)
        self.assertEqual(pending_rows[0].for_id, 'DS101')
        self.assertEqual(pending_rows[0].used_sp, Decimal('15.00'))
        self.assertEqual(pending_rows[0].remarks, 'Unhold on 16-12-2026')
        self.assertEqual(pending_rows[1].for_id, 'DS102')
        self.assertEqual(pending_rows[1].used_sp, Decimal('10.00'))
        self.assertEqual(pending_rows[1].remarks, 'Urgent | Unhold on 16-12-2026')

        # Sales items/amounts unchanged, SP metadata updated
        sale = Sales.objects.get(invoice=150, firm_id='SHREE')
        self.assertEqual(sale.bill_grand_total, 4200)
        self.assertEqual(sale.cash, Decimal('4200.00'))
        self.assertEqual(sale.tsp_status, 'Earned')
        self.assertEqual(sale.for_ids, 'DS101,DS102')
        self.assertEqual(sale.repurchase, 'SAO')
        self.assertEqual(sale.activation, 'Act_27')

        # Bill no longer in get_hold_sales
        res_after = json.loads(get_hold_sales(req_list).content)
        self.assertEqual(res_after['data'], [])

    def test_adj_plus_hold_unhold_preserves_partial_adjusted_status(self):
        self._post_sale({
            'invoiceNumber': 151,
            'billDate': '2026-12-15',
            'firm_id': 'SHREE',
            'selectedCustomerId': self.customer.id,
            'asclepiusId': 'DS100',
            'customerName': 'Ramesh',
            'mobile': '9876543210',
            'paymentMode': 'Cash',
            'spCalculationType': 'Adjust',
            'adjustedSPAmount': 5,
            'spRemainderMode': 'Hold',
            'overallBillTotal': 3000,
            'overallSPTotal': 12,
            'items': [{'itemName': 'TABLET', 'group': 'Wellroot', 'quantity': 1, 'rate': 3000, 'sp': 12, 'itemTotal': 3000, 'itemTotalSP': 12}],
        })
        req_unhold = self.factory.post(
            '/api/unhold-sales/submit/?firm_id=SHREE',
            data=json.dumps({
                'inv_no': '151',
                'unhold_date': '2026-12-16',
                'customerActions': [
                    {'forId': 'DS105', 'forName': 'Kamlesh', 'types': ['Bill Approved'], 'useSP': 7}
                ],
            }),
            content_type='application/json',
            HTTP_X_FIRM_ID='SHREE',
        )
        res = submit_unhold_sale(req_unhold)
        self.assertEqual(res.status_code, 200)
        sale = Sales.objects.get(invoice=151, firm_id='SHREE')
        self.assertEqual(sale.adjusted_sp, Decimal('5.00'))
        self.assertEqual(sale.tsp_status, 'Partial Adjusted')
        row = BillwiseSPSettlement.objects.get(inv_no='151', status='Pending')
        self.assertEqual(row.used_sp, Decimal('7.00'))
        self.assertEqual(row.remarks, 'Unhold on 16-12-2026')


class LiveSPBalanceSelfHealTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.sunita = Customers.objects.create(
            cname='Sunita',
            mobile1='8956895689',
            referance='s23456',
            address='bgp',
            credit=-11828,
            advanced_sp=Decimal('0.00'),  # Stale/zero DB value
            firm_id='SHREE',
        )
        ReceiptVoucher.objects.create(
            r_id=16,
            customer_id=self.sunita.id,
            customer_name='Sunita',
            paid_in='Cash',
            amount=Decimal('19998.00'),
            paid_against='Advanced',
            buy_sp=Decimal('100.00'),
            firm_id='SHREE',
        )
        Sales.objects.create(
            invoice=114,
            asclepius_id='s23456',
            customer='Sunita',
            mobile='8956895689',
            bill_date=date(2026, 12, 17),
            payment_mode='Adjust',
            bill_grand_total=8170,
            cash=0,
            upi=0,
            credit=0,
            advance_adjusted=Decimal('8170.00'),
            adjusted_sp=Decimal('0.00'),  # Even if legacy/unset adjusted_sp
            tsp=Decimal('50.00'),
            tsp_status='Adjusted',
            firm_id='SHREE',
        )

    def test_ledger_and_customers_self_heal_sp_balance_to_50(self):
        self.assertEqual(compute_customer_sp_balance(self.sunita, 'SHREE'), 50.0)

        req_ledger = self.factory.get(f'/api/customers/ledger/{self.sunita.id}/?firm_id=SHREE')
        res_ledger = get_customer_ledger(req_ledger, self.sunita.id)
        self.assertEqual(res_ledger.status_code, 200)
        self.assertEqual(res_ledger.data['customer_info']['current_dues'], -11828.0)
        self.assertEqual(res_ledger.data['customer_info']['advanced_sp'], 50.0)

        self.sunita.refresh_from_db()
        self.assertEqual(self.sunita.advanced_sp, Decimal('50.00'))

        # Reset stale value and verify get_customers also heals it
        self.sunita.advanced_sp = Decimal('0.00')
        self.sunita.save()
        req_list = self.factory.get('/api/get_customers/?firm_id=SHREE')
        res_list = get_customers(req_list)
        self.assertEqual(res_list.status_code, 200)
        sunita_row = next(c for c in res_list.data['customers'] if c['id'] == self.sunita.id)
        self.assertEqual(sunita_row['advanced_sp'], 50.0)


class RemainingPaidShortAndExcessTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        FirmProfile.objects.create(firm_id='SHREE', subdomain='shree', firm_name='Shree Wellness Center')
        self.customer = Customers.objects.create(
            cname='Sunita',
            mobile1='8956895689',
            referance='s23456',
            credit=-3132,
            advanced_sp=Decimal('0.00'),
            firm_id='SHREE',
        )
        ReceiptVoucher.objects.create(
            r_id=16,
            customer_id=self.customer.id,
            customer_name='Sunita',
            paid_in='Cash',
            amount=Decimal('3132.00'),
            paid_against='Advanced',
            buy_sp=Decimal('0.00'),
            firm_id='SHREE',
        )

    def _post_sale_and_capture_ctx(self, payload):
        captured = {}

        def _fake_pdf(template_src, context_dict, firm=None):
            captured.update(context_dict)
            return b'%PDF-1.4\n'

        req = self.factory.post(
            '/api/save-invoice/?firm_id=SHREE',
            data=json.dumps(payload),
            content_type='application/json',
            HTTP_X_FIRM_ID='SHREE',
        )
        with patch('store.views.sales_views_new.render_weasyprint_pdf', side_effect=_fake_pdf):
            res = save_invoice_mysql(req)
        return res, captured

    def _base_payload(self, inv_no, paid_amt):
        return {
            'invoiceNumber': inv_no,
            'billDate': '2026-12-17',
            'firm_id': 'SHREE',
            'selectedCustomerId': self.customer.id,
            'asclepiusId': 's23456',
            'customerName': 'Sunita',
            'mobile': '8956895689',
            'paymentMode': 'Adjust & Cash',
            'advanceAdjustedAmount': 3132,
            'remainingPaidAmount': paid_amt,
            'cashAmount': paid_amt,
            'spCalculationType': 'Regular',
            'overallBillTotal': 3656,
            'overallSPTotal': 8,
            'customerActions': [{'forId': 's23456', 'forName': 'Sunita', 'types': ['Repurchase'], 'repurchaseSubType': 'SGO', 'useSP': 8}],
            'items': [{'itemName': 'PROD', 'group': 'Wellroot', 'quantity': 1, 'rate': 3656, 'sp': 8, 'itemTotal': 3656, 'itemTotalSP': 8}],
        }

    def test_524_remaining_500_paid_leaves_24_due(self):
        res, ctx = self._post_sale_and_capture_ctx(self._base_payload(116, 500))
        self.assertEqual(res.status_code, 200)
        sale = Sales.objects.get(invoice=116, firm_id='SHREE')
        self.assertEqual(sale.advance_adjusted, Decimal('3132.00'))
        self.assertEqual(sale.cash, Decimal('500.00'))
        self.assertEqual(sale.credit, Decimal('24.00'))
        self.assertEqual(compute_customer_balance(self.customer, 'SHREE'), 24.0)
        self.assertEqual(ctx['remaining_payable_amt'], 524)
        self.assertEqual(ctx['paid_now_amt'], 500)
        self.assertEqual(ctx['credit_amt'], 24)
        self.assertEqual(ctx['excess_advance_amt'], 0)

    def test_524_remaining_600_paid_creates_76_advance(self):
        res, ctx = self._post_sale_and_capture_ctx(self._base_payload(117, 600))
        self.assertEqual(res.status_code, 200)
        sale = Sales.objects.get(invoice=117, firm_id='SHREE')
        self.assertEqual(sale.advance_adjusted, Decimal('3132.00'))
        self.assertEqual(sale.cash, Decimal('600.00'))
        self.assertEqual(sale.credit, Decimal('0.00'))
        self.assertEqual(compute_customer_balance(self.customer, 'SHREE'), -76.0)
        self.assertEqual(ctx['remaining_payable_amt'], 524)
        self.assertEqual(ctx['paid_now_amt'], 600)
        self.assertEqual(ctx['credit_amt'], 0)
        self.assertEqual(ctx['excess_advance_amt'], 76)

    def test_524_remaining_524_paid_clears_balance_to_0(self):
        res, ctx = self._post_sale_and_capture_ctx(self._base_payload(118, 524))
        self.assertEqual(res.status_code, 200)
        sale = Sales.objects.get(invoice=118, firm_id='SHREE')
        self.assertEqual(sale.advance_adjusted, Decimal('3132.00'))
        self.assertEqual(sale.cash, Decimal('524.00'))
        self.assertEqual(sale.credit, Decimal('0.00'))
        self.assertEqual(compute_customer_balance(self.customer, 'SHREE'), 0.0)
        self.assertEqual(ctx['remaining_payable_amt'], 524)
        self.assertEqual(ctx['paid_now_amt'], 524)
        self.assertEqual(ctx['credit_amt'], 0)
        self.assertEqual(ctx['excess_advance_amt'], 0)

