import uuid
from decimal import Decimal

from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractUser
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from .settlements import calculate_settlement


MAX_COMMISSION_CAP = Decimal('999999.99')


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

    @property
    def is_seller(self):
        return hasattr(self, 'seller_profile')

    def save(self, *args, **kwargs):
        self.email = normalize_email(self.email)
        super().save(*args, **kwargs)


def commission_rate_field():
    return models.DecimalField('ставка комиссии, %', max_digits=5, decimal_places=2)


def commission_cap_field(*, editable=True):
    return models.DecimalField(
        'предел комиссии, ₽', max_digits=8, decimal_places=2, null=True, blank=True, editable=editable,
        validators=[MinValueValidator(0), MaxValueValidator(MAX_COMMISSION_CAP)],
    )


def commission_cap_bounds(name):
    return models.CheckConstraint(
        condition=models.Q(commission_cap__isnull=True) | models.Q(commission_cap__gte=0, commission_cap__lte=MAX_COMMISSION_CAP),
        name=name,
    )


class Seller(models.Model):
    code = models.SlugField('код', unique=True)
    name = models.CharField('название', max_length=200)
    rate = commission_rate_field()
    commission_cap = commission_cap_field()
    account = models.OneToOneField(Account, models.SET_NULL, null=True, blank=True, related_name='seller_profile')

    class Meta:
        verbose_name = 'продавец'
        verbose_name_plural = 'продавцы'
        ordering = ['code']
        constraints = [
            models.CheckConstraint(condition=models.Q(rate__gte=0, rate__lte=100), name='seller_rate_bounds'),
            commission_cap_bounds('seller_commission_cap_bounds'),
        ]

    def __str__(self):
        return f'{self.code} — {self.name}'


class Product(models.Model):
    sku = models.SlugField('код', unique=True)
    seller = models.ForeignKey(Seller, models.PROTECT, verbose_name='продавец')
    name = models.CharField('название', max_length=200)
    description = models.TextField('описание')
    image = models.ImageField('изображение', upload_to='products/')
    price = models.DecimalField('цена, ₽', max_digits=12, decimal_places=2,
                                validators=[MinValueValidator(Decimal('0.01'))])
    stock = models.PositiveBigIntegerField('физическое наличие W1')
    reserved = models.PositiveBigIntegerField('резерв', default=0, editable=False)
    stock_w2 = models.PositiveBigIntegerField('физическое наличие W2', default=0)
    reserved_w2 = models.PositiveBigIntegerField('резерв W2', default=0, editable=False)

    @property
    def available_w1(self):
        return self.stock - self.reserved

    @property
    def available_w2(self):
        return self.stock_w2 - self.reserved_w2

    @property
    def available_stock(self):
        return self.available_w1 + self.available_w2

    class Meta:
        verbose_name = 'товар'
        verbose_name_plural = 'товары'
        ordering = ['sku']
        constraints = [
            models.CheckConstraint(condition=models.Q(price__gt=0), name='product_price_positive'),
            models.CheckConstraint(condition=models.Q(reserved__lte=models.F('stock')), name='reserve_within_stock'),
            models.CheckConstraint(condition=models.Q(reserved_w2__lte=models.F('stock_w2')), name='reserve_within_stock_w2'),
        ]

    def __str__(self):
        return f'{self.sku} — {self.name}'


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending_payment', 'Ожидает оплаты'
        PROCESSING = 'payment_processing', 'Ожидает подтверждения оплаты'
        PAID = 'paid', 'Оплачен'
        FAILED = 'payment_failed', 'Ошибка оплаты'
        CANCELLED = 'cancelled', 'Отменён'

    class Failure(models.TextChoices):
        DECLINE = 'provider_decline', 'Учебный провайдер отклонил оплату'
        STOCK = 'insufficient_stock', 'Недостаточно товара на складе'

    class Cancellation(models.TextChoices):
        REQUESTED = 'requested', 'Отмена покупателем или сотрудником'
        MIGRATION_STOCK = 'migration_stock', 'Не хватило товара при переходе'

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
    cancellation_reason = models.CharField('причина отмены', max_length=20, choices=Cancellation.choices, blank=True)

    @property
    def fulfillment(self):
        lines = list(self.lines.all())
        if not any(line.shipped for line in lines):
            return 'Не отгружен'
        if all(line.shipped == line.quantity for line in lines):
            return 'Отгружен'
        return 'Частично отгружен'

    @property
    def refunded(self):
        return sum((line.price * line.returned for line in self.lines.all()), Decimal('0.00'))

    @property
    def net_paid(self):
        return self.confirmed - self.refunded

    class Meta:
        verbose_name = 'заказ'
        verbose_name_plural = 'заказы'
        ordering = ['-created', '-pk']

    def __str__(self):
        return str(self.number)


