import io
import json
import os
import base64
import re
from django.http import HttpResponse, JsonResponse
from django.template.loader import render_to_string
from django.views.decorators.csrf import csrf_exempt
from django.db import transaction 
from django.db.models import Q
from weasyprint import HTML, CSS
from ..models import Sales, Customers, StockForSale, EstimatedSales, FirmProfile, ItemMaster, BillwiseSPSettlement
from django.conf import settings
from decimal import Decimal
from .number_to_words import convert_number_to_words
from .customers_views import compute_customer_balance, compute_customer_sp_balance
from store.middleware import get_current_firm_id, get_current_firm_profile

# ==========================================
# 🛠️ HELPER FUNCTIONS
# ==========================================

def render_weasyprint_pdf(template_src, context_dict, firm=None):
    """HTML Template ko WeasyPrint ki madad se crisp PDF binary me convert karta hai."""
    if not firm and 'firm' in context_dict:
        firm = context_dict['firm']
    if not firm:
        firm = FirmProfile.objects.first()
    context_dict['firm'] = firm
    
    html_string = render_to_string(template_src, context_dict)
    pdf_file = HTML(string=html_string, base_url=str(settings.BASE_DIR)).write_pdf()
    return pdf_file

def format_action_used_in(action):
    """Format single or multi-select SP action types with their respective subtypes."""
    types = action.get('types')
    if isinstance(types, list) and types:
        parts = []
        for t in types:
            if t == 'Activation' and action.get('activationSubType'):
                parts.append(f"Activation {action.get('activationSubType')}")
            elif t == 'Repurchase' and action.get('repurchaseSubType'):
                parts.append(f"Repurchase {action.get('repurchaseSubType')}")
            else:
                parts.append(str(t))
        return ", ".join(parts)
    used_in_str = action.get('type', '') or ''
    if action.get('subType'):
        used_in_str = f"{used_in_str} {action.get('subType')}".strip()
    return used_in_str


def safe_float(value):
    """String se symbols (₹, g) hata kar safe float return karta hai."""
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    cleaned_value = re.sub(r'[^0-9.]', '', str(value))
    try:
        return float(cleaned_value) if cleaned_value else 0.0
    except ValueError:
        return 0.0


def safe_int_round(value):
    """Numeric value ko round karke full integer bana deta hai."""
    if value is None:
        return 0
    if isinstance(value, (int, float)):
        return int(round(float(value)))
    cleaned_value = re.sub(r'[^0-9.]', '', str(value))
    try:
        return int(round(float(cleaned_value))) if cleaned_value else 0
    except ValueError:
        return 0


# ==========================================
# 🧾 SALES VOUCHER BACKEND ENDPOINTS (Firm Scoped)
# ==========================================

@csrf_exempt
def get_next_invoice_no(request):
    """Bill type (Regular ya Estimated) ke aadhar par next invoice number return karein."""
    if request.method == 'GET':
        try:
            bill_type = request.GET.get('type', 'Regular')
            query_firm = request.GET.get('firm_id') or request.headers.get('X-Firm-ID')
            firm_id = query_firm.strip().upper() if query_firm else get_current_firm_id(request)
            
            # Estimated ke case me EstimatedSales, nahi toh Sales table se data uthayein (Firm Scoped)
            if bill_type == 'Estimated':
                all_invoices = EstimatedSales.objects.filter(firm_id__iexact=firm_id).values_list('invoice', flat=True)
            else:
                all_invoices = Sales.objects.filter(firm_id__iexact=firm_id).values_list('invoice', flat=True)
                
            numeric_invoices = []
            for inv in all_invoices:
                if inv and str(inv).isdigit():
                    numeric_invoices.append(int(inv))
            
            next_invoice = max(numeric_invoices) + 1 if numeric_invoices else 1
            return JsonResponse({'success': True, 'next_invoice_no': str(next_invoice)})
        except Exception as e:
            return JsonResponse({'success': False, 'message': str(e)}, status=500)


