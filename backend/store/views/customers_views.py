import json
import re
from decimal import Decimal
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from django.db.models import Q

# Main store.models se Models safely import kiye hain
from store.models import Customers, Sales, ReceiptVoucher
from store.middleware import get_current_firm_id

# 🔤 Helper: Har word ka pehla letter capital aur baaki small
def format_title_case(name_str):
    if not name_str:
        return ""
    return " ".join([word.capitalize() for word in name_str.strip().split()])

# 📱 Helper: Strict Indian Mobile Validation (10 digits starting with 6, 7, 8, or 9)
def validate_indian_mobile(mobile_str, field_name="Mobile Number", required=False):
    if not mobile_str:
        if required:
            return False, None, f"{field_name} dalna anivarya (mandatory) hai!"
        return True, None, None
    clean = re.sub(r'[\s\-\(\)\+]', '', str(mobile_str))
    if len(clean) == 12 and clean.startswith('91'):
        clean = clean[2:]
    elif len(clean) == 11 and clean.startswith('0'):
        clean = clean[1:]
    if not clean.isdigit():
        return False, None, f"{field_name} me sirf numbers (digits) hone chahiye!"
    if len(clean) != 10:
        return False, None, f"{field_name} bilkul 10-digit ka hona chahiye (Aapne {len(clean)} digits dale hain)!"
    if clean[0] not in ['6', '7', '8', '9']:
        return False, None, f"{field_name} sahi nahi hai! Indian mobile number 6, 7, 8 ya 9 se shuru hona chahiye."
    if len(set(clean)) == 1:
        return False, None, f"{field_name} galat lag raha hai (sabhi digits same hain)!"
    return True, clean, None

