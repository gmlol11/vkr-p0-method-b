from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html

from .forms import ProductAdminForm, SellerAdminForm
from .models import Order, OrderLine, Product, Seller

admin.site.site_header = 'Линия · управление магазином'
admin.site.site_title = 'Линия · администрирование'
admin.site.index_title = 'Каталог и заказы'


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    form = ProductAdminForm
    list_display = ('sku', 'name', 'seller', 'price', 'stock', 'reserved', 'available_stock',
                    'stock_w2', 'reserved_w2', 'available_stock_w2')
    list_select_related = ('seller',)
    search_fields = ('sku', 'name')
    fields = ('sku', 'name', 'seller', 'description', 'image', 'price', 'stock', 'reserved', 'available_stock',
              'stock_w2', 'reserved_w2', 'available_stock_w2')

    def get_readonly_fields(self, request, obj=None):
        inventory = ('reserved', 'available_stock', 'reserved_w2', 'available_stock_w2')
        return ('sku', *inventory) if obj else inventory

    @admin.display(description='W1 · Доступно')
    def available_stock(self, obj):
        return obj.available_w1 if obj else 0

    @admin.display(description='W2 · Доступно')
    def available_stock_w2(self, obj):
        return obj.available_w2 if obj else 0

    def get_object(self, request, object_id, from_field=None):
        obj = super().get_object(request, object_id, from_field)
        if obj is not None and request.method == 'POST' and request.resolver_match.url_name == 'shop_product_change':
            return self.get_queryset(request).select_for_update().get(pk=obj.pk)
        return obj

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Seller)
class SellerAdmin(admin.ModelAdmin):
    form = SellerAdminForm
    list_display = ('code', 'name', 'commission_rate')
    fields = ('code', 'name', 'commission_rate')
    readonly_fields = ('code', 'name')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class OrderLineInline(admin.TabularInline):
    model = OrderLine
    extra = 0
    fields = ('sku', 'name', 'quantity', 'unit_price', 'subtotal_display', 'shipped', 'returned')
    readonly_fields = fields
    can_delete = False

    @admin.display(description='Стоимость, ₽')
    def subtotal_display(self, obj):
        return obj.subtotal

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('number', 'owner', 'created_at', 'state', 'total', 'paid_amount', 'staff_actions')
    list_filter = ('state',)
    list_select_related = ('owner',)
    fields = ('number', 'owner', 'created_at', 'state', 'failure', 'recipient', 'phone', 'address', 'total',
              'paid_amount', 'staff_actions')
    readonly_fields = fields
    inlines = (OrderLineInline,)

    @admin.display(description='Исполнение')
    def staff_actions(self, obj):
        return format_html('<a href="{}">Действия с заказом</a>', reverse('order', args=[obj.number]))

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
