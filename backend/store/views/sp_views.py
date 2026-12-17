import json
from datetime import datetime
from zoneinfo import ZoneInfo
from django.db import transaction
from django.http import JsonResponse
from django.utils.dateparse import parse_date
from django.views.decorators.csrf import csrf_exempt
from ..models import BillwiseSPSettlement, Sales
from store.middleware import get_current_firm_id
from .sales_views_new import format_action_used_in, safe_float

@csrf_exempt
def get_sp_settlements(request):
    if request.method == 'GET':
        firm_id = get_current_firm_id(request)
        from_date = request.GET.get('fromDate')
        to_date = request.GET.get('toDate')
        status = request.GET.get('status')
        
        queryset = BillwiseSPSettlement.objects.filter(firm_id=firm_id).order_by('-id')
        
        if from_date:
            queryset = queryset.filter(bill_date__gte=from_date)
        if to_date:
            queryset = queryset.filter(bill_date__lte=to_date)
        if status and status != 'All':
            queryset = queryset.filter(status=status)
            
        data = list(queryset.values())
        return JsonResponse({'status': 'success', 'data': data})
        
    return JsonResponse({'status': 'error', 'message': 'Invalid request method'}, status=405)

@csrf_exempt
def update_sp_settlement_status(request):
    if request.method == 'POST':
        try:
            firm_id = get_current_firm_id(request)
            data = json.loads(request.body)
            item_id = data.get('id')
            new_status = data.get('status')
            
            if not item_id or not new_status:
                return JsonResponse({'status': 'error', 'message': 'Missing ID or Status'}, status=400)
                
            item = BillwiseSPSettlement.objects.filter(id=item_id, firm_id=firm_id).first()
            if not item:
                return JsonResponse({'status': 'error', 'message': 'Record not found'}, status=404)
                
            item.status = new_status
            if new_status == 'Done':
                raw_date = data.get('updated_date')
                parsed_date = None
                if raw_date:
                    try:
                        parsed_date = datetime.strptime(str(raw_date).strip(), '%Y-%m-%d').date()
                    except ValueError:
                        parsed_date = None
                item.updated_date = parsed_date or datetime.now(ZoneInfo('Asia/Kolkata')).date()
            else:
                item.updated_date = None
            item.save()
            
            return JsonResponse({
                'status': 'success',
                'message': 'Status updated successfully',
                'updated_date': item.updated_date.isoformat() if item.updated_date else None
            })
            
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=500)
            
    return JsonResponse({'status': 'error', 'message': 'Invalid request method'}, status=405)


def _resolve_firm_id(request):
    query_firm = request.GET.get('firm_id') or request.headers.get('X-Firm-ID')
    return query_firm.strip().upper() if query_firm else get_current_firm_id(request)


def _parse_inv_lookup(inv_no):
    inv_str = str(inv_no or '').strip()
    return int(inv_str) if inv_str.isdigit() else inv_str


def _build_sale_sp_metadata(customer_actions):
    repurchase_arr = []
    activation_arr = []
    for_ids_arr = []
    for_names_arr = []

    for a in customer_actions:
        types = a.get('types') if isinstance(a.get('types'), list) else ([a.get('type')] if a.get('type') else [])
        if 'Bill Approved' in types:
            repurchase_arr.append('Bill Approved')
        if 'Repurchase' in types:
            rep_sub = a.get('repurchaseSubType') or (a.get('subType') if a.get('type') == 'Repurchase' else '')
            if rep_sub:
                repurchase_arr.append(rep_sub)
        if 'Activation' in types:
            act_sub = a.get('activationSubType') or (a.get('subType') if a.get('type') == 'Activation' else '')
            if act_sub:
                activation_arr.append(f"Act_{act_sub}")
        if a.get('forId'):
            for_ids_arr.append(str(a.get('forId')).strip())
        if a.get('forName'):
            for_names_arr.append(str(a.get('forName')).strip())

    return {
        'repurchase': ','.join(repurchase_arr),
        'activation': ','.join(activation_arr),
        'for_ids': ','.join(for_ids_arr),
        'for_name': ','.join(for_names_arr),
    }


