import re
from decimal import Decimal

from django import forms
from django.contrib.auth import authenticate
from django.core.exceptions import ValidationError

from .models import PaymentEvent, Product, Seller, normalize_email


class StrictIntegerField(forms.IntegerField):
    def to_python(self, value):
        if value not in self.empty_values and not re.fullmatch(r'[0-9]+', str(value).strip()):
            raise ValidationError('Введите целое число.', code='invalid')
        return super().to_python(value)


class QuantityForm(forms.Form):
    quantity = StrictIntegerField(label='Количество', min_value=1, max_value=2_147_483_647)


class AccountForm(forms.Form):
    email = forms.EmailField(label='Email', max_length=254)
    password = forms.CharField(label='Пароль', strip=False, widget=forms.PasswordInput)

    def clean_email(self):
        return normalize_email(self.cleaned_data['email'])


class LoginForm(AccountForm):
    def __init__(self, *args, request, **kwargs):
        super().__init__(*args, **kwargs)
        self.request = request
        self.user = None
        self.fields['password'].widget.attrs['autocomplete'] = 'current-password'

    def clean(self):
        cleaned = super().clean()
        if 'email' in cleaned and 'password' in cleaned:
            self.user = authenticate(self.request, username=cleaned['email'], password=cleaned['password'])
            if self.user is None:
                raise ValidationError('Не удалось войти: проверьте email и пароль.')
        return cleaned


class CheckoutForm(forms.Form):
    recipient = forms.CharField(label='Имя получателя', max_length=100, widget=forms.TextInput(attrs={'autocomplete': 'name'}))
    phone = forms.RegexField(label='Телефон', regex=r'\A\+?[0-9]{10,15}\Z', max_length=16,
                            error_messages={'invalid': 'Введите 10–15 цифр; в начале можно поставить +.'},
                            widget=forms.TextInput(attrs={'type': 'tel', 'autocomplete': 'tel'}))
    address = forms.CharField(label='Адрес доставки', max_length=500,
                              widget=forms.Textarea(attrs={'rows': 3, 'autocomplete': 'street-address'}))


class ProductAdminForm(forms.ModelForm):
    stock = StrictIntegerField(label='W1 · Наличие', min_value=0, max_value=2_147_483_647)
    stock_w2 = StrictIntegerField(label='W2 · Наличие', min_value=0, max_value=2_147_483_647)
    price = forms.DecimalField(label='Цена, ₽', localize=True, min_value=Decimal('0.01'), max_digits=12,
                               decimal_places=2, help_text='Например: 120,40 или 120.40.')

    class Meta:
        model = Product
        fields = ['sku', 'name', 'seller', 'description', 'image', 'price', 'stock', 'stock_w2']

    def clean_stock(self):
        stock = self.cleaned_data['stock']
        if stock < self.instance.reserved:
            raise ValidationError(f'Физическое наличие не может быть меньше резерва ({self.instance.reserved}).')
        return stock

    def clean_stock_w2(self):
        stock = self.cleaned_data['stock_w2']
        if stock < self.instance.reserved_w2:
            raise ValidationError(f'Физическое наличие не может быть меньше резерва ({self.instance.reserved_w2}).')
        return stock


class SellerAdminForm(forms.ModelForm):
    commission_rate = forms.DecimalField(label='Комиссия, %', localize=True, min_value=Decimal('0.00'),
                                         max_value=Decimal('100.00'), max_digits=5, decimal_places=2)

    class Meta:
        model = Seller
        fields = ['commission_rate']


class PaymentEventForm(forms.Form):
    event_id = forms.RegexField(label='ID уведомления', regex=r'\A[a-zA-Z0-9_.:-]+\Z', max_length=80,
                                error_messages={'invalid': 'Используйте латинские буквы, цифры или знаки _ . : - .'})
    outcome = forms.ChoiceField(label='Учебный исход', choices=PaymentEvent.Outcome.choices,
                                initial=PaymentEvent.Outcome.SUCCESS)
