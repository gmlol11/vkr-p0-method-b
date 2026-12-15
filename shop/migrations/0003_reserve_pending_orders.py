from django.db import migrations


def reserve_pending_orders(apps, schema_editor):
    database = schema_editor.connection.alias
    Order = apps.get_model('shop', 'Order')
    Product = apps.get_model('shop', 'Product')
    products = Product.objects.using(database).in_bulk()
    pending = (Order.objects.using(database).filter(state='pending_payment')
               .order_by('created_at', 'pk').prefetch_related('lines'))
    for order in pending.iterator(chunk_size=200):
        lines = list(order.lines.all())
        if not lines or any(products[line.product_id].stock - products[line.product_id].reserved < line.quantity
                            for line in lines):
            order.state = 'cancelled'
            order.failure = 'migration_shortage'
            order.save(using=database, update_fields=['state', 'failure'])
            continue
        for line in lines:
            products[line.product_id].reserved += line.quantity
    Product.objects.using(database).bulk_update(
        [product for product in products.values() if product.reserved], ['reserved'], batch_size=500,
    )


class Migration(migrations.Migration):
    dependencies = [('shop', '0002_reservation_fulfillment')]
    operations = [migrations.RunPython(reserve_pending_orders)]
