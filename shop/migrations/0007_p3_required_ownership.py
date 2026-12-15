import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('shop', '0006_p3_legacy_seller')]
    operations = [
        migrations.AlterField('product', 'seller', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='shop.seller', verbose_name='продавец')),
        migrations.AlterField('orderline', 'part', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='lines', to='shop.orderpart')),
    ]
