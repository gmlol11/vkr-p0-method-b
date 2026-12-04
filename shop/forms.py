from django import forms
from django.contrib.auth.forms import AuthenticationForm

from .models import Account, MAX_STOCK


class LoginForm(AuthenticationForm):
    username = forms.EmailField(label='Email', max_length=254, widget=forms.EmailInput(
        attrs={'autocomplete': 'email', 'autofocus': True},
    ))


class RegistrationForm(forms.Form):
    email = forms.EmailField(label='Email', max_length=254,
                             widget=forms.EmailInput(attrs={'autocomplete': 'email'}))
    password = forms.CharField(label='Пароль', strip=False, max_length=4096,
                               widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}))

    def clean_email(self):
        email = Account.objects.normalize_email(self.cleaned_data['email'])
        if len(email) > 254:
            raise forms.ValidationError('Слишком длинный email.')
        if Account.objects.filter(email=email).exists():
            raise forms.ValidationError('Аккаунт с таким email уже существует.')
        return email


class QuantityForm(forms.Form):
    quantity = forms.RegexField(r'\A[0-9]{1,10}\Z', max_length=10,
                                error_messages={'invalid': 'Введите положительное целое количество.'})

    def clean_quantity(self):
        value = int(self.cleaned_data['quantity'])
        if not 1 <= value <= MAX_STOCK:
            raise forms.ValidationError('Введите положительное целое количество.')
        return value


class CheckoutForm(forms.Form):
    recipient = forms.CharField(label='Имя получателя', max_length=100,
                                widget=forms.TextInput(attrs={'autocomplete': 'name'}))
    phone = forms.RegexField(r'\A\+?[0-9]{10,15}\Z', label='Телефон', max_length=16, strip=False,
                             help_text='10–15 цифр, можно начать с +.',
                             error_messages={'invalid': 'Укажите 10–15 цифр, можно начать с +.'},
                             widget=forms.TextInput(attrs={'type': 'tel', 'autocomplete': 'tel'}))
    address = forms.CharField(label='Адрес', max_length=500,
                              widget=forms.Textarea(attrs={'rows': 3, 'autocomplete': 'street-address'}))
