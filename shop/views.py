from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_safe, require_POST

from .forms import CheckoutForm, QuantityForm, RegisterForm
from .models import Account, Order, Product
from .services import CART_KEY, place_order, quote_cart, simulate_payment


def buyer_required(view):
    @login_required
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if request.user.is_staff:
            return HttpResponseForbidden('Это действие доступно только покупателю.')
        return view(request, *args, **kwargs)
    return wrapped


@require_safe
def catalog(request):
    return render(request, 'shop/catalog.html', {'products': Product.objects.all()})


@require_safe
def product_detail(request, sku):
    return render(request, 'shop/product.html', {'product': get_object_or_404(Product, sku=sku)})


@require_safe
def cart_detail(request):
    return render(request, 'shop/cart.html', {'quote': quote_cart(request.session.get(CART_KEY, {}))})


@require_POST
def cart_change(request, sku, action):
    cart = request.session.get(CART_KEY, {}).copy()
    if action in ('update', 'remove') and sku not in cart:
        messages.error(request, 'Этой позиции нет в корзине.')
        return redirect('cart')
    if action == 'remove':
        del cart[sku]
        request.session[CART_KEY] = cart
        return redirect('cart')
    product = get_object_or_404(Product, sku=sku)
    form = QuantityForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Количество должно быть положительным целым числом. Корзина не изменена.')
    else:
        quantity = form.cleaned_data['quantity']
        if action == 'add':
            quantity += cart.get(sku, 0)
        if quantity > product.stock:
            messages.error(request, f'Недостаточно товара «{product.name}». Доступно: {product.stock}.')
        else:
            cart[sku] = quantity
            request.session[CART_KEY] = cart
            messages.success(request, 'Корзина обновлена.')
    return redirect('cart')


@require_http_methods(['GET', 'POST'])
def register(request):
    if request.user.is_authenticated:
        return redirect('catalog')
    form = RegisterForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic():
                Account.objects.create_user(**form.cleaned_data)
        except IntegrityError:
            form.add_error('email', 'Этот email уже зарегистрирован.')
        else:
            messages.success(request, 'Аккаунт создан. Войдите, чтобы оформить заказ.')
            return redirect('login')
    return render(request, 'shop/register.html', {'form': form})


@buyer_required
@require_http_methods(['GET', 'POST'])
def checkout(request):
    cart = request.session.get(CART_KEY, {})
    form = CheckoutForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        order, quote, error = place_order(request.user, cart, request.POST.get('quote', ''), form.cleaned_data)
        if order:
            request.session.pop(CART_KEY, None)
            return redirect('order', number=order.number)
        form.add_error(None, error)
    else:
        quote = quote_cart(cart)
    return render(request, 'shop/checkout.html', {'quote': quote, 'token': quote.sign(request.user), 'form': form})


@buyer_required
@require_safe
def history(request):
    return render(request, 'shop/history.html', {'orders': Order.objects.filter(buyer=request.user)})


@login_required
@require_safe
def order_detail(request, number):
    orders = Order.objects.prefetch_related('lines')
    if not request.user.is_staff:
        orders = orders.filter(buyer=request.user)
    order = get_object_or_404(orders, number=number)
    return render(request, 'shop/order.html', {'order': order, 'can_pay': not request.user.is_staff})


@buyer_required
@require_POST
def pay(request, number):
    if not simulate_payment(request.user, number, request.POST.get('outcome', 'success')):
        messages.error(request, 'Оплата недоступна: заказ уже обработан или выбран неверный исход.')
    return redirect('order', number=number)