# 🔥 1. Naya Customer Add / Purana Update karne ka API (Firm Scoped)
@csrf_exempt
@api_view(['POST'])
def add_customer(request):
    try:
        query_firm = request.data.get('firm_id') or request.GET.get('firm_id') or request.headers.get('X-Firm-ID')
        firm_id = query_firm.strip().upper() if query_firm else get_current_firm_id(request)
        clean_firm = 'DEMO' if 'DEMO' in firm_id else ('SHREE' if 'SHREE' in firm_id else firm_id)
        data = request.data
        customer_id = data.get('id')
        mobile1 = (data.get('mobile1') or data.get('mobile') or '').strip()
        mobile2 = (data.get('mobile2') or '').strip()
        email = (data.get('email') or '').strip()
        address = (data.get('address') or '').strip()
        ds_id = (data.get('ds_id') or data.get('referance') or '').strip()
        remarks = (data.get('remarks') or '').strip()
        raw_name = (data.get('cname') or '').strip()
        formatted_name = format_title_case(raw_name)

        is_new = not customer_id
        is_m1_valid, clean_m1, err_m1 = validate_indian_mobile(mobile1, "Mobile 1", required=is_new)
        if not is_m1_valid:
            return Response({'success': False, 'message': err_m1}, status=status.HTTP_400_BAD_REQUEST)
        mobile1 = clean_m1 or ''

        if mobile2:
            is_m2_valid, clean_m2, err_m2 = validate_indian_mobile(mobile2, "Mobile 2", required=False)
            if not is_m2_valid:
                return Response({'success': False, 'message': err_m2}, status=status.HTTP_400_BAD_REQUEST)
            if clean_m2 and clean_m2 == mobile1:
                return Response({'success': False, 'message': 'Mobile 2 aur Mobile 1 dono same nahi ho sakte! Alag number daalein.'}, status=status.HTTP_400_BAD_REQUEST)
            mobile2 = clean_m2 or ''
        
        # 🔄 CASE 1: UPDATE
        if customer_id:
            customer = Customers.objects.filter(id=customer_id, firm_id__iexact=clean_firm).first() or Customers.objects.filter(id=customer_id).first()
            if not customer:
                return Response({'success': False, 'message': 'Update ke liye customer nahi mila!'}, status=status.HTTP_404_NOT_FOUND)
            
            customer.cname = formatted_name
            customer.mobile1 = mobile1 if mobile1 else None
            customer.mobile2 = mobile2 if mobile2 else None
            customer.email = email if email else None
            customer.address = address
            customer.referance = ds_id if ds_id else None
            customer.remarks = remarks
            customer.firm_id = clean_firm
            customer.save()
            
            return Response({'success': True, 'message': f'Customer "{customer.cname}" ka record safaltapoorvak UPDATE ho gaya!'}, status=status.HTTP_200_OK)
            
        # ➕ CASE 2: ADD NEW
        else:
            if ds_id and Customers.objects.filter(referance=ds_id, firm_id__iexact=clean_firm).exists():
                return Response({'success': False, 'message': f'Is DS Code ({ds_id}) se customer pehle se maujood hai!'}, status=status.HTTP_400_BAD_REQUEST)
            
            customer = Customers.objects.create(
                cname=formatted_name,
                mobile1=mobile1 if mobile1 else None,
                mobile2=mobile2 if mobile2 else None,
                email=email if email else None,
                address=address,
                referance=ds_id if ds_id else None,
                remarks=remarks if remarks else '',
                status="Active",
                credit=0,
                firm_id=clean_firm
            )
            return Response({
                'success': True, 
                'message': 'Naya Customer safaltapoorvak add ho gaya!',
                'customer': {
                    'id': customer.id,
                    'name': customer.cname,
                    'mobile': customer.mobile1 or '',
                    'mobile2': customer.mobile2 or '',
                    'address': customer.address or '',
                    'email': customer.email or '',
                    'current_dues': customer.credit or 0,
                    'ds_id': customer.referance or ''
                }
            }, status=status.HTTP_201_CREATED)
            
    except Exception as e:
        return Response({'success': False, 'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

# 🔥 1B. Online Order/Enquiry se Customer Check aur Auto-Add (Firm Scoped)
@csrf_exempt
@api_view(['POST'])
def ensure_customer_from_order(request):
    try:
        query_firm = request.data.get('firm_id') or request.GET.get('firm_id') or request.headers.get('X-Firm-ID')
        firm_id = query_firm.strip().upper() if query_firm else get_current_firm_id(request)
        clean_firm = 'DEMO' if 'DEMO' in firm_id else ('SHREE' if 'SHREE' in firm_id else firm_id)
        clean_firm = 'DEMO' if 'DEMO' in firm_id else ('SHREE' if 'SHREE' in firm_id else firm_id)

        data = request.data
        ds_id = str(data.get('ds_id') or data.get('asclepius_id') or '').strip()
        raw_name = str(data.get('cname') or data.get('customer_name') or '').strip()
        mobile = str(data.get('mobile') or data.get('mobile1') or data.get('customer_mobile') or '').strip()
        address = str(data.get('address') or data.get('customer_address') or '').strip()

        formatted_name = format_title_case(raw_name)

        # Clean digits from mobile
        clean_digits = re.sub(r'\D', '', mobile)
        clean_mobile = clean_digits[-10:] if len(clean_digits) >= 10 else clean_digits

        existing_customer = None

        # 🎯 STRICT RULE: Customers table ke 'Referance' field ko enquiries page ID (ds_id / asclepius_id) se match karna hai.
        # Mobile number se match nahi karna hai kyuki 2 ya zyada customers ke mobile number same ho sakte hain.
        if ds_id and ds_id != '-':
            existing_customer = Customers.objects.filter(referance__iexact=ds_id, firm_id__iexact=clean_firm).first()

        # Agar pehle se maujood hai to "chhor dena hai" (return existing customer as-is)
        if existing_customer:
            due_bal = compute_customer_balance(existing_customer, clean_firm)
            return Response({
                'success': True,
                'already_exists': True,
                'message': f'Customer "{existing_customer.cname}" (DS: {existing_customer.referance}) pehle se Customers table ({clean_firm}) me maujood hai.',
                'customer': {
                    'id': existing_customer.id,
                    'name': existing_customer.cname or '',
                    'ds_id': existing_customer.referance or '',
                    'mobile': existing_customer.mobile1 or '',
                    'address': existing_customer.address or '',
                    'current_dues': due_bal,
                    'firm_id': clean_firm
                }
            }, status=status.HTTP_200_OK)

        # Agar table me nahi hai to "jor dena hai" (create new customer)
        new_customer = Customers.objects.create(
            cname=formatted_name or f"Customer {ds_id or clean_mobile}",
            mobile1=clean_mobile if clean_mobile else None,
            address=address,
            referance=ds_id if ds_id and ds_id != '-' else None,
            status="Active",
            credit=0,
            advanced_sp=0.00,
            firm_id=clean_firm
        )

        return Response({
            'success': True,
            'already_exists': False,
            'message': f'Customer "{new_customer.cname}" safaltapoorvak Customers table ({clean_firm}) me add ho gaya!',
            'customer': {
                'id': new_customer.id,
                'name': new_customer.cname,
                'ds_id': new_customer.referance or '',
                'mobile': new_customer.mobile1 or '',
                'address': new_customer.address or '',
                'current_dues': 0,
                'firm_id': clean_firm
            }
        }, status=status.HTTP_201_CREATED)

    except Exception as e:
        return Response({'success': False, 'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


# 🧮 Live Unified Balance Engine for Customer (Firm Scoped)
def _get_customer_sales_and_receipts(customer, clean_firm):
    """
    Fetch Sales and ReceiptVoucher records belonging strictly to a single customer
    so customers with the same name never share transactions or balances.
    """
    ref = str(customer.referance or '').strip()
    if ref == '-':
        ref = ''
    cname = str(customer.cname or '').strip()

    mobile_variants = []
    for raw_m in (customer.mobile1, customer.mobile2):
        digits = re.sub(r'\D', '', str(raw_m or ''))
        if digits:
            last10 = digits[-10:] if len(digits) >= 10 else digits
            if last10 not in mobile_variants:
                mobile_variants.append(last10)

    no_ds_q = Q(asclepius_id__isnull=True) | Q(asclepius_id='') | Q(asclepius_id='-')
    mobile_q = Q()
    for mob in mobile_variants:
        mobile_q |= Q(mobile=mob) | Q(mobile__endswith=mob)

    sales_filter = None
    if ref:
        # Strict DS Code match; legacy bills missing asclepius_id require both name and mobile match
        sales_filter = Q(asclepius_id__iexact=ref)
        if cname and mobile_variants:
            sales_filter |= (no_ds_q & Q(customer__iexact=cname) & mobile_q)
    else:
        # Non-DS customers must never pull bills belonging to a DS Code
        if cname and mobile_variants:
            sales_filter = no_ds_q & mobile_q & (
                Q(customer__iexact=cname) | Q(customer__isnull=True) | Q(customer='')
            )
        elif mobile_variants:
            sales_filter = no_ds_q & mobile_q
        elif cname:
            sales_filter = no_ds_q & (Q(mobile__isnull=True) | Q(mobile='')) & Q(customer__iexact=cname)

    if sales_filter is not None:
        sales_records = list(
            Sales.objects.filter(sales_filter, firm_id__iexact=clean_firm).order_by('bill_date', 'invoice')
        )
    else:
        sales_records = []

    receipts = ReceiptVoucher.objects.filter(
        customer_id=customer.id,
        firm_id__iexact=clean_firm
    ).order_by('on_date')

    return sales_records, receipts


def compute_customer_balance(customer, firm_id):
    """
    Computes real-time live balance for a customer from Sales invoices and ReceiptVouchers.
    Net Due = Total Invoiced - (Total Paid on Sales + Total Receipts)
    Returns float balance (positive = due, negative = advance).
    """
    try:
        clean_firm = 'DEMO' if 'DEMO' in str(firm_id).upper() else ('SHREE' if 'SHREE' in str(firm_id).upper() else str(firm_id).upper())
        sales_records, receipts = _get_customer_sales_and_receipts(customer, clean_firm)

        invoices_dict = {}
        for s in sales_records:
            inv_key = s.invoice if s.invoice else f"order_{s.sales_order_id or s.id}"
            if inv_key not in invoices_dict:
                invoices_dict[inv_key] = {
                    'grand_total': float(s.bill_grand_total or s.total or 0),
                    'cash': float(s.cash or 0),
                    'upi': float(s.upi or 0)
                }

        if not invoices_dict and not receipts.exists():
            return 0.0

        total_bills = sum(inv['grand_total'] for inv in invoices_dict.values())
        total_sales_paid = sum(inv['cash'] + inv['upi'] for inv in invoices_dict.values())
        total_receipts = sum(float(r.amount or 0) for r in receipts)

        net_due = round(total_bills - (total_sales_paid + total_receipts), 2)
        return net_due
    except Exception as e:
        print(f"Error computing customer balance for {customer.id}: {e}")
        return float(customer.credit or 0)


def compute_customer_sp_balance(customer, firm_id, sales_records=None, receipts=None):
    """
    Computes real-time live Advance SP balance for a customer from ReceiptVouchers and Sales.
    Live Adv. SP = max(0, Total Buy SP on Advance Receipts - Total Adjusted SP on Sales)
    """
    try:
        clean_firm = 'DEMO' if 'DEMO' in str(firm_id).upper() else ('SHREE' if 'SHREE' in str(firm_id).upper() else str(firm_id).upper())
        if sales_records is None or receipts is None:
            sales_records, receipts = _get_customer_sales_and_receipts(customer, clean_firm)

        total_adv_sp_bought = sum(
            float(r.buy_sp or 0)
            for r in receipts
            if float(r.buy_sp or 0) > 0
        )

        invoices_dict = {}
        for s in sales_records:
            inv_key = s.invoice if s.invoice else f"order_{s.sales_order_id or s.id}"
            if inv_key not in invoices_dict:
                adj_sp = float(getattr(s, 'adjusted_sp', 0) or 0)
                tsp_status_val = (getattr(s, 'tsp_status', '') or '').strip()
                if adj_sp > 0:
                    used_adv_sp = adj_sp
                elif tsp_status_val == 'Adjusted':
                    used_adv_sp = float(s.tsp or 0)
                else:
                    used_adv_sp = 0.0
                invoices_dict[inv_key] = used_adv_sp

        total_adv_sp_used = sum(invoices_dict.values())
        if total_adv_sp_bought == 0 and total_adv_sp_used == 0:
            return round(float(getattr(customer, 'advanced_sp', 0) or 0.0), 2)
        return round(max(0.0, total_adv_sp_bought - total_adv_sp_used), 2)
    except Exception as e:
        print(f"Error computing customer SP balance for {customer.id}: {e}")
        return float(getattr(customer, 'advanced_sp', 0) or 0)


# 🔥 2. Customer Ledger (Firm Scoped)
@api_view(['GET'])
def get_customer_ledger(request, customer_id):
    try:
        query_firm = request.data.get('firm_id') or request.GET.get('firm_id') or request.headers.get('X-Firm-ID')
        firm_id = query_firm.strip().upper() if query_firm else get_current_firm_id(request)
        clean_firm = 'DEMO' if 'DEMO' in firm_id else ('SHREE' if 'SHREE' in firm_id else firm_id)
        customer = Customers.objects.filter(id=customer_id, firm_id__iexact=firm_id).first()
        if not customer:
            customer = Customers.objects.filter(id=customer_id).first()
            if customer and customer.firm_id:
                firm_id = customer.firm_id.upper()
                clean_firm = 'DEMO' if 'DEMO' in firm_id else ('SHREE' if 'SHREE' in firm_id else firm_id)
        if not customer:
            return Response({'success': False, 'message': 'Customer nahi mila!'}, status=status.HTTP_404_NOT_FOUND)
            
        sales_records, receipts = _get_customer_sales_and_receipts(customer, clean_firm)

        invoices_dict = {}
        for s in sales_records:
            inv_key = s.invoice if s.invoice else f"order_{s.sales_order_id or s.id}"
            if inv_key not in invoices_dict:
                invoices_dict[inv_key] = {
                    'invoice': s.invoice,
                    'sales_order_id': s.sales_order_id,
                    'bill_date': s.bill_date,
                    'grand_total': s.bill_grand_total or s.total or 0,
                    'settlement_amt': s.bill_sattlement_amt or 0,
                    'cash': float(s.cash or 0),
                    'upi': float(s.upi or 0),
                    'credit': float(s.credit or 0),
                    'tsp': float(s.tsp or 0),
                    'tsp_status': s.tsp_status or 'Earned',
                    'items': []
                }
            invoices_dict[inv_key]['items'].append({
                'item_name': s.item_name,
                'quantity': s.quantity,
                'rate': s.rate,
                'total': s.total
            })

        all_transactions = []
        for inv_key, inv_data in invoices_dict.items():
            b_date = inv_data['bill_date']
            b_date_str = str(b_date) if b_date else ''
            disp_date = b_date.strftime('%d-%b-%Y') if hasattr(b_date, 'strftime') else b_date_str
            doc_str = f"Invoice #{inv_data['invoice']}" if inv_data['invoice'] else f"Order #{inv_data['sales_order_id']}"
            g_total = float(inv_data['grand_total'])
            paid_on_sale = float(inv_data['cash']) + float(inv_data['upi'])

            all_transactions.append({
                'type': 'Sale',
                'date': b_date_str,
                'display_date': disp_date,
                'doc_no': doc_str,
                'ref_no': str(inv_data['invoice'] or inv_data['sales_order_id'] or '-'),
                'particulars': doc_str,
                'total_amount': g_total,
                'debit': g_total,
                'credit': paid_on_sale,
                'cash': float(inv_data['cash']),
                'upi': float(inv_data['upi']),
                'credit_added': float(inv_data['credit']),
                'tsp': float(inv_data['tsp']),
                'tsp_status': inv_data['tsp_status'],
                'items': inv_data['items']
            })

        for r in receipts:
            r_date = r.on_date.date() if hasattr(r.on_date, 'date') else r.on_date
            r_date_str = str(r_date) if r_date else ''
            disp_date = r.on_date.strftime('%d-%b-%Y') if hasattr(r.on_date, 'strftime') else r_date_str
            amt = float(r.amount)

            all_transactions.append({
                'type': 'Receipt',
                'date': r_date_str,
                'display_date': disp_date,
                'doc_no': f"REC-{r.r_id}",
                'ref_no': f"REC-{r.r_id}",
                'particulars': f"Receipt Voucher ({r.paid_in})",
                'received_amount': amt,
                'debit': 0.0,
                'credit': amt,
                'payment_mode': r.paid_in or 'Cash',
                'tsp': float(r.buy_sp or 0) if r.paid_against == 'Advanced' else 0,
                'remarks': r.remarks or ''
            })

        all_transactions.sort(key=lambda x: str(x['date']) if x['date'] else '')

        running_balance = 0.0
        for t in all_transactions:
            running_balance += (t['debit'] - t['credit'])
            t['balance'] = round(running_balance, 2)

        # 🔄 Live balance & SP balance calculation & automatic self-healing sync
        due_bal = compute_customer_balance(customer, clean_firm)
        adv_sp_bal = compute_customer_sp_balance(customer, clean_firm, sales_records=sales_records, receipts=receipts)
        try:
            rounded_due = int(round(due_bal))
            dec_adv_sp = Decimal(str(round(adv_sp_bal, 2)))
            fields_to_update = []
            if customer.credit != rounded_due:
                customer.credit = rounded_due
                fields_to_update.append('credit')
            if Decimal(str(customer.advanced_sp or 0)) != dec_adv_sp:
                customer.advanced_sp = dec_adv_sp
                fields_to_update.append('advanced_sp')
            if fields_to_update:
                customer.save(update_fields=fields_to_update)
        except Exception:
            pass

        return Response({
            'success': True,
            'customer_info': {
                'id': customer.id,
                'name': customer.cname or '',
                'ds_code': customer.referance or '',
                'address': customer.address or '',
                'mobile1': customer.mobile1 or '',
                'mobile2': customer.mobile2 or '',
                'current_dues': due_bal,
                'advanced_sp': adv_sp_bal
            },
            'customer': {
                'id': customer.id,
                'name': customer.cname or '',
                'ds_id': customer.referance or '',
                'mobile': customer.mobile1 or '',
                'address': customer.address or '',
                'current_dues': due_bal,
                'calculated_dues': due_bal,
                'advanced_sp': adv_sp_bal
            },
            'transactions': all_transactions
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({'success': False, 'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


# 🔥 3. React Dropdown ke liye Customers Fetch (Firm Scoped)
@api_view(['GET'])
def get_customers(request):
    try:
        query_firm = request.data.get('firm_id') or request.GET.get('firm_id') or request.headers.get('X-Firm-ID')
        firm_id = query_firm.strip().upper() if query_firm else get_current_firm_id(request)
        clean_firm = 'DEMO' if 'DEMO' in firm_id else ('SHREE' if 'SHREE' in firm_id else firm_id)
        customers_query = Customers.objects.filter(firm_id__iexact=clean_firm)
        customers_list = []
        for c in customers_query:
            due_bal = compute_customer_balance(c, clean_firm)
            adv_sp_bal = compute_customer_sp_balance(c, clean_firm)
            try:
                rounded_due = int(round(due_bal))
                dec_adv_sp = Decimal(str(round(adv_sp_bal, 2)))
                fields_to_update = []
                if c.credit != rounded_due:
                    c.credit = rounded_due
                    fields_to_update.append('credit')
                if Decimal(str(c.advanced_sp or 0)) != dec_adv_sp:
                    c.advanced_sp = dec_adv_sp
                    fields_to_update.append('advanced_sp')
                if fields_to_update:
                    c.save(update_fields=fields_to_update)
            except Exception:
                pass

            customers_list.append({
                'id': c.id,
                'name': c.cname if c.cname else '',
                'mobile': c.mobile1 if c.mobile1 else '', 
                'mobile2': c.mobile2 if c.mobile2 else '', 
                'address': c.address if c.address else '',
                'email': c.email if c.email else '',
                'ds_id': c.referance if c.referance else '',
                'remarks': c.remarks if c.remarks else '',
                'current_dues': due_bal,
                'advanced_sp': adv_sp_bal
            })
            
        return Response({'success': True, 'customers': customers_list}, status=status.HTTP_200_OK)
    except Exception as e:
        return Response({'success': False, 'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['DELETE'])
def delete_customer(request, customer_id):
    try:
        query_firm = request.data.get('firm_id') or request.GET.get('firm_id') or request.headers.get('X-Firm-ID')
        firm_id = query_firm.strip().upper() if query_firm else get_current_firm_id(request)
        clean_firm = 'DEMO' if 'DEMO' in firm_id else ('SHREE' if 'SHREE' in firm_id else firm_id)
        customer = Customers.objects.filter(id=customer_id, firm_id__iexact=firm_id).first()
        if not customer:
            return Response({'success': False, 'message': 'Customer not found'}, status=status.HTTP_404_NOT_FOUND)
        if customer.credit and float(customer.credit) > 0:
            return Response({'success': False, 'message': 'Inka credit clear nahi hai, isliye inka details delete nahi kiya ja sakta hai.'}, status=status.HTTP_400_BAD_REQUEST)
        customer.delete()
        return Response({'success': True, 'message': 'Customer deleted successfully!'}, status=status.HTTP_200_OK)
    except Customers.DoesNotExist:
        return Response({'success': False, 'message': 'Customer not found'}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({'success': False, 'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