@csrf_exempt
def save_invoice_mysql(request):
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            query_firm = data.get('firm_id') or request.GET.get('firm_id') or request.headers.get('X-Firm-ID')
            firm_id = query_firm.strip().upper() if query_firm else get_current_firm_id(request)
            firm_profile = FirmProfile.objects.filter(firm_id__iexact=firm_id).first() or get_current_firm_profile(request)
            items_data = data.get('items', [])
            bill_type = data.get('billType', 'Regular')
            
            if not items_data:
                return JsonResponse({'status': 'error', 'message': 'Grid me koi item nahi hai!'}, status=400)
            
            extracted_address = data.get('address') or data.get('customerAddress') or ""
            payment_mode = (data.get('paymentMode') or '').strip()
            overall_total = safe_float(data.get('overallBillTotal', 0))
            overall_sp_total = round(safe_float(data.get('overallSPTotal', 0)), 2)
            raw_cash = safe_float(data.get('cashAmount', 0))
            raw_upi = safe_float(data.get('upiAmount', 0))
            raw_credit = safe_float(data.get('creditAmount', 0))
            raw_adv_money = safe_float(data.get('advanceAdjustedAmount', 0))
            has_explicit_adv_money = ('advanceAdjustedAmount' in data and data.get('advanceAdjustedAmount') is not None)
            has_explicit_paid = ('remainingPaidAmount' in data and data.get('remainingPaidAmount') is not None)

            sp_calc_type = (data.get('spCalculationType') or 'Regular').strip()
            sp_remainder_mode = (data.get('spRemainderMode') or 'Regular').strip()
            has_explicit_adj_sp = ('adjustedSPAmount' in data and data.get('adjustedSPAmount') is not None)
            raw_adj_sp = safe_float(data.get('adjustedSPAmount', 0)) if has_explicit_adj_sp else None

            req_user = getattr(request, 'user', None)
            logged_user = data.get('soldBy') or data.get('username') or ""
            if (not logged_user or logged_user == "--") and req_user and req_user.is_authenticated:
                logged_user = req_user.first_name or req_user.username or "Admin"
            if not logged_user or logged_user == "--":
                logged_user = "Admin"

            # Resolve firm-scoped customer before computing advance & SP splits
            customer_id = data.get('selectedCustomerId')
            cust_name = str(data.get('customerName') or '').strip()
            cust_mobile = str(data.get('mobile') or '').strip()
            cust_ds = str(data.get('asclepiusId') or '').strip()
            cust_address = str(extracted_address or '').strip()

            clean_digits = re.sub(r'\D', '', cust_mobile)
            last_10 = clean_digits[-10:] if len(clean_digits) >= 10 else clean_digits
            clean_firm = 'DEMO' if 'DEMO' in firm_id else ('SHREE' if 'SHREE' in firm_id else firm_id)

            customer = None
            if customer_id:
                customer = Customers.objects.filter(id=customer_id, firm_id__iexact=clean_firm).first()

            # Strict DS Code match (do not fall back to mobile-only match)
            if not customer and cust_ds and cust_ds != '-':
                customer = Customers.objects.filter(referance__iexact=cust_ds, firm_id__iexact=clean_firm).first()

            if not customer and bill_type != 'Estimated' and (cust_ds or cust_name or last_10):
                try:
                    formatted_cname = " ".join([w.capitalize() for w in cust_name.split()]) if cust_name else f"Customer {cust_ds or last_10}"
                    customer = Customers.objects.create(
                        cname=formatted_cname,
                        mobile1=last_10 if last_10 else None,
                        address=cust_address,
                        referance=cust_ds if cust_ds and cust_ds != '-' else None,
                        status="Active",
                        credit=0,
                        advanced_sp=0.00,
                        firm_id=clean_firm
                    )
                except Exception as ex:
                    print(f"Customer auto-create error in save_invoice_mysql: {ex}")

            available_advance_money = 0.0
            available_adv_sp = 0.0
            if customer:
                live_bal = compute_customer_balance(customer, clean_firm)
                available_advance_money = round(max(0.0, -live_bal), 2)
                available_adv_sp = compute_customer_sp_balance(customer, clean_firm)

            # Determine Advance Money Adjusted for this bill
            if has_explicit_adv_money:
                if raw_adv_money > 0 and customer and available_advance_money + 0.01 < raw_adv_money:
                    return JsonResponse({
                        'status': 'error',
                        'message': f'Advance Adjusted (₹{raw_adv_money:.0f}) available advance (₹{available_advance_money:.0f}) se zyada nahi ho sakta!'
                    }, status=400)
                advance_adjusted_val = round(min(max(0.0, raw_adv_money), overall_total), 2)
            elif payment_mode == 'Adjust':
                advance_adjusted_val = round(min(available_advance_money, overall_total), 2) if available_advance_money > 0 else overall_total
            else:
                advance_adjusted_val = 0.0

            remaining_payable = round(max(0.0, overall_total - advance_adjusted_val), 2)

            # Compute Cash / UPI / Credit over remaining_payable (supports partial < remaining AND excess > remaining)
            norm_mode = payment_mode.lower()
            if payment_mode == 'Adjust' and remaining_payable <= 0 and not has_explicit_paid:
                cash_val = 0.0
                upi_val = 0.0
                credit_val = 0.0
            elif norm_mode in ['cash', 'adjust & cash', 'advance & cash']:
                cash_val = raw_cash if has_explicit_paid else remaining_payable
                upi_val = 0.0
                credit_val = round(max(0.0, remaining_payable - cash_val), 2)
            elif norm_mode in ['upi', 'adjust & upi', 'advance & upi']:
                cash_val = 0.0
                upi_val = raw_upi if has_explicit_paid else remaining_payable
                credit_val = round(max(0.0, remaining_payable - upi_val), 2)
            elif norm_mode in ['credit', 'adjust & credit', 'advance & credit'] or (payment_mode == 'Adjust' and remaining_payable > 0 and not has_explicit_paid):
                cash_val = 0.0
                upi_val = 0.0
                credit_val = remaining_payable
            elif norm_mode in ['cash & credit', 'adjust & cash & credit']:
                cash_val = raw_cash
                credit_val = round(max(0.0, remaining_payable - cash_val), 2)
                upi_val = 0.0
            elif norm_mode in ['cash & upi', 'adjust & cash & upi']:
                cash_val = raw_cash
                upi_val = raw_upi if has_explicit_paid else round(max(0.0, remaining_payable - cash_val), 2)
                credit_val = round(max(0.0, remaining_payable - cash_val - upi_val), 2)
            elif norm_mode in ['upi & credit', 'adjust & upi & credit']:
                cash_val = 0.0
                upi_val = raw_upi
                credit_val = round(max(0.0, remaining_payable - upi_val), 2)
            elif norm_mode in ['cash & upi & credit', 'adjust & cash & upi & credit']:
                cash_val = raw_cash
                upi_val = raw_upi
                credit_val = round(max(0.0, remaining_payable - cash_val - upi_val), 2)
            else:
                cash_val = raw_cash
                upi_val = raw_upi
                credit_val = raw_credit

            # Normalize payment_mode string stored on Sales for clarity
            stored_payment_mode = payment_mode
            if advance_adjusted_val > 0:
                if remaining_payable <= 0 and (cash_val + upi_val) <= 0:
                    stored_payment_mode = 'Adjust'
                elif 'adjust' not in norm_mode and 'advance' not in norm_mode:
                    stored_payment_mode = f"Adjust & {payment_mode}"

            # Compute SP Split: Advance SP vs Remaining New SP (Regular or Hold)
            adjusted_sp_val = 0.0
            excess_sp_val = overall_sp_total
            if sp_calc_type == 'Hold':
                adjusted_sp_val = 0.0
                excess_sp_val = overall_sp_total
                tsp_status_val = 'Hold'
            elif sp_calc_type == 'Adjust':
                if raw_adj_sp is not None:
                    adjusted_sp_val = round(min(max(0.0, raw_adj_sp), available_adv_sp, overall_sp_total), 2) if customer else 0.0
                else:
                    adjusted_sp_val = round(min(available_adv_sp, overall_sp_total), 2) if customer else overall_sp_total
                excess_sp_val = round(max(0.0, overall_sp_total - adjusted_sp_val), 2)

                if excess_sp_val <= 0:
                    tsp_status_val = 'Adjusted'
                elif sp_remainder_mode == 'Hold':
                    tsp_status_val = 'Adj+Hold' if adjusted_sp_val > 0 else 'Hold'
                else:
                    tsp_status_val = 'Partial Adjusted' if adjusted_sp_val > 0 else 'Earned'
            else:
                adjusted_sp_val = 0.0
                excess_sp_val = overall_sp_total
                tsp_status_val = 'Earned'

            settlement_amt_val = safe_int_round(cash_val + upi_val + advance_adjusted_val)

            with transaction.atomic():
                for item in items_data:
                    current_tag = item.get('tagId')
                    item_qty = safe_int_round(item.get('quantity', 1))
                    
                    if bill_type == 'Estimated':
                        EstimatedSales.objects.create(
                            invoice=data.get('invoiceNumber'),
                            customer=data.get('customerName'),
                            mobile=data.get('mobile'),
                            addresses=extracted_address,  
                            email=data.get('email'),
                            bill_date=data.get('billDate'),
                            payment_mode=stored_payment_mode,
                            bill_grand_total=safe_int_round(overall_total),
                            bill_sattlement_amt=settlement_amt_val,
                            item_name=item.get('itemName'),
                            item_id=item.get('itemId'),
                            remarks=item.get('remarks'),
                            rate=safe_float(item.get('rate', 0)),
                            discount=safe_float(item.get('discount', 0)),
                            total=safe_float(item.get('itemTotal', 0)),
                            cash=cash_val,
                            credit=credit_val,
                            upi=upi_val,
                            advance_adjusted=advance_adjusted_val,
                            sold_by=logged_user,
                            status="Estimated",
                            tsp_status=tsp_status_val,
                            firm_id=firm_id
                        )
                    else:
                        if current_tag:
                            clean_tag = str(current_tag).strip()
                            try:
                                stock_item = StockForSale.objects.filter(tag_text=clean_tag, firm_id__iexact=firm_id).first()
                                if stock_item:
                                    cur_qty = float(stock_item.purchase_quantity or 0)
                                    stock_item.purchase_quantity = max(0.0, cur_qty - item_qty)
                                    stock_item.save()

                                item_master = ItemMaster.objects.filter(tag_text=clean_tag).first()
                                if item_master:
                                    firm_num = item_master._resolve_firm_num(firm_id)
                                    cur_m_qty = item_master.get_firm_stock(firm_id)
                                    new_m_qty = max(0.0, cur_m_qty - item_qty)
                                    setattr(item_master, f'available_quantity_{firm_num}', new_m_qty)
                                    if firm_num == 1:
                                        item_master.available_quantity = new_m_qty
                                    item_master.save()
                            except Exception:
                                pass

                        Sales.objects.create(
                            invoice=data.get('invoiceNumber'),
                            sales_order_id=data.get('salesOrderId'),
                            asclepius_id=data.get('asclepiusId'),
                            customer=data.get('customerName'),
                            mobile=data.get('mobile'),
                            addresses=extracted_address,  
                            email=data.get('email'),
                            bill_date=data.get('billDate'),
                            payment_mode=stored_payment_mode,
                            bill_grand_total=safe_int_round(overall_total),
                            bill_sattlement_amt=settlement_amt_val,
                            item_name=item.get('itemName'),
                            item_id=item.get('itemId'),
                            item_group=item.get('group'),
                            remarks=item.get('remarks'),
                            quantity=safe_int_round(item.get('quantity', 1)),
                            rate=safe_float(item.get('rate', 0)),
                            discount=safe_float(item.get('discount', 0)),
                            total=safe_float(item.get('itemTotal', 0)),
                            cash=cash_val,
                            credit=credit_val,
                            upi=upi_val,
                            advance_adjusted=advance_adjusted_val,
                            adjusted_sp=adjusted_sp_val,
                            sold_by=logged_user,
                            status=data.get('status') or "Saved",
                            repurchase=data.get('repurchase', ''),
                            activation=data.get('activation', ''),
                            for_ids=data.get('forIds', ''),
                            for_name=data.get('forNames', '') or data.get('forName', ''),
                            sp=safe_float(item.get('sp', 0)),
                            tsp=overall_sp_total,
                            tsp_status=tsp_status_val,
                            firm_id=firm_id
                        )

                # Save into BillwiseSPSettlement Table (Firm Scoped, Regular bills only)
                if bill_type != 'Estimated':
                    if sp_calc_type == 'Hold':
                        BillwiseSPSettlement.objects.create(
                            inv_no=data.get('invoiceNumber'),
                            tsp=overall_sp_total,
                            customer=data.get('customerName'),
                            for_id=data.get('asclepiusId') or '',
                            for_name=data.get('customerName') or '',
                            used_in='Hold',
                            used_sp=overall_sp_total,
                            status="Hold",
                            remarks="Hold",
                            bill_date=data.get('billDate'),
                            firm_id=firm_id
                        )
                    elif sp_calc_type == 'Adjust':
                        if excess_sp_val > 0:
                            if sp_remainder_mode == 'Hold':
                                rem_remark = f"Hold (Adv. SP Adj: {adjusted_sp_val:.2f})" if adjusted_sp_val > 0 else "Hold"
                                BillwiseSPSettlement.objects.create(
                                    inv_no=data.get('invoiceNumber'),
                                    tsp=overall_sp_total,
                                    customer=data.get('customerName'),
                                    for_id=data.get('asclepiusId') or '',
                                    for_name=data.get('customerName') or '',
                                    used_in='Hold',
                                    used_sp=excess_sp_val,
                                    status="Hold",
                                    remarks=rem_remark,
                                    bill_date=data.get('billDate'),
                                    firm_id=firm_id
                                )
                            else:
                                customer_actions = data.get('customerActions', [])
                                for action in customer_actions:
                                    used_in_str = format_action_used_in(action)
                                    act_remark = action.get('remarks') or ''
                                    if adjusted_sp_val > 0:
                                        adv_note = f"Adv. SP Adj: {adjusted_sp_val:.2f}"
                                        act_remark = f"{act_remark} ({adv_note})".strip() if act_remark else adv_note
                                    BillwiseSPSettlement.objects.create(
                                        inv_no=data.get('invoiceNumber'),
                                        tsp=overall_sp_total,
                                        customer=data.get('customerName'),
                                        for_id=action.get('forId'),
                                        for_name=action.get('forName', '') or '',
                                        used_in=used_in_str,
                                        used_sp=safe_float(action.get('useSP', 0)),
                                        status="Pending",
                                        remarks=act_remark,
                                        bill_date=data.get('billDate'),
                                        firm_id=firm_id
                                    )
                    else:
                        customer_actions = data.get('customerActions', [])
                        for action in customer_actions:
                            used_in_str = format_action_used_in(action)
                            BillwiseSPSettlement.objects.create(
                                inv_no=data.get('invoiceNumber'),
                                tsp=overall_sp_total,
                                customer=data.get('customerName'),
                                for_id=action.get('forId'),
                                for_name=action.get('forName', '') or '',
                                used_in=used_in_str,
                                used_sp=safe_float(action.get('useSP', 0)),
                                status="Pending",
                                remarks=action.get('remarks'),
                                bill_date=data.get('billDate'),
                                firm_id=firm_id
                            )

                    # Customer Ledger & Advanced SP Sync (Firm Scoped)
                    if customer:
                        try:
                            adv_sp_bal = compute_customer_sp_balance(customer, clean_firm)
                            due_bal = compute_customer_balance(customer, clean_firm)
                            customer.advanced_sp = Decimal(str(round(adv_sp_bal, 2)))
                            customer.credit = int(round(due_bal))
                            customer.save(update_fields=['credit', 'advanced_sp'])
                        except Exception as sync_err:
                            print(f"Sales customer ledger sync error for {customer.id}: {sync_err}")

            sales_order_id = data.get('salesOrderId')
            if sales_order_id:
                from store.models import SalesOrder
                SalesOrder.objects.filter(order_number=sales_order_id, firm_id=firm_id).update(status='done/sold')

            save_folder = os.path.join(settings.MEDIA_ROOT, 'invoices')
            invoice_title = "ESTIMATED BILL" if bill_type == 'Estimated' else "SALES INVOICE"
                
            if not os.path.exists(save_folder):
                os.makedirs(save_folder, exist_ok=True)
                
            from .receipt_views import get_logo_base64
            logo_base64 = get_logo_base64(firm_profile=firm_profile)
                    
            if req_user and req_user.is_authenticated:
                logged_user = req_user.first_name or req_user.username or "Admin"
            elif data.get('soldBy'):
                logged_user = data.get('soldBy')
            elif data.get('username'):
                logged_user = data.get('username')            
            
            cleaned_items = []
            total_tsp = 0
            for item in items_data:
                raw_img = item.get('image') or item.get('imageUrl') or ""
                image_path = ""
                
                if raw_img:
                    if '/media/' in raw_img:
                        relative_path = raw_img.split('/media/')[-1]
                        full_path = os.path.join(settings.MEDIA_ROOT, relative_path)
                    else:
                        full_path = os.path.join(settings.MEDIA_ROOT, raw_img)

                    if os.path.exists(full_path):
                        image_path = 'file:///' + full_path.replace('\\', '/')
                    elif raw_img.startswith('http') or raw_img.startswith('data:'):
                        image_path = raw_img

                sp_val = safe_float(item.get('itemTotalSP', 0))
                total_tsp += sp_val
                
                cleaned_items.append({
                    'itemId': item.get('itemId'),
                    'itemName': item.get('itemName'),
                    'image': image_path,
                    'group': item.get('group', ''),
                    'quantity': safe_int_round(item.get('quantity', 1)),
                    'rate': safe_int_round(item.get('rate', 0)),
                    'sp': sp_val,
                    'itemTotal': safe_int_round(item.get('itemTotal', 0))
                })
            
            overall_total_val = safe_int_round(data.get('overallBillTotal', 0))
            formatted_grand_total = f"Rs. {overall_total_val}/-"
            amount_in_words = convert_number_to_words(overall_total_val)

            customer_actions = data.get('customerActions', [])
            cleaned_sp_adjustments = []
            if (sp_calc_type == 'Regular') or (sp_calc_type == 'Adjust' and excess_sp_val > 0 and sp_remainder_mode != 'Hold'):
                for idx, action in enumerate(customer_actions, 1):
                    used_in_str = format_action_used_in(action)
                    cleaned_sp_adjustments.append({
                        'slno': idx,
                        'for_id': action.get('forId') or '-',
                        'name': action.get('forName') or action.get('name') or '-',
                        'sp': safe_float(action.get('useSP', 0)),
                        'used_in': used_in_str or '-'
                    })

            subdomain = (firm_profile.subdomain if firm_profile and firm_profile.subdomain else firm_id).lower()
            firm_website = f"{subdomain}.asclepiusstore.in"

            invoice_data = {
                'is_hold_sp': (tsp_status_val == 'Hold' and adjusted_sp_val <= 0),
                'is_adjusted_sp': (adjusted_sp_val > 0 and excess_sp_val <= 0),
                'is_partial_adjusted_sp': (adjusted_sp_val > 0 and excess_sp_val > 0),
                'adjusted_sp_amt': round(adjusted_sp_val, 2),
                'remaining_sp_hold': round(excess_sp_val, 2) if (sp_calc_type == 'Adjust' and excess_sp_val > 0 and sp_remainder_mode == 'Hold') else 0,
                'sp_adjustments': cleaned_sp_adjustments,
                'invoice_title': invoice_title, 
                'invoice_number': data.get('invoiceNumber'),
                'bill_date': data.get('billDate'),
                'customer_name': data.get('customerName'),
                'contact': data.get('mobile'),
                'address': extracted_address if extracted_address else "N/A",
                'payment_mode': stored_payment_mode,
                'items': cleaned_items,
                'total_tsp': total_tsp,
                'grand_total': safe_int_round(overall_total),
                'formatted_grand_total': formatted_grand_total,
                'amount_in_words': amount_in_words,
                'cgst': 0,       
                'sgst': 0,       
                'bill_settlement_amt': settlement_amt_val,
                'logo_base64': logo_base64,
                'advance_adjusted_amt': safe_int_round(advance_adjusted_val),
                'remaining_payable_amt': safe_int_round(remaining_payable),
                'paid_now_amt': safe_int_round(cash_val + upi_val),
                'excess_advance_amt': safe_int_round(max(0.0, (cash_val + upi_val) - remaining_payable)),
                'cash_amt': safe_int_round(cash_val),
                'credit_amt': safe_int_round(credit_val),
                'upi_amt': safe_int_round(upi_val),
                'sold_by': logged_user,
                'firm': firm_profile,
                'firm_website': firm_website,
            }
            
            pdf_data = render_weasyprint_pdf('store/invoice_pdf.html', invoice_data, firm=firm_profile)
            
            if pdf_data:
                invoice_num = invoice_data.get('invoice_number', 'unknown')
                prefix = "Est_Invoice_" if bill_type == 'Estimated' else "Invoice_"
                file_path = os.path.join(save_folder, f"{prefix}{firm_id}_{invoice_num}.pdf")
                
                with open(file_path, 'wb') as f:
                    f.write(pdf_data)
                response = HttpResponse(pdf_data, content_type='application/pdf')
                response['Content-Disposition'] = f'inline; filename="{prefix}{invoice_num}.pdf"'
                return response
            
            return JsonResponse({'status': 'error', 'message': 'PDF Generation Failed'}, status=500)
            
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=400)
