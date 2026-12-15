from django.db import migrations, models
from django.db.models import F, Q


class Migration(migrations.Migration):
    dependencies = [('shop', '0003_reserve_pending_orders')]

    operations = [
        migrations.AlterField('product', 'stock', models.PositiveBigIntegerField('W1 · Наличие')),
        migrations.AlterField('product', 'reserved', models.PositiveBigIntegerField('W1 · Резерв', default=0, editable=False)),
        migrations.AddField('product', 'stock_w2', models.PositiveBigIntegerField('W2 · Наличие', default=0)),
        migrations.AddField('product', 'reserved_w2', models.PositiveBigIntegerField('W2 · Резерв', default=0, editable=False)),
        migrations.AddConstraint('product', models.CheckConstraint(
            condition=Q(reserved_w2__lte=F('stock_w2')), name='product_w2_reserve_within_stock',
        )),
        migrations.AddField('orderline', 'quantity_w2', models.PositiveIntegerField('Резервировано на W2', default=0)),
        migrations.AddField('orderline', 'shipped_w2', models.PositiveIntegerField('Отгружено с W2', default=0)),
        migrations.AddField('orderline', 'returned_w2', models.PositiveIntegerField('Возвращено на W2', default=0)),
        migrations.AddConstraint('orderline', models.CheckConstraint(condition=Q(
            quantity_w2__lte=F('quantity'), shipped_w2__lte=F('quantity_w2'), returned_w2__lte=F('shipped_w2'),
            shipped__lte=F('quantity') - F('quantity_w2') + F('shipped_w2'),
            returned__lte=F('shipped') - F('shipped_w2') + F('returned_w2'),
        ) & Q(shipped_w2__lte=F('shipped'), returned_w2__lte=F('returned')), name='order_line_warehouse_bounds')),
        migrations.AlterField('order', 'state', models.CharField(
            'Состояние', max_length=20, default='pending_payment', choices=[
                ('pending_payment', 'Ожидает оплаты'), ('confirming_payment', 'Ожидает подтверждения'),
                ('paid', 'Оплачен'), ('payment_failed', 'Ошибка оплаты'), ('cancelled', 'Отменён'),
            ],
        )),
        migrations.RemoveConstraint('order', 'order_payment_consistent'),
        migrations.AddConstraint('order', models.CheckConstraint(
            condition=(Q(state__in=['pending_payment', 'confirming_payment'], failure='', paid_amount=0)
                       | Q(state='paid', failure='', paid_amount=F('total'))
                       | Q(state='payment_failed', failure__in=['provider_decline', 'insufficient_stock'], paid_amount=0)
                       | Q(state='cancelled', failure__in=['', 'migration_shortage'], paid_amount=0)),
            name='order_payment_consistent',
        )),
        migrations.AddField('paymentevent', 'queued', models.BooleanField(default=False, db_index=True)),
        migrations.AddConstraint('paymentevent', models.UniqueConstraint(
            fields=['order'], condition=Q(queued=True), name='one_queued_payment',
        )),
        migrations.CreateModel('PaymentControl', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('paused', models.BooleanField(default=False)),
        ]),
    ]
