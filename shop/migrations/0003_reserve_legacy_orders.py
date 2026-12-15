from django.db import migrations


def reserve_legacy_orders(apps, schema_editor):
    database = schema_editor.connection.alias
    orders = apps.get_model('shop', 'Order').objects.using(database)
    lines = apps.get_model('shop', 'OrderLine').objects.using(database)
    products = apps.get_model('shop', 'Product').objects.using(database)

    pending = orders.filter(status='pending_payment').order_by('created', 'pk').values_list('pk', flat=True)
    for order_id in pending.iterator():
        quantities = dict(lines.filter(order_id=order_id).values_list('product_id', 'quantity'))
        items = list(products.filter(pk__in=quantities).order_by('pk').select_for_update())
        if len(items) != len(quantities) or any(item.stock - item.reserved < quantities[item.pk] for item in items):
            orders.filter(pk=order_id).update(status='cancelled', cancellation_reason='migration_stock')
        else:
            for item in items:
                item.reserved += quantities[item.pk]
            products.bulk_update(items, ['reserved'])


class Migration(migrations.Migration):
    dependencies = [('shop', '0002_p1_schema')]
    operations = [migrations.RunPython(reserve_legacy_orders)]
