import re

from django import forms
from django.contrib.auth.forms import AuthenticationForm

from .models import Account, PaymentEvent, normalize_email

MAX_QUANTITY = 2_147_483_647


class CommissionCapField(forms.DecimalField):
    def to_python(self, value):
        text = '' if value is None else str(value).strip()
        amount_pattern = r'(?:[0-9]+|[0-9]{1,3}(?:[ \u00a0\u202f][0-9]{3})+)(?:[.,][0-9]{1,2})?'
        if text and not re.fullmatch(amount_pattern, text):
            raise forms.ValidationError('Введите сумму в рублях с точностью до копейки.')
        return super().to_python(re.sub(r'[ \u00a0\u202f]', '', text).replace(',', '.'))


class LoginForm(AuthenticationForm):
    username = forms.EmailField(label='Email', max_length=254, widget=forms.EmailInput(
        attrs={'autocomplete': 'email', 'autofocus': True},
    ))


class RegisterForm(forms.Form):
    email = forms.EmailField(label='Email', max_length=254, widget=forms.EmailInput(
        attrs={'autocomplete': 'email'},
    ))
    password = forms.CharField(label='Пароль', strip=False, widget=forms.PasswordInput(
        attrs={'autocomplete': 'new-password'},
    ))

    def clean_email(self):
        email = normalize_email(self.cleaned_data['email'])
        if len(email) > 254:
            raise forms.ValidationError('Email слишком длинный.')
        if Account.objects.filter(email=email).exists():
            raise forms.ValidationError('Этот email уже зарегистрирован.')
        return email


class WholeNumberField(forms.IntegerField):
    def to_python(self, value):
        if value not in self.empty_values:
            text = str(value).strip()
            if not text.isascii() or not text.isdecimal() or len(text) > 10:
                raise forms.ValidationError('Введите целое число без дробной части.')
        return super().to_python(value)


class QuantityForm(forms.Form):
    quantity = WholeNumberField(min_value=1, max_value=MAX_QUANTITY)


class PaymentDeliveryForm(forms.Form):
    event_id = forms.UUIDField(label='Идентификатор события (UUID)')
    number = forms.UUIDField(label='Номер заказа')
    outcome = forms.ChoiceField(label='Исход', choices=PaymentEvent.Outcome.choices)


class CheckoutForm(forms.Form):
    recipient = forms.CharField(label='Имя получателя', max_length=100, widget=forms.TextInput(
        attrs={'autocomplete': 'shipping name'},
    ))
    phone = forms.RegexField(r'\A\+?[0-9]{10,15}\Z', label='Телефон', max_length=16, strip=False,
                             widget=forms.TextInput(attrs={'type': 'tel', 'autocomplete': 'shipping tel'}),
                             help_text='10–15 цифр, в начале можно поставить «+».',
                             error_messages={'invalid': 'Введите 10–15 цифр с начальным «+» или без него.'})
    address = forms.CharField(label='Адрес', max_length=500, widget=forms.Textarea(
        attrs={'rows': 3, 'autocomplete': 'shipping street-address'},
    ))
