import uuid

import django.contrib.auth.validators
import django.core.validators
import django.db.models.deletion
import django.db.models.functions.text
import django.utils.timezone
from django.db import migrations, models

import shop.models


class Migration(migrations.Migration):
    initial = True
    dependencies = [('auth', '0012_alter_user_first_name_max_length')]
    operations = [
        migrations.CreateModel(
            name='Account',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('password', models.CharField(max_length=128, verbose_name='password')),
                ('last_login', models.DateTimeField(blank=True, null=True, verbose_name='last login')),
                ('is_superuser', models.BooleanField(default=False, help_text='Designates that this user has all permissions without explicitly assigning them.', verbose_name='superuser status')),
                ('first_name', models.CharField(blank=True, max_length=150, verbose_name='first name')),
                ('last_name', models.CharField(blank=True, max_length=150, verbose_name='last name')),
                ('is_staff', models.BooleanField(default=False, help_text='Designates whether the user can log into this admin site.', verbose_name='staff status')),
                ('is_active', models.BooleanField(default=True, help_text='Designates whether this user should be treated as active. Unselect this instead of deleting accounts.', verbose_name='active')),
                ('date_joined', models.DateTimeField(default=django.utils.timezone.now, verbose_name='date joined')),
                ('email', models.EmailField(max_length=254, unique=True, verbose_name='email')),
                ('groups', models.ManyToManyField(blank=True, help_text='The groups this user belongs to. A user will get all permissions granted to each of their groups.', related_name='user_set', related_query_name='user', to='auth.group', verbose_name='groups')),
                ('user_permissions', models.ManyToManyField(blank=True, help_text='Specific permissions for this user.', related_name='user_set', related_query_name='user', to='auth.permission', verbose_name='user permissions')),
            ],
            options={'constraints': [models.UniqueConstraint(django.db.models.functions.text.Lower('email'), name='account_email_ci_unique')]},
            managers=[('objects', shop.models.AccountManager())],
        ),
        migrations.CreateModel(
            name='Product',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('sku', models.SlugField(max_length=50, unique=True, verbose_name='код')),
                ('name', models.CharField(max_length=200, verbose_name='название')),
                ('description', models.TextField(verbose_name='описание')),
                ('image', models.ImageField(blank=True, upload_to='products/', verbose_name='загруженное изображение')),
                ('fixture_image', models.CharField(blank=True, editable=False, max_length=100)),
                ('unit_price_minor', models.PositiveBigIntegerField(validators=[django.core.validators.MinValueValidator(1)], verbose_name='цена в копейках')),
                ('stock', models.PositiveIntegerField(verbose_name='остаток')),
            ],
            options={'ordering': ['sku'], 'verbose_name': 'товар', 'verbose_name_plural': 'товары',
                     'constraints': [models.CheckConstraint(condition=models.Q(unit_price_minor__gt=0), name='product_price_positive')]},
        ),
        migrations.CreateModel(
            name='Order',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('number', models.UUIDField(default=uuid.uuid4, editable=False, unique=True, verbose_name='номер')),
                ('recipient', models.CharField(max_length=100, verbose_name='получатель')),
                ('phone', models.CharField(max_length=16, verbose_name='телефон')),
                ('address', models.CharField(max_length=500, verbose_name='адрес')),
                ('total_minor', models.DecimalField(decimal_places=0, max_digits=30, verbose_name='итог в копейках')),
                ('confirmed_minor', models.DecimalField(decimal_places=0, default=0, max_digits=30, verbose_name='оплачено в копейках')),
                ('status', models.CharField(choices=[('pending_payment', 'Ожидает оплаты'), ('paid', 'Оплачен'), ('payment_failed', 'Ошибка оплаты')], default='pending_payment', max_length=20, verbose_name='состояние')),
                ('failure', models.CharField(blank=True, choices=[('provider_decline', 'Отказ учебного платёжного сервиса'), ('insufficient_stock', 'Недостаточно товара на складе')], default='', max_length=24, verbose_name='причина отказа')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='дата создания')),
                ('buyer', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='shop.account', verbose_name='покупатель')),
            ],
            options={
                'ordering': ['-created_at', '-pk'], 'verbose_name': 'заказ', 'verbose_name_plural': 'заказы',
                'constraints': [
                    models.CheckConstraint(condition=models.Q(total_minor__gt=0), name='order_total_positive'),
                    models.CheckConstraint(
                        condition=(
                            models.Q(status='pending_payment', confirmed_minor=0, failure='')
                            | models.Q(status='paid', confirmed_minor=models.F('total_minor'), failure='')
                            | models.Q(status='payment_failed', confirmed_minor=0,
                                       failure__in=['provider_decline', 'insufficient_stock'])
                        ),
                        name='order_payment_consistent',
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name='OrderLine',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('sku', models.CharField(max_length=50, verbose_name='код товара')),
                ('name', models.CharField(max_length=200, verbose_name='название товара')),
                ('unit_price_minor', models.PositiveBigIntegerField(verbose_name='цена в копейках')),
                ('quantity', models.PositiveIntegerField(verbose_name='количество')),
                ('order', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='lines', to='shop.order')),
                ('product', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='shop.product')),
            ],
            options={
                'ordering': ['sku'], 'verbose_name': 'позиция заказа', 'verbose_name_plural': 'позиции заказа',
                'constraints': [
                    models.UniqueConstraint(fields=('order', 'product'), name='order_product_unique'),
                    models.CheckConstraint(condition=models.Q(quantity__gt=0, unit_price_minor__gt=0), name='line_values_positive'),
                ],
            },
        ),
    ]
