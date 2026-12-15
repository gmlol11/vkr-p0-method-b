import uuid
from decimal import Decimal

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower


def normalize_email(email):
    return email.strip().lower()


class UserManager(BaseUserManager):
    use_in_migrations = True

    def get_by_natural_key(self, username):
        return super().get_by_natural_key(normalize_email(username))

    def create_user(self, email, password=None, **extra_fields):
        user = self.model(email=normalize_email(email), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.update(is_staff=True, is_superuser=True)
        return self.create_user(email, password, **extra_fields)


class User(AbstractUser):
    username = None
    email = models.EmailField('email', unique=True)
    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = []
    objects = UserManager()

    class Meta:
        constraints = [models.UniqueConstraint(Lower('email'), name='user_email_case_insensitive')]


class Product(models.Model):
    sku = models.CharField('Код товара', max_length=40, unique=True, validators=[
        RegexValidator(r'\A[a-zA-Z0-9_-]+\Z', 'Используйте латинские буквы, цифры, дефис или подчёркивание.'),
    ])
    name = models.CharField('Название', max_length=200)
    description = models.TextField('Описание')
    image = models.ImageField('Изображение', upload_to='products/')
    price = models.DecimalField('Цена, ₽', max_digits=12, decimal_places=2,
                                validators=[MinValueValidator(Decimal('0.01'))])
    stock = models.PositiveBigIntegerField('Физическое наличие (H)')
    reserved = models.PositiveBigIntegerField('Резерв (R)', default=0, editable=False)

    class Meta:
        ordering = ['sku']
        verbose_name = 'товар'
        verbose_name_plural = 'товары'
        constraints = [
            models.CheckConstraint(condition=Q(price__gt=0), name='product_price_positive'),
            models.CheckConstraint(condition=Q(reserved__lte=F('stock')), name='product_reserve_within_stock'),
        ]

    @property
    def available(self):
        return self.stock - self.reserved

    def __str__(self):
        return f'{self.sku} · {self.name}'


class Order(models.Model):
    class State(models.TextChoices):
        PENDING = 'pending_payment', 'Ожидает оплаты'
        PAID = 'paid', 'Оплачен'
        FAILED = 'payment_failed', 'Ошибка оплаты'
        CANCELLED = 'cancelled', 'Отменён'

    class Failure(models.TextChoices):
        DECLINE = 'provider_decline', 'Учебный провайдер отклонил платёж'
        STOCK = 'insufficient_stock', 'Недостаточно товара на складе'
        MIGRATION = 'migration_shortage', 'Не хватило товара при переходе'

    number = models.UUIDField('Номер', default=uuid.uuid4, unique=True, editable=False)
    checkout_key = models.UUIDField(unique=True, editable=False)
    owner = models.ForeignKey(User, verbose_name='Покупатель', on_delete=models.PROTECT)
    created_at = models.DateTimeField('Создан', auto_now_add=True)
    recipient = models.CharField('Имя получателя', max_length=100)
    phone = models.CharField('Телефон', max_length=16)
    address = models.CharField('Адрес', max_length=500)
    total = models.DecimalField('Сумма заказа, ₽', max_digits=27, decimal_places=2)
    paid_amount = models.DecimalField('Подтверждено, ₽', max_digits=27, decimal_places=2, default=Decimal('0.00'))
    state = models.CharField('Состояние', max_length=20, choices=State, default=State.PENDING)
    failure = models.CharField('Причина отказа', max_length=20, choices=Failure, blank=True, default='')

    class Meta:
        ordering = ['-id']
        verbose_name = 'заказ'
        verbose_name_plural = 'заказы'
        constraints = [
            models.CheckConstraint(condition=Q(total__gt=0), name='order_total_positive'),
            models.CheckConstraint(
                condition=(Q(state='pending_payment', failure='', paid_amount=0)
                           | Q(state='paid', failure='', paid_amount=F('total'))
                           | Q(state='payment_failed', failure__in=['provider_decline', 'insufficient_stock'], paid_amount=0)
                           | Q(state='cancelled', failure__in=['', 'migration_shortage'], paid_amount=0)),
                name='order_payment_consistent',
            ),
        ]

    def __str__(self):
        return str(self.number)

    @property
    def fulfillment(self):
        lines = list(self.lines.all())
        if not any(line.shipped for line in lines):
            return 'Не отгружен'
        if all(line.shipped == line.quantity for line in lines):
            return 'Отгружен'
        return 'Частично отгружен'

    @property
    def refunded_amount(self):
        return sum((line.unit_price * line.returned for line in self.lines.all()), Decimal('0.00'))

    @property
    def net_paid(self):
        return self.paid_amount - self.refunded_amount


class OrderLine(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='lines')
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    sku = models.CharField('Код товара', max_length=40)
    name = models.CharField('Название', max_length=200)
    unit_price = models.DecimalField('Цена за единицу, ₽', max_digits=12, decimal_places=2)
    quantity = models.PositiveIntegerField('Количество')
    shipped = models.PositiveIntegerField('Отгружено', default=0)
    returned = models.PositiveIntegerField('Возвращено', default=0)

    class Meta:
        ordering = ['id']
        verbose_name = 'позиция'
        verbose_name_plural = 'позиции'
        constraints = [
            models.UniqueConstraint(fields=['order', 'product'], name='one_line_per_product'),
            models.CheckConstraint(condition=Q(unit_price__gt=0, quantity__gt=0), name='order_line_values_positive'),
            models.CheckConstraint(condition=Q(returned__lte=F('shipped'), shipped__lte=F('quantity')),
                                   name='order_line_fulfillment_bounds'),
        ]

    @property
    def subtotal(self):
        return self.unit_price * self.quantity

    def __str__(self):
        return self.name


class PaymentEvent(models.Model):
    class Outcome(models.TextChoices):
        SUCCESS = 'success', 'Успех'
        DECLINE = 'decline', 'Отказ'

    id = models.CharField('ID уведомления', max_length=80, primary_key=True)
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='payment_events')
    outcome = models.CharField('Исход', max_length=7, choices=Outcome)

    class Meta:
        ordering = ['id']