@csrf_exempt
def get_hold_sales(request):
    if request.method != 'GET':
        return JsonResponse({'status': 'error', 'message': 'Invalid request method'}, status=405)

    try:
        firm_id = _resolve_firm_id(request)
        hold_settlements = BillwiseSPSettlement.objects.filter(
            firm_id__iexact=firm_id,
            status='Hold',
        ).order_by('-bill_date', '-id')

        hold_by_inv = {}
        for row in hold_settlements:
            inv_key = str(row.inv_no or '').strip()
            if not inv_key:
                continue
            if inv_key not in hold_by_inv:
                hold_by_inv[inv_key] = {
                    'settlement_id': row.id,
                    'inv_no': inv_key,
                    'bill_date': row.bill_date.isoformat() if row.bill_date else '',
                    'customer': row.customer or '',
                    'for_id': row.for_id or '',
                    'hold_sp': round(safe_float(row.used_sp or 0), 2),
                    'tsp': round(safe_float(row.tsp or row.used_sp or 0), 2),
                }
            else:
                hold_by_inv[inv_key]['hold_sp'] = round(
                    hold_by_inv[inv_key]['hold_sp'] + safe_float(row.used_sp or 0), 2
                )

        # Fallback: include any Sales rows still marked Hold without a BillwiseSPSettlement row
        hold_sales_qs = Sales.objects.filter(
            firm_id__iexact=firm_id,
            tsp_status='Hold',
        ).order_by('-bill_date', '-invoice', '-id')

        for s in hold_sales_qs:
            if s.invoice is None:
                continue
            inv_key = str(s.invoice).strip()
            if inv_key not in hold_by_inv:
                hold_by_inv[inv_key] = {
                    'settlement_id': None,
                    'inv_no': inv_key,
                    'bill_date': s.bill_date.isoformat() if s.bill_date else '',
                    'customer': s.customer or '',
                    'for_id': s.asclepius_id or '',
                    'hold_sp': round(safe_float(s.tsp or 0), 2),
                    'tsp': round(safe_float(s.tsp or 0), 2),
                }

        results = []
        for inv_key, info in hold_by_inv.items():
            inv_lookup = _parse_inv_lookup(inv_key)
            sales_rows = list(
                Sales.objects.filter(firm_id__iexact=firm_id, invoice=inv_lookup).order_by('id')
            ) if isinstance(inv_lookup, int) else []

            first_sale = sales_rows[0] if sales_rows else None
            items = []
            for sr in sales_rows:
                items.append({
                    'item_name': sr.item_name or '',
                    'item_group': sr.item_group or '',
                    'quantity': int(sr.quantity or 1),
                    'rate': safe_float(sr.rate or 0),
                    'sp': safe_float(sr.sp or 0),
                    'total': safe_float(sr.total or 0),
                })

            results.append({
                'settlement_id': info['settlement_id'],
                'inv_no': inv_key,
                'bill_date': (
                    first_sale.bill_date.isoformat()
                    if first_sale and first_sale.bill_date
                    else info['bill_date']
                ),
                'customer': (first_sale.customer if first_sale and first_sale.customer else info['customer']) or 'Walk-in Customer',
                'asclepius_id': (first_sale.asclepius_id if first_sale and first_sale.asclepius_id else info['for_id']) or '',
                'mobile': (first_sale.mobile if first_sale else '') or '',
                'payment_mode': (first_sale.payment_mode if first_sale else '') or '',
                'grand_total': int(round(safe_float(first_sale.bill_grand_total or first_sale.total or 0))) if first_sale else 0,
                'tsp': round(safe_float(first_sale.tsp or info['tsp'] or 0), 2) if first_sale else info['tsp'],
                'hold_sp': info['hold_sp'],
                'adjusted_sp': round(safe_float(getattr(first_sale, 'adjusted_sp', 0) or 0), 2) if first_sale else 0.0,
                'tsp_status': (first_sale.tsp_status if first_sale else 'Hold') or 'Hold',
                'items': items,
            })

        results.sort(
            key=lambda x: (x['bill_date'] or '', int(x['inv_no']) if str(x['inv_no']).isdigit() else 0),
            reverse=True,
        )
        return JsonResponse({'status': 'success', 'data': results})

    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)}, status=500)


