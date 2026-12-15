import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('shop', '0001_initial')]
    operations = [
        migrations.AlterField('product', 'stock', models.PositiveBigIntegerField(verbose_name='физическое наличие')),
        migrations.AddField('product', 'reserved', models.PositiveBigIntegerField(default=0, editable=False, verbose_name='резерв')),
        migrations.AddConstraint('product', models.CheckConstraint(condition=models.Q(reserved__lte=models.F('stock')), name='reserve_within_stock')),
        migrations.AlterField('order', 'status', models.CharField(
            choices=[('pending_payment', 'Ожидает оплаты'), ('paid', 'Оплачен'), ('payment_failed', 'Ошибка оплаты'), ('cancelled', 'Отменён')],
            default='pending_payment', max_length=20, verbose_name='статус',
        )),
        migrations.AddField('order', 'cancellation_reason', models.CharField(
            blank=True, choices=[('requested', 'Отмена покупателем или сотрудником'), ('migration_stock', 'Не хватило товара при переходе')],
            max_length=20, verbose_name='причина отмены',
        )),
        migrations.AddField('orderline', 'shipped', models.PositiveIntegerField(default=0, editable=False, verbose_name='отгружено')),
        migrations.AddField('orderline', 'returned', models.PositiveIntegerField(default=0, editable=False, verbose_name='возвращено')),
        migrations.AddConstraint('orderline', models.CheckConstraint(
            condition=models.Q(shipped__lte=models.F('quantity'), returned__lte=models.F('shipped')), name='line_fulfillment_bounds',
        )),
        migrations.CreateModel(
            name='PaymentEvent',
            fields=[
                ('id', models.UUIDField(editable=False, primary_key=True, serialize=False)),
                ('outcome', models.CharField(choices=[('success', 'Успех'), ('decline', 'Отказ')], max_length=7)),
                ('applied', models.BooleanField()),
                ('order', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='payment_events', to='shop.order')),
            ],
        ),
    ]
