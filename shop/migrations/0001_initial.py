import decimal
import uuid

import django.contrib.auth.models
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
            name='User',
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
            options={'constraints': [models.UniqueConstraint(django.db.models.functions.text.Lower('email'), name='user_email_case_insensitive')]},
            managers=[('objects', shop.models.UserManager())],
        ),
        migrations.CreateModel(
            name='Product',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('sku', models.CharField(max_length=40, unique=True, validators=[django.core.validators.RegexValidator(r'\A[a-zA-Z0-9_-]+\Z', 'Используйте латинские буквы, цифры, дефис или подчёркивание.')], verbose_name='Код товара')),
                ('name', models.CharField(max_length=200, verbose_name='Название')),
                ('description', models.TextField(verbose_name='Описание')),
                ('image', models.ImageField(upload_to='products/', verbose_name='Изображение')),
                ('price', models.DecimalField(decimal_places=2, max_digits=12, validators=[django.core.validators.MinValueValidator(decimal.Decimal('0.01'))], verbose_name='Цена, ₽')),
                ('stock', models.PositiveIntegerField(verbose_name='Остаток')),
            ],
            options={'ordering': ['sku'], 'verbose_name': 'товар', 'verbose_name_plural': 'товары',
                     'constraints': [models.CheckConstraint(condition=models.Q(price__gt=0), name='product_price_positive')]},
        ),
        migrations.CreateModel(
            name='Order',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('number', models.UUIDField(default=uuid.uuid4, editable=False, unique=True, verbose_name='Номер')),
                ('checkout_key', models.UUIDField(editable=False, unique=True)),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='Создан')),
                ('recipient', models.CharField(max_length=100, verbose_name='Имя получателя')),
                ('phone', models.CharField(max_length=16, verbose_name='Телефон')),
                ('address', models.CharField(max_length=500, verbose_name='Адрес')),
                ('total', models.DecimalField(decimal_places=2, max_digits=27, verbose_name='Сумма заказа, ₽')),
                ('paid_amount', models.DecimalField(decimal_places=2, default=decimal.Decimal('0.00'), max_digits=27, verbose_name='Подтверждено, ₽')),
                ('state', models.CharField(choices=[('pending_payment', 'Ожидает оплаты'), ('paid', 'Оплачен'), ('payment_failed', 'Ошибка оплаты')], default='pending_payment', max_length=20, verbose_name='Состояние')),
                ('failure', models.CharField(blank=True, choices=[('provider_decline', 'Учебный провайдер отклонил платёж'), ('insufficient_stock', 'Недостаточно товара на складе')], default='', max_length=20, verbose_name='Причина отказа')),
                ('owner', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='shop.user', verbose_name='Покупатель')),
            ],
            options={'ordering': ['-id'], 'verbose_name': 'заказ', 'verbose_name_plural': 'заказы', 'constraints': [
                models.CheckConstraint(condition=models.Q(total__gt=0), name='order_total_positive'),
                models.CheckConstraint(condition=(models.Q(state='pending_payment', failure='', paid_amount=0)
                                                  | models.Q(state='paid', failure='', paid_amount=models.F('total'))
                                                  | models.Q(state='payment_failed', failure__in=['provider_decline', 'insufficient_stock'], paid_amount=0)),
                                       name='order_payment_consistent'),
            ]},
        ),
        migrations.CreateModel(
            name='OrderLine',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('sku', models.CharField(max_length=40, verbose_name='Код товара')),
                ('name', models.CharField(max_length=200, verbose_name='Название')),
                ('unit_price', models.DecimalField(decimal_places=2, max_digits=12, verbose_name='Цена за единицу, ₽')),
                ('quantity', models.PositiveIntegerField(verbose_name='Количество')),
                ('order', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='lines', to='shop.order')),
                ('product', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='shop.product')),
            ],
            options={'ordering': ['id'], 'verbose_name': 'позиция', 'verbose_name_plural': 'позиции', 'constraints': [
                models.UniqueConstraint(fields=('order', 'product'), name='one_line_per_product'),
                models.CheckConstraint(condition=models.Q(unit_price__gt=0, quantity__gt=0), name='order_line_values_positive'),
            ]},
        ),
    ]