@csrf_exempt
def submit_unhold_sale(request):
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'Invalid request method'}, status=405)

    try:
        firm_id = _resolve_firm_id(request)
        data = json.loads(request.body)
        inv_no = str(data.get('inv_no') or '').strip()
        customer_actions = data.get('customerActions') or []

        if not inv_no:
            return JsonResponse({'status': 'error', 'message': 'Invoice Number zaroori hai!'}, status=400)
        if not customer_actions:
            return JsonResponse({'status': 'error', 'message': 'Kam se kam ek SP action add karna zaroori hai!'}, status=400)

        raw_unhold_date = str(data.get('unhold_date') or '').strip()
        unhold_date = parse_date(raw_unhold_date) if raw_unhold_date else None
        if not unhold_date:
            unhold_date = datetime.now(ZoneInfo('Asia/Kolkata')).date()
        unhold_remark = f"Unhold on {unhold_date.strftime('%d-%m-%Y')}"

        inv_lookup = _parse_inv_lookup(inv_no)

        with transaction.atomic():
            hold_rows = BillwiseSPSettlement.objects.filter(
                firm_id__iexact=firm_id,
                inv_no=inv_no,
                status='Hold',
            )
            sales_qs = (
                Sales.objects.filter(firm_id__iexact=firm_id, invoice=inv_lookup)
                if isinstance(inv_lookup, int)
                else Sales.objects.none()
            )
            first_sale = sales_qs.first()

            is_sale_hold = bool(first_sale and (first_sale.tsp_status or '').strip() in ['Hold', 'Adj+Hold'])
            if not hold_rows.exists() and not is_sale_hold:
                return JsonResponse(
                    {'status': 'error', 'message': f'Invoice #{inv_no} Hold state me nahi hai ya pehle hi unhold ho chuka hai!'},
                    status=404,
                )

            if hold_rows.exists():
                hold_sp = round(sum(safe_float(r.used_sp or 0) for r in hold_rows), 2)
                first_hold = hold_rows.first()
                bill_tsp = round(safe_float(first_sale.tsp if first_sale and first_sale.tsp else first_hold.tsp or hold_sp), 2)
                cust_name = (first_sale.customer if first_sale and first_sale.customer else first_hold.customer) or ''
                bill_date_val = (first_sale.bill_date if first_sale and first_sale.bill_date else first_hold.bill_date)
            else:
                hold_sp = round(safe_float(first_sale.tsp or 0), 2)
                bill_tsp = hold_sp
                cust_name = first_sale.customer or ''
                bill_date_val = first_sale.bill_date

            total_action_sp = round(sum(safe_float(a.get('useSP', 0)) for a in customer_actions), 2)
            if total_action_sp <= 0 or abs(total_action_sp - hold_sp) > 0.01:
                return JsonResponse(
                    {'status': 'error', 'message': f'Total Use SP ({total_action_sp:.2f}) Hold SP ({hold_sp:.2f}) ke barabar hona chahiye!'},
                    status=400,
                )

            # Replace Hold row(s) with Pending row(s) for Adjust-SP page
            hold_rows.delete()
            created_ids = []
            for action in customer_actions:
                used_in_str = format_action_used_in(action)
                used_sp_val = round(safe_float(action.get('useSP', 0)), 2)
                extra_remark = str(action.get('remarks') or '').strip()
                final_remark = f"{extra_remark} | {unhold_remark}" if extra_remark else unhold_remark

                created_row = BillwiseSPSettlement.objects.create(
                    inv_no=inv_no,
                    tsp=bill_tsp,
                    customer=cust_name,
                    for_id=action.get('forId') or '',
                    for_name=action.get('forName', '') or '',
                    used_in=used_in_str,
                    used_sp=used_sp_val,
                    status='Pending',
                    remarks=final_remark,
                    bill_date=bill_date_val,
                    firm_id=firm_id,
                )
                created_ids.append(created_row.id)

            # Update ONLY SP metadata on Sales without modifying items, amounts, or payment fields
            if sales_qs.exists():
                sp_meta = _build_sale_sp_metadata(customer_actions)
                had_partial_adj = (
                    (first_sale.tsp_status or '').strip() == 'Adj+Hold'
                    or safe_float(getattr(first_sale, 'adjusted_sp', 0) or 0) > 0
                )
                sales_qs.update(
                    tsp_status='Partial Adjusted' if had_partial_adj else 'Earned',
                    repurchase=sp_meta['repurchase'],
                    activation=sp_meta['activation'],
                    for_ids=sp_meta['for_ids'],
                    for_name=sp_meta['for_name'],
                )

        return JsonResponse({
            'status': 'success',
            'message': f'Invoice #{inv_no} successfully unhold kar diya gaya ({unhold_remark})!',
            'created_ids': created_ids,
            'remarks': unhold_remark,
        })

    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)}, status=500)
