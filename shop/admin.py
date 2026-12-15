from django import forms
from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html

from .forms import WholeNumberField
from .models import Order, OrderLine, Product

admin.site.site_header = 'Бумага — управление магазином'


class ProductAdminForm(forms.ModelForm):
    stock = WholeNumberField(label='Остаток', min_value=0, max_value=2_147_483_647)

    class Meta:
        model = Product
        fields = '__all__'
        localized_fields = ['price']


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    form = ProductAdminForm
    fields = ('sku', 'name', 'description', 'image', 'price', 'stock')
    list_display = ('sku', 'name', 'price', 'stock')
    search_fields = ('sku', 'name')

    def get_readonly_fields(self, request, obj=None):
        return ('sku',) if obj else ()

    def has_delete_permission(self, request, obj=None):
        return False


class OrderLines(admin.TabularInline):
    model = OrderLine
    fields = readonly_fields = ('sku', 'name', 'price', 'quantity', 'subtotal')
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
        'status', 'failure', 'total', 'confirmed', 'storefront_link',
    )
    inlines = [OrderLines]

    @admin.display(description='Страница заказа')
    def storefront_link(self, obj):
        return format_html('<a href="{}">Открыть заказ</a>', reverse('order', args=[obj.number]))

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
