from functools import wraps
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from . import cart, orders
from .forms import CheckoutForm, LoginForm, QuantityForm, RegistrationForm
from .models import Account, Order, Product


def buyer_only(view):
    @login_required
    @wraps(view)
    def guarded(request, *args, **kwargs):
        if request.user.is_staff:
            return render(request, 'shop/forbidden.html', status=403)
        return view(request, *args, **kwargs)
    return guarded


class ShopLogin(LoginView):
    template_name = 'shop/auth.html'
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def get_default_redirect_url(self):
        if self.request.user.is_staff:
            return reverse('admin:index')
        return super().get_default_redirect_url()


@never_cache
@require_http_methods(['GET', 'POST'])
def register(request):
    if request.user.is_authenticated:
        return redirect('shop:catalog')
    next_url = request.POST.get('next', request.GET.get('next', ''))
    if not url_has_allowed_host_and_scheme(next_url, {request.get_host()}, require_https=request.is_secure()):
        next_url = ''
    form = RegistrationForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic():
                Account.objects.create_user(**form.cleaned_data)
        except IntegrityError:
            form.add_error('email', 'Аккаунт с таким email уже существует.')
        else:
            messages.success(request, 'Аккаунт создан. Войдите с вашим email и паролем.')
            url = reverse('shop:login')
            return redirect(f'{url}?{urlencode({"next": next_url})}' if next_url else url)
    return render(request, 'shop/auth.html', {'form': form, 'is_registration': True, 'next': next_url})


@require_POST
def sign_out(request):
    logout(request)
    return redirect('shop:catalog')


@require_safe
def catalog(request):
    return render(request, 'shop/catalog.html', {'products': Product.objects.all()})


@require_safe
def product_detail(request, sku):
    return render(request, 'shop/product.html', {'product': get_object_or_404(Product, sku=sku)})


@require_safe
def basket(request):
    return render(request, 'shop/cart.html', {'cart': cart.load_cart(cart.contents(request))})


@require_POST
def change_cart(request, sku, action):
    items = dict(cart.contents(request))
    if action == 'remove':
        items.pop(sku, None)
        request.session[cart.CART_KEY] = items
        messages.success(request, 'Позиция удалена из корзины.')
        return redirect('shop:cart')

    if action not in ('add', 'update'):
        raise Http404
    product = get_object_or_404(Product, sku=sku)
    form = QuantityForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Введите положительное целое количество. Корзина не изменена.')
    elif action == 'update' and sku not in items:
        messages.error(request, 'Этой позиции нет в корзине.')
    else:
        count = form.cleaned_data['quantity'] + (items.get(sku, 0) if action == 'add' else 0)
        if count > product.stock:
            messages.error(request, f'«{product.name}»: в наличии {product.stock} шт. Корзина не изменена.')
        else:
            items[sku] = count
            request.session[cart.CART_KEY] = items
            messages.success(request, 'Товар добавлен в корзину.' if action == 'add' else 'Количество обновлено.')
    return redirect('shop:cart')


@never_cache
@buyer_only
@require_http_methods(['GET', 'POST'])
def checkout(request):
    items = cart.contents(request)
    form = CheckoutForm(request.POST if request.method == 'POST' else None)
    notice = ''
    if request.method == 'POST' and form.is_valid():
        try:
            order = orders.place_order(items, request.user, form.cleaned_data, request.POST.get('quote', ''),
                                       request.session.session_key)
        except orders.CheckoutRejected as error:
            notice = str(error)
        else:
            request.session.pop(cart.CART_KEY, None)
            return redirect('shop:order', number=order.number)
    current_cart = cart.load_cart(items)
    quote = (orders.issue_quote(current_cart, request.user.pk, request.session.session_key)
             if current_cart.available else '')
    return render(request, 'shop/checkout.html', {'cart': current_cart, 'form': form, 'quote': quote, 'notice': notice})


@never_cache
@buyer_only
@require_safe
def history(request):
    return render(request, 'shop/history.html', {'orders': Order.objects.filter(buyer=request.user)})


@never_cache
@login_required
@require_safe
def order_detail(request, number):
    allowed = Order.objects.select_related('buyer').prefetch_related('lines')
    if not request.user.is_staff:
        allowed = allowed.filter(buyer=request.user)
    order = get_object_or_404(allowed, number=number)
    return render(request, 'shop/order.html', {'order': order})


@never_cache
@buyer_only
@require_POST
def payment(request, number):
    get_object_or_404(Order, buyer=request.user, number=number)
    outcome = request.POST.get('outcome', 'success')
    if outcome not in ('success', 'decline'):
        messages.error(request, 'Выберите один из указанных учебных исходов оплаты.')
    elif not orders.pay_order(number, request.user, outcome):
        messages.error(request, 'Попытка оплаты уже завершена. Повторная оплата недоступна.')
    return redirect('shop:order', number=number)


def not_found(request, exception):
    return render(request, 'shop/not_found.html', status=404)
