from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('shop', '0006_assign_existing_seller')]
    operations = [
        migrations.AlterField('product', 'seller', models.ForeignKey('shop.seller', on_delete=models.PROTECT,
                                                                     verbose_name='Продавец')),
        migrations.AlterField('orderline', 'part', models.ForeignKey('shop.orderpart', on_delete=models.CASCADE,
                                                                     related_name='lines')),
    ]
