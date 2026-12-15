import uuid
from decimal import Decimal

import django.core.validators
import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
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
                ('is_superuser', models.BooleanField(default=False, verbose_name='superuser status', help_text='Designates that this user has all permissions without explicitly assigning them.')),
                ('first_name', models.CharField(blank=True, max_length=150, verbose_name='first name')),
                ('last_name', models.CharField(blank=True, max_length=150, verbose_name='last name')),
                ('is_staff', models.BooleanField(default=False, verbose_name='staff status', help_text='Designates whether the user can log into this admin site.')),
                ('is_active', models.BooleanField(default=True, verbose_name='active', help_text='Designates whether this user should be treated as active. Unselect this instead of deleting accounts.')),
                ('date_joined', models.DateTimeField(default=django.utils.timezone.now, verbose_name='date joined')),
                ('email', models.EmailField(max_length=254, unique=True, verbose_name='email')),
                ('groups', models.ManyToManyField(blank=True, help_text='The groups this user belongs to. A user will get all permissions granted to each of their groups.', related_name='user_set', related_query_name='user', to='auth.group', verbose_name='groups')),
                ('user_permissions', models.ManyToManyField(blank=True, help_text='Specific permissions for this user.', related_name='user_set', related_query_name='user', to='auth.permission', verbose_name='user permissions')),
            ],
            options={'verbose_name': 'user', 'verbose_name_plural': 'users', 'abstract': False},
            managers=[('objects', shop.models.AccountManager())],
        ),
        migrations.CreateModel(
            name='Product',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('sku', models.SlugField(unique=True, verbose_name='код')),
                ('name', models.CharField(max_length=200, verbose_name='название')),
                ('description', models.TextField(verbose_name='описание')),
                ('image', models.ImageField(upload_to='products/', verbose_name='изображение')),
                ('price', models.DecimalField(decimal_places=2, max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal('0.01'))], verbose_name='цена, ₽')),
                ('stock', models.PositiveIntegerField(verbose_name='остаток')),
            ],
            options={'verbose_name': 'товар', 'verbose_name_plural': 'товары', 'ordering': ['sku'], 'constraints': [models.CheckConstraint(condition=models.Q(price__gt=0), name='product_price_positive')]},
        ),
        migrations.CreateModel(
            name='Order',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('number', models.UUIDField(default=uuid.uuid4, editable=False, unique=True, verbose_name='номер')),
                ('created', models.DateTimeField(auto_now_add=True, verbose_name='дата')),
                ('recipient', models.CharField(max_length=100, verbose_name='получатель')),
                ('phone', models.CharField(max_length=16, verbose_name='телефон')),
                ('address', models.CharField(max_length=500, verbose_name='адрес')),
                ('total', models.DecimalField(decimal_places=2, max_digits=30, verbose_name='сумма, ₽')),
                ('confirmed', models.DecimalField(decimal_places=2, default=Decimal('0.00'), max_digits=30, verbose_name='оплачено, ₽')),
                ('status', models.CharField(choices=[('pending_payment', 'Ожидает оплаты'), ('paid', 'Оплачен'), ('payment_failed', 'Ошибка оплаты')], default='pending_payment', max_length=20, verbose_name='статус')),
                ('failure', models.CharField(blank=True, choices=[('provider_decline', 'Учебный провайдер отклонил оплату'), ('insufficient_stock', 'Недостаточно товара на складе')], max_length=20, verbose_name='причина')),
                ('buyer', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL, verbose_name='покупатель')),
            ],
            options={'verbose_name': 'заказ', 'verbose_name_plural': 'заказы', 'ordering': ['-created', '-pk']},
        ),
        migrations.CreateModel(
            name='OrderLine',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('sku', models.CharField(max_length=50, verbose_name='код')),
                ('name', models.CharField(max_length=200, verbose_name='название')),
                ('price', models.DecimalField(decimal_places=2, max_digits=12, verbose_name='цена, ₽')),
                ('quantity', models.PositiveIntegerField(verbose_name='количество')),
                ('order', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='lines', to='shop.order')),
                ('product', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='shop.product')),
            ],
            options={'verbose_name': 'позиция', 'verbose_name_plural': 'позиции', 'ordering': ['sku'], 'constraints': [models.UniqueConstraint(fields=('order', 'product'), name='unique_product_per_order'), models.CheckConstraint(condition=models.Q(quantity__gt=0), name='line_quantity_positive')]},
        ),
    ]
