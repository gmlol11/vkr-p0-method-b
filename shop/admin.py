import re
from decimal import Decimal

from django import forms
from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html

from .forms import MAX_QUANTITY, WholeNumberField
from .models import Order, OrderLine, Product, Seller

admin.site.site_header = 'Бумага — управление магазином'


class ProductAdminForm(forms.ModelForm):
    stock = WholeNumberField(label='Физическое наличие W1', min_value=0, max_value=MAX_QUANTITY)
    stock_w2 = WholeNumberField(label='Физическое наличие W2', min_value=0, max_value=MAX_QUANTITY)

    class Meta:
        model = Product
        fields = '__all__'
        localized_fields = ['price']

    def clean_stock(self):
        stock = self.cleaned_data['stock']
        if stock < self.instance.reserved:
            raise forms.ValidationError(f'Наличие не может быть ниже действующего резерва ({self.instance.reserved}).')
        return stock

    def clean_stock_w2(self):
        stock = self.cleaned_data['stock_w2']
        if stock < self.instance.reserved_w2:
            raise forms.ValidationError(f'Наличие W2 не может быть ниже действующего резерва ({self.instance.reserved_w2}).')
        return stock


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    form = ProductAdminForm
    fields = ('sku', 'seller', 'name', 'description', 'image', 'price',
              ('stock', 'reserve_w1', 'available_w1'), ('stock_w2', 'reserved_w2', 'available_w2'))
    list_display = ('sku', 'name', 'seller', 'price', 'stock', 'reserve_w1', 'available_w1', 'stock_w2', 'reserved_w2', 'available_w2')
    list_select_related = ('seller',)
    search_fields = ('sku', 'name')

    def get_readonly_fields(self, request, obj=None):
        fields = ('reserve_w1', 'available_w1', 'reserved_w2', 'available_w2')
        return ('sku', *fields) if obj else fields

    def get_queryset(self, request):
        products = super().get_queryset(request)
        if request.method == 'POST' and request.resolver_match.url_name == 'shop_product_change':
            products = products.select_for_update()
        return products

    @admin.display(description='Резерв W1')
    def reserve_w1(self, obj):
        return obj.reserved if obj else 0

    @admin.display(description='Доступно W1')
    def available_w1(self, obj):
        return obj.available_w1 if obj and obj.stock is not None else 0

    @admin.display(description='Доступно W2')
    def available_w2(self, obj):
        return obj.available_w2 if obj else 0

    def has_delete_permission(self, request, obj=None):
        return False


class CommissionCapField(forms.DecimalField):
    def to_python(self, value):
        if isinstance(value, str):
            value = value.strip()
            if value and not re.fullmatch(r'[0-9]+(?:[.,][0-9]+)?', value):
                raise forms.ValidationError('Введите сумму в рублях без разделителей тысяч.')
            value = value.replace(',', '.')
        return super().to_python(value)


class SellerAdminForm(forms.ModelForm):
    rate = forms.DecimalField(label='Ставка комиссии, %', min_value=Decimal('0'), max_value=Decimal('100'),
                              max_digits=5, decimal_places=2, localize=True)

    class Meta:
        model = Seller
        fields = ('rate', 'commission_cap')
        field_classes = {'commission_cap': CommissionCapField}
        localized_fields = ('commission_cap',)
        help_texts = {'commission_cap': 'От 0,00 до 999 999,99 ₽, не более двух знаков после запятой. '
                                        'Пустое поле — без предела. Изменение действует только на новые заказы.'}


@admin.register(Seller)
class SellerAdmin(admin.ModelAdmin):
    form = SellerAdminForm
    fields = ('code', 'name', 'rate', 'commission_cap')
    readonly_fields = ('code', 'name')
    list_display = ('code', 'name', 'rate')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class OrderLines(admin.TabularInline):
    model = OrderLine
    fields = readonly_fields = ('sku', 'name', 'price', 'quantity', 'shipped', 'returned', 'subtotal')
    extra = 0
    can_delete = False
    verbose_name_plural = 'Позиции заказа'

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_view_permission(self, request, obj=None):
        return request.user.has_perm('shop.view_order')


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('number', 'buyer', 'created', 'status', 'total')
    list_filter = ('status',)
    list_select_related = ('buyer',)
    fields = readonly_fields = (
        'number', 'buyer', 'created', 'recipient', 'phone', 'address',
        'status', 'failure', 'cancellation_reason', 'total', 'confirmed', 'storefront_link',
    )
    inlines = [OrderLines]

    @admin.display(description='Исполнение и учебный имитатор')
    def storefront_link(self, obj):
        return format_html('<a href="{}">Открыть заказ и доступные действия</a>', reverse('order', args=[obj.number]))

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
