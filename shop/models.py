import uuid

from django.contrib.auth.models import AbstractUser, UserManager
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models.functions import Lower
from django.templatetags.static import static

MAX_STOCK = 2_147_483_647


class AccountManager(UserManager):
    @classmethod
    def normalize_email(cls, email):
        return (email or '').strip().casefold()

    def get_by_natural_key(self, email):
        return self.get(email=self.normalize_email(email))

    def _create_account(self, email, password, **extra_fields):
        if not email:
            raise ValueError('Email обязателен')
        account = self.model(email=self.normalize_email(email), **extra_fields)
        account.set_password(password)
        account.save(using=self._db)
        return account

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', False)
        extra_fields.setdefault('is_superuser', False)
        return self._create_account(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        if not (extra_fields['is_staff'] and extra_fields['is_superuser']):
            raise ValueError('Администратору нужны is_staff и is_superuser')
        return self._create_account(email, password, **extra_fields)


class Account(AbstractUser):
    username = None
    email = models.EmailField('email', unique=True)
    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = []
    objects = AccountManager()

    class Meta:
        constraints = [models.UniqueConstraint(Lower('email'), name='account_email_ci_unique')]

    def save(self, *args, **kwargs):
        self.email = Account.objects.normalize_email(self.email)
        super().save(*args, **kwargs)


class Product(models.Model):
    sku = models.SlugField('код', unique=True, max_length=50)
    name = models.CharField('название', max_length=200)
    description = models.TextField('описание')
    image = models.ImageField('загруженное изображение', upload_to='products/', blank=True)
    fixture_image = models.CharField(max_length=100, blank=True, editable=False)
    unit_price_minor = models.PositiveBigIntegerField('цена в копейках', validators=[MinValueValidator(1)])
    stock = models.PositiveIntegerField('остаток')

    class Meta:
        ordering = ['sku']
        verbose_name = 'товар'
        verbose_name_plural = 'товары'
        constraints = [models.CheckConstraint(condition=models.Q(unit_price_minor__gt=0), name='product_price_positive')]

    @property
    def image_url(self):
        return self.image.url if self.image else static(self.fixture_image)

    def __str__(self):
        return f'{self.sku} · {self.name}'


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending_payment', 'Ожидает оплаты'
        PAID = 'paid', 'Оплачен'
        FAILED = 'payment_failed', 'Ошибка оплаты'

    class Failure(models.TextChoices):
        DECLINE = 'provider_decline', 'Отказ учебного платёжного сервиса'
        STOCK = 'insufficient_stock', 'Недостаточно товара на складе'

    number = models.UUIDField('номер', default=uuid.uuid4, unique=True, editable=False)
    buyer = models.ForeignKey(Account, on_delete=models.PROTECT, verbose_name='покупатель')
    recipient = models.CharField('получатель', max_length=100)
    phone = models.CharField('телефон', max_length=16)
    address = models.CharField('адрес', max_length=500)
    total_minor = models.DecimalField('итог в копейках', max_digits=30, decimal_places=0)
    confirmed_minor = models.DecimalField('оплачено в копейках', max_digits=30, decimal_places=0, default=0)
    status = models.CharField('состояние', max_length=20, choices=Status, default=Status.PENDING)
    failure = models.CharField('причина отказа', max_length=24, choices=Failure, blank=True, default='')
    created_at = models.DateTimeField('дата создания', auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']
        verbose_name = 'заказ'
        verbose_name_plural = 'заказы'
        constraints = [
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
        ]

    def __str__(self):
        return str(self.number)


class OrderLine(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='lines')
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    sku = models.CharField('код товара', max_length=50)
    name = models.CharField('название товара', max_length=200)
    unit_price_minor = models.PositiveBigIntegerField('цена в копейках')
    quantity = models.PositiveIntegerField('количество')

    class Meta:
        ordering = ['sku']
        verbose_name = 'позиция заказа'
        verbose_name_plural = 'позиции заказа'
        constraints = [
            models.UniqueConstraint(fields=['order', 'product'], name='order_product_unique'),
            models.CheckConstraint(condition=models.Q(quantity__gt=0, unit_price_minor__gt=0), name='line_values_positive'),
        ]

    @property
    def subtotal(self):
        return self.quantity * self.unit_price_minor
