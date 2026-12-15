import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('shop', '0004_p2_warehouses_and_queue')]
    operations = [
        migrations.CreateModel('Seller', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('code', models.SlugField(unique=True, verbose_name='код')),
            ('name', models.CharField(max_length=200, verbose_name='название')),
            ('rate', models.DecimalField(decimal_places=2, max_digits=5, verbose_name='ставка комиссии, %')),
            ('account', models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='seller_profile', to=settings.AUTH_USER_MODEL)),
        ], options={'verbose_name': 'продавец', 'verbose_name_plural': 'продавцы', 'ordering': ['code'],
                    'constraints': [models.CheckConstraint(condition=models.Q(rate__gte=0, rate__lte=100), name='seller_rate_bounds')]}),
        migrations.CreateModel('OrderPart', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('number', models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
            ('seller_name', models.CharField(max_length=200)),
            ('rate', models.DecimalField(decimal_places=2, max_digits=5, verbose_name='ставка комиссии, %')),
            ('order', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='parts', to='shop.order')),
            ('seller', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='shop.seller')),
        ], options={'ordering': ['pk'], 'constraints': [
            models.UniqueConstraint(fields=['order', 'seller'], name='unique_seller_per_order'),
            models.CheckConstraint(condition=models.Q(rate__gte=0, rate__lte=100), name='order_part_rate_bounds'),
        ]}),
        migrations.AddField('product', 'seller', models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, to='shop.seller', verbose_name='продавец')),
        migrations.AddField('orderline', 'part', models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE, related_name='lines', to='shop.orderpart')),
    ]
