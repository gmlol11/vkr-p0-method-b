from django.db import migrations, models
from django.db.models import F, Q


class Migration(migrations.Migration):
    dependencies = [('shop', '0001_initial')]

    operations = [
        migrations.AlterField('product', 'stock', models.PositiveBigIntegerField('Физическое наличие (H)')),
        migrations.AddField('product', 'reserved', models.PositiveBigIntegerField('Резерв (R)', default=0, editable=False)),
        migrations.AddConstraint('product', models.CheckConstraint(
            condition=Q(reserved__lte=F('stock')), name='product_reserve_within_stock',
        )),
        migrations.AddField('orderline', 'shipped', models.PositiveIntegerField('Отгружено', default=0)),
        migrations.AddField('orderline', 'returned', models.PositiveIntegerField('Возвращено', default=0)),
        migrations.AddConstraint('orderline', models.CheckConstraint(
            condition=Q(returned__lte=F('shipped'), shipped__lte=F('quantity')), name='order_line_fulfillment_bounds',
        )),
        migrations.RemoveConstraint('order', 'order_payment_consistent'),
        migrations.AlterField('order', 'state', models.CharField(
            'Состояние', max_length=20, default='pending_payment', choices=[
                ('pending_payment', 'Ожидает оплаты'), ('paid', 'Оплачен'),
                ('payment_failed', 'Ошибка оплаты'), ('cancelled', 'Отменён'),
            ],
        )),
        migrations.AlterField('order', 'failure', models.CharField(
            'Причина отказа', max_length=20, blank=True, default='', choices=[
                ('provider_decline', 'Учебный провайдер отклонил платёж'),
                ('insufficient_stock', 'Недостаточно товара на складе'),
                ('migration_shortage', 'Не хватило товара при переходе'),
            ],
        )),
        migrations.AddConstraint('order', models.CheckConstraint(
            condition=(Q(state='pending_payment', failure='', paid_amount=0)
                       | Q(state='paid', failure='', paid_amount=F('total'))
                       | Q(state='payment_failed', failure__in=['provider_decline', 'insufficient_stock'], paid_amount=0)
                       | Q(state='cancelled', failure__in=['', 'migration_shortage'], paid_amount=0)),
            name='order_payment_consistent',
        )),
        migrations.CreateModel(
            name='PaymentEvent',
            fields=[
                ('id', models.CharField('ID уведомления', max_length=80, primary_key=True, serialize=False)),
                ('outcome', models.CharField('Исход', max_length=7, choices=[('success', 'Успех'), ('decline', 'Отказ')])),
                ('order', models.ForeignKey('shop.order', on_delete=models.CASCADE, related_name='payment_events')),
            ],
            options={'ordering': ['id']},
        ),
    ]
