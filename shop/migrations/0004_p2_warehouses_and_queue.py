from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('shop', '0003_reserve_legacy_orders')]
    operations = [
        migrations.AlterField('product', 'stock', models.PositiveBigIntegerField(verbose_name='физическое наличие W1')),
        migrations.AddField('product', 'stock_w2', models.PositiveBigIntegerField(default=0, verbose_name='физическое наличие W2')),
        migrations.AddField('product', 'reserved_w2', models.PositiveBigIntegerField(default=0, editable=False, verbose_name='резерв W2')),
        migrations.AddConstraint('product', models.CheckConstraint(condition=models.Q(reserved_w2__lte=models.F('stock_w2')), name='reserve_within_stock_w2')),
        migrations.AddField('orderline', 'allocated_w2', models.PositiveIntegerField(default=0, editable=False, verbose_name='выделено W2')),
        migrations.AddField('orderline', 'shipped_w2', models.PositiveIntegerField(default=0, editable=False, verbose_name='отгружено W2')),
        migrations.AddField('orderline', 'returned_w2', models.PositiveIntegerField(default=0, editable=False, verbose_name='возвращено W2')),
        migrations.AddConstraint('orderline', models.CheckConstraint(condition=models.Q(
            allocated_w2__lte=models.F('quantity'), shipped_w2__lte=models.F('allocated_w2'),
            returned_w2__lte=models.F('shipped_w2'), shipped__gte=models.F('shipped_w2'),
            returned__gte=models.F('returned_w2'),
            shipped__lte=models.F('quantity') - models.F('allocated_w2') + models.F('shipped_w2'),
            returned__lte=models.F('shipped') - models.F('shipped_w2') + models.F('returned_w2'),
        ), name='line_warehouse_bounds')),
        migrations.AlterField('order', 'status', models.CharField(
            choices=[('pending_payment', 'Ожидает оплаты'), ('payment_processing', 'Ожидает подтверждения оплаты'), ('paid', 'Оплачен'), ('payment_failed', 'Ошибка оплаты'), ('cancelled', 'Отменён')],
            default='pending_payment', max_length=20, verbose_name='статус',
        )),
        migrations.AddField('paymentevent', 'processed', models.BooleanField(db_index=True, default=True)),
        migrations.CreateModel('PaymentControl', fields=[
            ('id', models.PositiveSmallIntegerField(default=1, editable=False, primary_key=True, serialize=False)),
            ('paused', models.BooleanField(default=False)),
        ]),
    ]
