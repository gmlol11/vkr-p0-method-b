import uuid
from decimal import Decimal

from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractUser
from django.core.validators import MinValueValidator
from django.db import models


def normalize_email(email):
    return email.strip().casefold()


class AccountManager(BaseUserManager):
    use_in_migrations = True

    def get_by_natural_key(self, email):
        return self.get(email=normalize_email(email))

    def create_user(self, email, password=None, **extra_fields):
        if not email or not normalize_email(email):
            raise ValueError('Email обязателен.')
        account = self.model(email=normalize_email(email), **extra_fields)
        account.set_password(password)
        account.save(using=self._db)
        return account

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        if not (extra_fields['is_staff'] and extra_fields['is_superuser']):
            raise ValueError('Администратору требуются права staff и superuser.')
        return self.create_user(email, password, **extra_fields)


class Account(AbstractUser):
    username = None
    email = models.EmailField('email', unique=True)
    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = []
    objects = AccountManager()

    def save(self, *args, **kwargs):
        self.email = normalize_email(self.email)
        super().save(*args, **kwargs)


class Product(models.Model):
    sku = models.SlugField('код', unique=True)
    name = models.CharField('название', max_length=200)
    description = models.TextField('описание')
    image = models.ImageField('изображение', upload_to='products/')
    price = models.DecimalField('цена, ₽', max_digits=12, decimal_places=2,
                                validators=[MinValueValidator(Decimal('0.01'))])
    stock = models.PositiveIntegerField('остаток')

    class Meta:
        verbose_name = 'товар'
        verbose_name_plural = 'товары'
        ordering = ['sku']
        constraints = [models.CheckConstraint(condition=models.Q(price__gt=0), name='product_price_positive')]

    def __str__(self):
        return f'{self.sku} — {self.name}'


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending_payment', 'Ожидает оплаты'
        PAID = 'paid', 'Оплачен'
        FAILED = 'payment_failed', 'Ошибка оплаты'

    class Failure(models.TextChoices):
        DECLINE = 'provider_decline', 'Учебный провайдер отклонил оплату'
        STOCK = 'insufficient_stock', 'Недостаточно товара на складе'

    number = models.UUIDField('номер', default=uuid.uuid4, unique=True, editable=False)
    buyer = models.ForeignKey(Account, models.PROTECT, verbose_name='покупатель')
    created = models.DateTimeField('дата', auto_now_add=True)
    recipient = models.CharField('получатель', max_length=100)
    phone = models.CharField('телефон', max_length=16)
    address = models.CharField('адрес', max_length=500)
    total = models.DecimalField('сумма, ₽', max_digits=30, decimal_places=2)
    confirmed = models.DecimalField('оплачено, ₽', max_digits=30, decimal_places=2, default=Decimal('0.00'))
    status = models.CharField('статус', max_length=20, choices=Status.choices, default=Status.PENDING)
    failure = models.CharField('причина', max_length=20, choices=Failure.choices, blank=True)

    class Meta:
        verbose_name = 'заказ'
        verbose_name_plural = 'заказы'
        ordering = ['-created', '-pk']

    def __str__(self):
        return str(self.number)


class OrderLine(models.Model):
    order = models.ForeignKey(Order, models.CASCADE, related_name='lines')
    product = models.ForeignKey(Product, models.PROTECT)
    sku = models.CharField('код', max_length=50)
    name = models.CharField('название', max_length=200)
    price = models.DecimalField('цена, ₽', max_digits=12, decimal_places=2)
    quantity = models.PositiveIntegerField('количество')

    @property
    def subtotal(self):
        return self.price * self.quantity

    class Meta:
        verbose_name = 'позиция'
        verbose_name_plural = 'позиции'
        ordering = ['sku']
        constraints = [
            models.UniqueConstraint(fields=['order', 'product'], name='unique_product_per_order'),
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name='line_quantity_positive'),
        ]

    def __str__(self):
        return self.name
