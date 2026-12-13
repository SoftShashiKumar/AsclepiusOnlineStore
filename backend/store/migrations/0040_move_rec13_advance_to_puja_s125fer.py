from decimal import Decimal
from django.db import migrations
from django.db.models import Q


def move_rec13_to_s125fer(apps, schema_editor):
    Customers = apps.get_model('store', 'Customers')
    ReceiptVoucher = apps.get_model('store', 'ReceiptVoucher')
    Sales = apps.get_model('store', 'Sales')

    from_cust = Customers.objects.filter(id=66, firm_id__iexact='SHREE').first()
    to_cust = Customers.objects.filter(id=92, firm_id__iexact='SHREE').first()
    rec = ReceiptVoucher.objects.filter(r_id=13, firm_id__iexact='SHREE').first()

    if not from_cust or not to_cust or not rec:
        return

    if rec.customer_id != from_cust.id:
        return
    if str(from_cust.referance or '').strip().lower() != '3664':
        return
    if str(to_cust.referance or '').strip().lower() != 's125fer':
        return

    rec.customer_id = to_cust.id
    rec.customer_name = to_cust.cname or rec.customer_name
    rec.save(update_fields=['customer_id', 'customer_name'])

    buy_sp = Decimal(str(rec.buy_sp or 0))
    if (rec.paid_against or '').strip() == 'Advanced' and buy_sp > 0:
        from_adv = Decimal(str(from_cust.advanced_sp or 0))
        from_cust.advanced_sp = max(Decimal('0.00'), from_adv - buy_sp)
        from_cust.save(update_fields=['advanced_sp'])

        adv_receipts = ReceiptVoucher.objects.filter(
            customer_id=to_cust.id,
            firm_id__iexact='SHREE',
            paid_against='Advanced',
        )
        total_adv_sp = sum((Decimal(str(r.buy_sp or 0)) for r in adv_receipts), Decimal('0.00'))

        adj_sales = Sales.objects.filter(
            firm_id__iexact='SHREE',
            asclepius_id__iexact=str(to_cust.referance).strip(),
        ).filter(
            Q(tsp_status='Adjusted') | Q(payment_mode='Adjust')
        ).order_by('bill_date', 'invoice', 'id')

        seen_inv = set()
        total_adj_sp = Decimal('0.00')
        for s in adj_sales:
            inv_key = s.invoice if s.invoice else f"order_{s.sales_order_id or s.id}"
            if inv_key not in seen_inv:
                seen_inv.add(inv_key)
                total_adj_sp += Decimal(str(s.tsp or 0))

        to_cust.advanced_sp = max(Decimal('0.00'), total_adv_sp - total_adj_sp)
        to_cust.save(update_fields=['advanced_sp'])


class Migration(migrations.Migration):

    dependencies = [
        ('store', '0039_billwisespsettlement_updated_date'),
    ]

    operations = [
        migrations.RunPython(move_rec13_to_s125fer, reverse_code=migrations.RunPython.noop),
    ]