class OrderPart(models.Model):
    number = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    order = models.ForeignKey(Order, models.CASCADE, related_name='parts')
    seller = models.ForeignKey(Seller, models.PROTECT)
    seller_name = models.CharField(max_length=200)
    rate = commission_rate_field()
    commission_cap = commission_cap_field(editable=False)

    @property
    def settlement(self):
        return calculate_settlement(
            paid=self.order.status == Order.Status.PAID, rate=self.rate,
            commission_cap=self.commission_cap, lines=self.lines.all(),
        )

    class Meta:
        ordering = ['pk']
        constraints = [
            models.UniqueConstraint(fields=['order', 'seller'], name='unique_seller_per_order'),
            models.CheckConstraint(condition=models.Q(rate__gte=0, rate__lte=100), name='order_part_rate_bounds'),
            commission_cap_bounds('order_part_commission_cap_bounds'),
        ]


class OrderLine(models.Model):
    order = models.ForeignKey(Order, models.CASCADE, related_name='lines')
    part = models.ForeignKey(OrderPart, models.CASCADE, related_name='lines')
    product = models.ForeignKey(Product, models.PROTECT)
    sku = models.CharField('код', max_length=50)
    name = models.CharField('название', max_length=200)
    price = models.DecimalField('цена, ₽', max_digits=12, decimal_places=2)
    quantity = models.PositiveIntegerField('количество')
    shipped = models.PositiveIntegerField('отгружено', default=0, editable=False)
    returned = models.PositiveIntegerField('возвращено', default=0, editable=False)
    allocated_w2 = models.PositiveIntegerField('выделено W2', default=0, editable=False)
    shipped_w2 = models.PositiveIntegerField('отгружено W2', default=0, editable=False)
    returned_w2 = models.PositiveIntegerField('возвращено W2', default=0, editable=False)

    @property
    def allocated_w1(self):
        return self.quantity - self.allocated_w2

    @property
    def shipped_w1(self):
        return self.shipped - self.shipped_w2

    @property
    def returned_w1(self):
        return self.returned - self.returned_w2

    @property
    def subtotal(self):
        return self.price * self.quantity

    @property
    def remaining_to_ship(self):
        return self.quantity - self.shipped

    @property
    def remaining_to_return(self):
        return self.shipped - self.returned

    class Meta:
        verbose_name = 'позиция'
        verbose_name_plural = 'позиции'
        ordering = ['sku']
        constraints = [
            models.UniqueConstraint(fields=['order', 'product'], name='unique_product_per_order'),
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name='line_quantity_positive'),
            models.CheckConstraint(condition=models.Q(shipped__lte=models.F('quantity'), returned__lte=models.F('shipped')),
                                   name='line_fulfillment_bounds'),
            models.CheckConstraint(condition=models.Q(
                allocated_w2__lte=models.F('quantity'), shipped_w2__lte=models.F('allocated_w2'),
                returned_w2__lte=models.F('shipped_w2'), shipped__gte=models.F('shipped_w2'),
                returned__gte=models.F('returned_w2'),
                shipped__lte=models.F('quantity') - models.F('allocated_w2') + models.F('shipped_w2'),
                returned__lte=models.F('shipped') - models.F('shipped_w2') + models.F('returned_w2'),
            ), name='line_warehouse_bounds'),
        ]

    def __str__(self):
        return self.name


class PaymentEvent(models.Model):
    class Outcome(models.TextChoices):
        SUCCESS = 'success', 'Успех'
        DECLINE = 'decline', 'Отказ'

    id = models.UUIDField(primary_key=True, editable=False)
    order = models.ForeignKey(Order, models.CASCADE, related_name='payment_events')
    outcome = models.CharField(max_length=7, choices=Outcome.choices)
    applied = models.BooleanField()
    processed = models.BooleanField(default=True, db_index=True)


class PaymentControl(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    paused = models.BooleanField(default=False)
