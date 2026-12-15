import uuid
from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    dependencies = [('shop', '0004_warehouses_and_queue')]

    operations = [
        migrations.CreateModel('Seller', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('code', models.CharField('Код продавца', max_length=24, unique=True)),
            ('name', models.CharField('Название продавца', max_length=120)),
            ('commission_rate', models.DecimalField('Комиссия, %', max_digits=5, decimal_places=2, validators=[
                MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('100.00')),
            ])),
            ('account', models.OneToOneField('shop.user', on_delete=models.PROTECT, related_name='seller_profile',
                                            null=True, blank=True)),
        ], options={
            'ordering': ['code'], 'verbose_name': 'продавец', 'verbose_name_plural': 'продавцы',
            'constraints': [models.CheckConstraint(condition=Q(commission_rate__gte=0, commission_rate__lte=100),
                                                   name='seller_rate_percent')],
        }),
        migrations.CreateModel('OrderPart', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('number', models.UUIDField(default=uuid.uuid4, unique=True, editable=False)),
            ('seller_name', models.CharField(max_length=120)),
            ('commission_rate', models.DecimalField(max_digits=5, decimal_places=2)),
            ('order', models.ForeignKey('shop.order', on_delete=models.CASCADE, related_name='parts')),
            ('seller', models.ForeignKey('shop.seller', on_delete=models.PROTECT)),
        ], options={'ordering': ['id'], 'constraints': [
            models.UniqueConstraint(fields=['order', 'seller'], name='one_part_per_seller'),
            models.CheckConstraint(condition=Q(commission_rate__gte=0, commission_rate__lte=100), name='part_rate_percent'),
        ]}),
        migrations.AddField('product', 'seller', models.ForeignKey('shop.seller', on_delete=models.PROTECT,
                                                                   verbose_name='Продавец', null=True)),
        migrations.AddField('orderline', 'part', models.ForeignKey('shop.orderpart', on_delete=models.CASCADE,
                                                                   related_name='lines', null=True)),
    ]
