import io
import json
import os
import base64
import re
from django.http import HttpResponse, JsonResponse, FileResponse
from django.template.loader import render_to_string
from django.views.decorators.csrf import csrf_exempt
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from django.conf import settings 
from store.models import FirmProfile
from store.serializers import SalesSerializer
from store.models import Sales, Customers, EstimatedSales
from store.middleware import get_current_firm_id, get_current_firm_profile


def render_to_pdf(template_src, context_dict, request=None):
    firm = get_current_firm_profile(request) if request else FirmProfile.objects.first()
    context_dict['firm'] = firm
    template = render_to_string(template_src, context_dict)
    result = io.BytesIO()
    pdf = pisa.pisaDocument(io.BytesIO(template.encode("UTF-8")), result)
    if not pdf.err:
        return result.getvalue()
    return None

def safe_float(value):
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
    if value is None:
        return 0
    if isinstance(value, (int, float)):
        return int(round(float(value)))
    cleaned_value = re.sub(r'[^0-9.]', '', str(value))
    try:
        return int(round(float(cleaned_value))) if cleaned_value else 0
    except ValueError:
        return 0

@csrf_exempt
@api_view(['GET', 'POST'])
def get_sales_data(request):
    firm_id = get_current_firm_id(request)
    if request.method == 'GET':
        sales = Sales.objects.filter(firm_id=firm_id).order_by('-id')
        serializer = SalesSerializer(sales, many=True)
        return Response(serializer.data)
    elif request.method == 'POST':
        data = request.data.copy() if hasattr(request.data, 'copy') else dict(request.data)
        data['firm_id'] = firm_id
        serializer = SalesSerializer(data=data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

@csrf_exempt
@api_view(['GET'])
def get_sales_register(request):
    if request.method == 'GET':
        try:
            query_firm = request.GET.get('firm_id') or request.GET.get('firm')
            firm_id = query_firm.upper() if query_firm else get_current_firm_id(request)
            from_date = request.GET.get('from')
            to_date = request.GET.get('to')

            if not from_date or not to_date:
                return JsonResponse({
                    'success': False, 
                    'message': 'Date range (From aur To) dalna zaroori hai!'
                }, status=400)

            # Plain date-to-date search from Sales (Firm Scoped)
            sales_records = Sales.objects.filter(bill_date__range=[from_date, to_date], firm_id__iexact=firm_id).order_by('-id')

            sales_list = []
            for record in sales_records:
                formatted_date = ""
                if record.bill_date:
                    try:
                        if hasattr(record.bill_date, 'strftime'):
                            formatted_date = record.bill_date.strftime('%d-%b-%Y')
                        else:
                            formatted_date = str(record.bill_date)
                    except Exception:
                        formatted_date = str(record.bill_date)

                sp_value = 0
                if record.item_id:
                    from store.models import ItemMaster
                    try:
                        item_m = ItemMaster.objects.filter(tag_text=record.item_id).first()
                        if item_m:
                            sp_value = item_m.sp
                    except Exception:
                        pass
                        
                sales_list.append({
                    'invoice': str(record.invoice or ''),
                    'date': formatted_date,
                    'name': str(record.customer or 'Walk-in Customer'),
                    'address': str(record.addresses or ''),
                    'mobile': str(record.mobile or ''),
                    'tagId': str(record.item_id or ''),
                    'itemName': str(record.item_name or ''),
                    'quantity': str(record.quantity or '1'),
                    'rate': str(record.rate or '0'),
                    'purity': '',
                    'making': '0',
                    'discount': str(record.discount or '0'),
                    'sp': str(sp_value or '0'),
                    'preTotal': str(record.total or '0'),
                    'cgst': '0',
                    'sgst': '0',
                    'subTotal': '0',
                    'payMode': str(record.payment_mode or 'Cash'),
                    'billTotal': str(record.bill_grand_total or '0'),
                    'soldBy': 'Admin'
                })

            return Response({'success': True, 'data': sales_list}, status=status.HTTP_200_OK)

        except Exception as e:
            return Response({'success': False, 'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


def _get_firm_logo_base64(firm_profile=None):
    from .receipt_views import get_logo_base64
    return get_logo_base64(firm_profile=firm_profile)


def _build_and_render_invoice_pdf(invoice_no, request=None):
    from store.models import StockForSale, ItemMaster, BillwiseSPSettlement
    from .number_to_words import convert_number_to_words
    from weasyprint import HTML

    clean_inv_str = str(invoice_no).replace('Invoice_', '').replace('Est_Invoice_', '').strip()
    prefix_firm_id = None
    if '_' in clean_inv_str:
        parts = clean_inv_str.split('_')
        if parts[0].upper() in ['DEMO', 'SHREE']:
            prefix_firm_id = parts[0].upper()
            clean_inv_str = parts[-1]
    elif '-' in clean_inv_str:
        parts = clean_inv_str.split('-')
        if parts[0].upper() in ['DEMO', 'SHREE']:
            prefix_firm_id = parts[0].upper()
            clean_inv_str = parts[-1]

    inv_lookup = clean_inv_str
    try:
        inv_lookup = int(clean_inv_str)
    except (ValueError, TypeError):
        pass

    query_firm = (request.GET.get('firm_id') or request.GET.get('firm')) if request else None
    req_firm_id = prefix_firm_id or (query_firm.upper() if query_firm else None) or (get_current_firm_id(request) if request else None)

    # 1. Search in Sales (Firm Scoped first)
    sales_records = Sales.objects.none()
    is_estimated = False

    if req_firm_id:
        sales_records = Sales.objects.filter(invoice=inv_lookup, firm_id__iexact=req_firm_id)
        if not sales_records.exists():
            sales_records = EstimatedSales.objects.filter(invoice=inv_lookup, firm_id__iexact=req_firm_id)
            if sales_records.exists():
                is_estimated = True
        if not sales_records.exists():
            sales_records = Sales.objects.filter(invoice=str(inv_lookup), firm_id__iexact=req_firm_id)
        if not sales_records.exists():
            sales_records = EstimatedSales.objects.filter(invoice=str(inv_lookup), firm_id__iexact=req_firm_id)
            if sales_records.exists():
                is_estimated = True

    # Fallback to unscoped search if not found
    if not sales_records.exists():
        sales_records = Sales.objects.filter(invoice=inv_lookup)
        if not sales_records.exists():
            sales_records = EstimatedSales.objects.filter(invoice=inv_lookup)
            if sales_records.exists():
                is_estimated = True

    if not sales_records.exists():
        return None, f"Invoice #{invoice_no} ka record database me nahi mila!"

    first_record = sales_records.first()
    firm_id = first_record.firm_id or req_firm_id or 'SHREE'
    firm_profile = FirmProfile.objects.filter(firm_id__iexact=firm_id).first() or (get_current_firm_profile(request) if request else None) or FirmProfile.objects.first()
    logo_base64 = _get_firm_logo_base64(firm_profile)

    subdomain = (firm_profile.subdomain if firm_profile and firm_profile.subdomain else firm_id).lower()
    firm_website = f"{subdomain}.asclepiusstore.in"

    cleaned_items = []
    total_tsp = 0.0

    for s in sales_records:
        sp_val = float(s.sp or 0)
        item_img_url = ""
        if s.item_id:
            stock_item = StockForSale.objects.filter(tag_text=s.item_id, firm_id=firm_id).first()
            if not stock_item:
                stock_item = StockForSale.objects.filter(tag_text=s.item_id).first()
            if stock_item and stock_item.item_image:
                try:
                    if hasattr(stock_item.item_image, 'path') and os.path.exists(stock_item.item_image.path):
                        item_img_url = 'file:///' + stock_item.item_image.path.replace('\\', '/')
                    elif stock_item.item_image.url:
                        item_img_url = stock_item.item_image.url
                except Exception:
                    pass

            if not sp_val:
                im = ItemMaster.objects.filter(tag_text=s.item_id, firm_id=firm_id).first()
                if not im:
                    im = ItemMaster.objects.filter(tag_text=s.item_id).first()
                if im and im.sp:
                    sp_val = float(im.sp)

        qty = int(s.quantity or 1)
        item_total_sp = sp_val * qty
        total_tsp += item_total_sp

        rate_val = safe_int_round(s.rate)
        item_total_val = safe_int_round(s.total) if s.total else (rate_val * qty)

        cleaned_items.append({
            'item_id': s.item_id or '',
            'item_group': s.item_group or '',
            'group': s.item_group or '',
            'item_name': s.item_name or '',
            'itemName': s.item_name or '',
            'quantity': qty,
            'rate': rate_val,
            'total': item_total_val,
            'itemTotal': item_total_val,
            'sp': sp_val,
            'tsp': item_total_sp,
            'image_url': item_img_url,
            'image': item_img_url,
        })

    grand_total_val = safe_int_round(first_record.bill_grand_total) if first_record.bill_grand_total else sum(i['total'] for i in cleaned_items)
    amount_in_words = convert_number_to_words(grand_total_val)
    settlement_amt = safe_int_round(first_record.bill_sattlement_amt) if first_record.bill_sattlement_amt else grand_total_val

    cash_amt_val = safe_int_round(first_record.cash) if getattr(first_record, 'cash', None) is not None else 0
    credit_amt_val = safe_int_round(first_record.credit) if getattr(first_record, 'credit', None) is not None else 0
    upi_amt_val = safe_int_round(first_record.upi) if getattr(first_record, 'upi', None) is not None else 0
    advance_adjusted_val = safe_int_round(getattr(first_record, 'advance_adjusted', 0) or 0)
    if advance_adjusted_val == 0 and (first_record.payment_mode or '').strip().lower() == 'adjust':
        advance_adjusted_val = grand_total_val

    # Also load SP adjustments if any
    sp_adj_records = BillwiseSPSettlement.objects.filter(inv_no=str(inv_lookup), firm_id__iexact=firm_id)
    cleaned_sp_adjustments = []
    tsp_status_val = (getattr(first_record, 'tsp_status', '') or '').strip()
    adjusted_sp_val = round(safe_float(getattr(first_record, 'adjusted_sp', 0) or 0), 2)
    if adjusted_sp_val == 0 and (tsp_status_val == 'Adjusted' or (first_record.payment_mode or '').strip().lower() == 'adjust'):
        adjusted_sp_val = round(total_tsp, 2)

    is_hold_sp = (tsp_status_val == 'Hold')
    is_adjusted_sp = False
    is_partial_adjusted_sp = False
    remaining_sp_hold = 0.0

    for adj in sp_adj_records:
        if adj.status == 'Hold' or adj.used_in == 'Hold':
            if adjusted_sp_val > 0 or tsp_status_val == 'Adj+Hold':
                remaining_sp_hold += safe_float(adj.used_sp or 0)
            else:
                is_hold_sp = True
        else:
            cleaned_sp_adjustments.append({
                'slno': len(cleaned_sp_adjustments) + 1,
                'for_id': adj.for_id or '-',
                'name': adj.for_name or '-',
                'sp': safe_float(adj.used_sp or 0),
                'used_in': adj.used_in or '-'
            })

    if adjusted_sp_val > 0 and (cleaned_sp_adjustments or remaining_sp_hold > 0 or tsp_status_val in ['Partial Adjusted', 'Adj+Hold']):
        is_partial_adjusted_sp = True
        is_hold_sp = False
    elif tsp_status_val == 'Adjusted' or ((first_record.payment_mode or '').strip().lower() == 'adjust' and not is_hold_sp and not cleaned_sp_adjustments):
        is_adjusted_sp = True

    remaining_payable_val = max(0, grand_total_val - advance_adjusted_val)
    paid_now_val = cash_amt_val + upi_amt_val
    excess_advance_val = max(0, paid_now_val - remaining_payable_val)

    invoice_data = {
        'invoice': str(first_record.invoice or invoice_no),
        'invoice_number': str(first_record.invoice or invoice_no),
        'bill_type': 'Estimate' if is_estimated else 'Tax Invoice',
        'invoice_title': 'ESTIMATED BILL' if is_estimated else 'SALES INVOICE',
        'is_estimated': is_estimated,
        'asclepius_id': first_record.asclepius_id or '',
        'customer': first_record.customer or 'Walk-in Customer',
        'customer_name': first_record.customer or 'Walk-in Customer',
        'addresses': first_record.addresses or '',
        'address': first_record.addresses or 'N/A',
        'mobile': first_record.mobile or '',
        'contact': first_record.mobile or '',
        'email': first_record.email or '',
        'payment_mode': first_record.payment_mode or 'Cash',
        'bill_date': first_record.bill_date.strftime('%d-%b-%Y') if first_record.bill_date else '',
        'remarks': first_record.remarks or '',
        'items': cleaned_items,
        'grand_total': grand_total_val,
        'total_tsp': round(total_tsp, 2),
        'amount_in_words': amount_in_words,
        'firm': firm_profile,
        'firm_website': firm_website,
        'cgst': 0,
        'sgst': 0,
        'bill_settlement_amt': settlement_amt,
        'logo_base64': logo_base64,
        'advance_adjusted_amt': advance_adjusted_val,
        'remaining_payable_amt': remaining_payable_val,
        'paid_now_amt': paid_now_val,
        'excess_advance_amt': excess_advance_val,
        'cash_amt': cash_amt_val,
        'credit_amt': credit_amt_val,
        'upi_amt': upi_amt_val,
        'sold_by': first_record.sold_by or 'Admin',
        'is_hold_sp': is_hold_sp,
        'is_adjusted_sp': is_adjusted_sp,
        'is_partial_adjusted_sp': is_partial_adjusted_sp,
        'adjusted_sp_amt': round(adjusted_sp_val, 2),
        'remaining_sp_hold': round(remaining_sp_hold, 2),
        'sp_adjustments': cleaned_sp_adjustments,
    }

    html_string = render_to_string('store/invoice_pdf.html', invoice_data)
    pdf_bytes = HTML(string=html_string, base_url=str(settings.BASE_DIR)).write_pdf()
    return pdf_bytes, None


@api_view(['GET'])
def view_saved_invoice_pdf(request, invoice_no):
    try:
        ua = (request.META.get('HTTP_USER_AGENT') or '').lower()
        if 'facebookexternalhit' in ua or 'facebot' in ua:
            return HttpResponse(status=404)

        clean_inv_str = str(invoice_no).replace('Invoice_', '').replace('Est_Invoice_', '').strip()
        prefix_firm_id = None
        if '_' in clean_inv_str:
            parts = clean_inv_str.split('_')
            if parts[0].upper() in ['DEMO', 'SHREE']:
                prefix_firm_id = parts[0].upper()
                clean_inv_str = parts[-1]
        elif '-' in clean_inv_str:
            parts = clean_inv_str.split('-')
            if parts[0].upper() in ['DEMO', 'SHREE']:
                prefix_firm_id = parts[0].upper()
                clean_inv_str = parts[-1]

        query_firm = request.GET.get('firm_id') or request.GET.get('firm')
        firm_id = prefix_firm_id or (query_firm.upper() if query_firm else get_current_firm_id(request))

        # Disk cache filename is scoped by firm_id so Shree and Demo never collide
        firm_filename = f"Invoice_{firm_id}_{clean_inv_str}.pdf"
        client_filename = f"Invoice_{clean_inv_str}.pdf"

        # Check possible on-disk cache locations for this firm's file
        possible_paths = [
            os.path.join(settings.MEDIA_ROOT, 'invoices', firm_filename),
            os.path.join(settings.BASE_DIR, 'media', 'invoices', firm_filename),
        ]

        for full_file_path in possible_paths:
            if os.path.exists(full_file_path):
                response = FileResponse(open(full_file_path, 'rb'), content_type='application/pdf')
                response['Content-Disposition'] = f'inline; filename="{client_filename}"'
                return response

        pdf_bytes, err = _build_and_render_invoice_pdf(invoice_no, request=request)
        if pdf_bytes:
            try:
                cache_dir = os.path.join(settings.MEDIA_ROOT, 'invoices')
                if not os.path.exists(cache_dir):
                    os.makedirs(cache_dir, exist_ok=True)
                cache_file = os.path.join(cache_dir, firm_filename)
                with open(cache_file, 'wb') as f:
                    f.write(pdf_bytes)
            except Exception:
                pass

            response = HttpResponse(pdf_bytes, content_type='application/pdf')
            response['Content-Disposition'] = f'inline; filename="{client_filename}"'
            return response

        return Response({
            'success': False, 
            'message': err or f'Bhai, invoice #{invoice_no} ka record nahi mila!'
        }, status=status.HTTP_404_NOT_FOUND)

    except Exception as e:
        return Response({
            'success': False, 
            'message': f'Backend error: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
