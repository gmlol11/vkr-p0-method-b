from decimal import Decimal

from django.db import migrations


def assign_legacy_seller(apps, schema_editor):
    alias = schema_editor.connection.alias
    sellers = apps.get_model('shop', 'Seller').objects.using(alias)
    products = apps.get_model('shop', 'Product').objects.using(alias)
    orders = apps.get_model('shop', 'Order').objects.using(alias)
    parts = apps.get_model('shop', 'OrderPart').objects.using(alias)
    lines = apps.get_model('shop', 'OrderLine').objects.using(alias)
    seller = sellers.create(code='V1', name='Бумага', rate=Decimal('10.00'))
    products.update(seller_id=seller.pk)
    for order_id in orders.order_by('pk').values_list('pk', flat=True).iterator():
        part = parts.create(order_id=order_id, seller_id=seller.pk, seller_name=seller.name, rate=seller.rate)
        lines.filter(order_id=order_id).update(part_id=part.pk)


class Migration(migrations.Migration):
    dependencies = [('shop', '0005_p3_sellers')]
    operations = [migrations.RunPython(assign_legacy_seller)]
