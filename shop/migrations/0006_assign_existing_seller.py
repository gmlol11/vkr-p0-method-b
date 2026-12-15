from decimal import Decimal

from django.db import migrations


def assign_existing_seller(apps, schema_editor):
    database = schema_editor.connection.alias
    seller = apps.get_model('shop', 'Seller').objects.using(database).create(
        code='V1', name='Бумага', commission_rate=Decimal('10.00'),
    )
    apps.get_model('shop', 'Product').objects.using(database).update(seller_id=seller.pk)
    orders = apps.get_model('shop', 'Order').objects.using(database).order_by('pk').values_list('pk', flat=True)
    parts = apps.get_model('shop', 'OrderPart').objects.using(database)
    lines = apps.get_model('shop', 'OrderLine').objects.using(database)
    for order_id in orders.iterator(chunk_size=500):
        part = parts.create(order_id=order_id, seller_id=seller.pk, seller_name=seller.name,
                            commission_rate=seller.commission_rate)
        lines.filter(order_id=order_id).update(part_id=part.pk)


class Migration(migrations.Migration):
    dependencies = [('shop', '0005_seller_parts')]
    operations = [migrations.RunPython(assign_existing_seller)]
