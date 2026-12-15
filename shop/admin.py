from django import forms
from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html

from .forms import MAX_QUANTITY, WholeNumberField
from .models import Order, OrderLine, Product

admin.site.site_header = 'Бумага — управление магазином'


class ProductAdminForm(forms.ModelForm):
    stock = WholeNumberField(label='Физическое наличие', min_value=0, max_value=MAX_QUANTITY)

    class Meta:
        model = Product
        fields = '__all__'
        localized_fields = ['price']

    def clean_stock(self):
        stock = self.cleaned_data['stock']
        if stock < self.instance.reserved:
            raise forms.ValidationError(f'Наличие не может быть ниже действующего резерва ({self.instance.reserved}).')
        return stock


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    form = ProductAdminForm
    fields = ('sku', 'name', 'description', 'image', 'price', 'stock', 'reserved', 'available')
    list_display = ('sku', 'name', 'price', 'stock', 'reserved', 'available')
    search_fields = ('sku', 'name')

    def get_readonly_fields(self, request, obj=None):
        return ('sku', 'reserved', 'available') if obj else ('reserved', 'available')

    def get_queryset(self, request):
        products = super().get_queryset(request)
        if request.method == 'POST' and request.resolver_match.url_name == 'shop_product_change':
            products = products.select_for_update()
        return products

    @admin.display(description='Доступно к покупке')
    def available(self, obj):
        return obj.available_stock if obj else 0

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
