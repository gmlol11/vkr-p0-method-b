from decimal import Decimal

from django import forms
from django.contrib import admin
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import UploadedFile
from django.utils.html import format_html

from .models import MAX_STOCK, Order, OrderLine, Product
from .templatetags.shop_money import rub

admin.site.site_header = 'Поля · Управление магазином'
admin.site.site_title = 'Магазин «Поля»'
admin.site.index_title = 'Товары и заказы'
admin.site.unregister(Group)


class ProductForm(forms.ModelForm):
    price = forms.RegexField(r'\A[0-9]{1,10}(?:[.,][0-9]{1,2})?\Z', label='Цена, ₽', max_length=13,
                             help_text='Например, 120,40.',
                             error_messages={'invalid': 'Введите цену в рублях, не более двух знаков после запятой.'})
    stock = forms.RegexField(r'\A[0-9]{1,10}\Z', label='Остаток, шт.', max_length=10,
                             error_messages={'invalid': 'Введите неотрицательное целое число.'})

    class Meta:
        model = Product
        fields = ['sku', 'name', 'description', 'image', 'stock']
        widgets = {'image': forms.FileInput(attrs={'accept': 'image/png,image/jpeg,image/webp,image/gif'})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.initial['price'] = f'{Decimal(self.instance.unit_price_minor) / 100:.2f}'.replace('.', ',')

    def clean_price(self):
        price = int(Decimal(self.cleaned_data['price'].replace(',', '.')) * 100)
        if price <= 0:
            raise forms.ValidationError('Цена должна быть больше нуля.')
        return price

    def clean_stock(self):
        stock = int(self.cleaned_data['stock'])
        if stock > MAX_STOCK:
            raise forms.ValidationError('Указано слишком большое количество.')
        return stock

    def clean_image(self):
        image = self.cleaned_data['image']
        if not image and not self.instance.fixture_image:
            raise forms.ValidationError('Добавьте изображение товара.')
        if isinstance(image, UploadedFile):
            if image.image.format not in ('PNG', 'JPEG', 'WEBP', 'GIF'):
                raise forms.ValidationError('Используйте PNG, JPEG, WebP или GIF.')
        return image

    def save(self, commit=True):
        self.instance.unit_price_minor = self.cleaned_data['price']
        return super().save(commit=commit)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    form = ProductForm
    fields = ('sku', 'name', 'description', 'image', 'preview', 'price', 'stock')
    list_display = ('sku', 'name', 'price_display', 'stock')
    search_fields = ('sku', 'name')

    def get_readonly_fields(self, request, obj=None):
        return ('preview', 'sku') if obj else ('preview',)

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description='Цена')
    def price_display(self, obj):
        return rub(obj.unit_price_minor)

    @admin.display(description='Текущее изображение')
    def preview(self, obj):
        if not obj or not obj.pk:
            return '—'
        return format_html('<img src="{}" alt="" width="112" height="112" style="object-fit:contain">', obj.image_url)


class OrderLineInline(admin.TabularInline):
    model = OrderLine
    fields = ('sku', 'name', 'unit_price', 'quantity', 'line_sum')
    readonly_fields = fields
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description='Цена за шт.')
    def unit_price(self, obj):
        return rub(obj.unit_price_minor)

    @admin.display(description='Стоимость')
    def line_sum(self, obj):
        return rub(obj.subtotal)


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    fields = ('number', 'buyer', 'created_at', 'status', 'failure', 'order_sum', 'confirmed_sum', 'recipient', 'phone', 'address')
    readonly_fields = fields
    list_display = ('number', 'buyer', 'created_at', 'status', 'order_sum')
    list_filter = ('status',)
    list_select_related = ('buyer',)
    search_fields = ('=number', 'buyer__email', 'recipient')
    inlines = [OrderLineInline]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description='Сумма заказа')
    def order_sum(self, obj):
        return rub(obj.total_minor)

    @admin.display(description='Подтверждено')
    def confirmed_sum(self, obj):
        return rub(obj.confirmed_minor)
