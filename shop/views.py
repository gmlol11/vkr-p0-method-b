from functools import wraps
from uuid import uuid4

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_safe, require_POST

from .forms import MAX_QUANTITY, CheckoutForm, LoginForm, PaymentDeliveryForm, QuantityForm, RegisterForm
from .models import Account, Order, OrderPart, PaymentControl, PaymentEvent, Product
from .services import CART_KEY, cancel_order, deliver_payment, fulfill_line, place_order, quote_cart, set_payment_pause


class StoreLoginView(LoginView):
    template_name = 'shop/login.html'
    authentication_form = LoginForm

    def get_default_redirect_url(self):
        if self.request.user.is_seller:
            return reverse('seller_dashboard')
        return super().get_default_redirect_url()


def buyer_required(view):
    @login_required
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if request.user.is_staff or request.user.is_seller:
            return HttpResponseForbidden('Это действие доступно только покупателю.')
        return view(request, *args, **kwargs)
    return wrapped


def staff_required(view):
    @login_required
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_staff:
            return HttpResponseForbidden('Это действие доступно только сотруднику.')
        return view(request, *args, **kwargs)
    return wrapped


def seller_required(view):
    @login_required
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_seller:
            return HttpResponseForbidden('Это действие доступно только продавцу.')
        return view(request, *args, **kwargs)
    return wrapped


@require_safe
def catalog(request):
    return render(request, 'shop/catalog.html', {'products': Product.objects.select_related('seller')})


@require_safe
def product_detail(request, sku):
    product = get_object_or_404(Product.objects.select_related('seller'), sku=sku)
    return render(request, 'shop/product.html', {'product': product})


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
        if quantity > MAX_QUANTITY:
            messages.error(request, 'Количество превышает допустимый размер позиции.')
        elif quantity > product.available_stock:
            messages.error(request, f'Недостаточно товара «{product.name}». Доступно: {product.available_stock}.')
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
    result = ''
    if request.method == 'POST' and form.is_valid():
        order, quote, result = place_order(request.user, cart, request.POST.get('quote', ''), form.cleaned_data)
        if order:
            request.session.pop(CART_KEY, None)
            return redirect('order', number=order.number)
        form.add_error(None, {
            'insufficient_stock': 'Недостаточно товара для оформления. Корзина сохранена.',
            'empty_cart': 'Корзина пуста.',
            'quote_changed': 'Цены или состав корзины изменились. Проверьте новый итог и подтвердите ещё раз.',
        }[result])
    else:
        quote = quote_cart(cart)
    return render(request, 'shop/checkout.html', {'quote': quote, 'token': quote.sign(request.user), 'form': form, 'result': result})


@buyer_required
@require_safe
def history(request):
    orders = Order.objects.filter(buyer=request.user).prefetch_related('lines__part')
    orders = list(orders)
    return render(request, 'shop/history.html', {
        'orders': orders, 'processing': any(order.status == Order.Status.PROCESSING for order in orders),
    })


@login_required
@require_safe
def order_detail(request, number):
    orders = Order.objects.prefetch_related('parts__lines__product' if request.user.is_staff else 'parts__lines', 'lines')
    if not request.user.is_staff:
        if request.user.is_seller:
            return HttpResponseForbidden('Полный заказ недоступен продавцу. Используйте кабинет.')
        orders = orders.filter(buyer=request.user)
    order = get_object_or_404(orders, number=number)
    event = order.payment_events.filter(Q(applied=True) | Q(processed=False)).first() if request.user.is_staff else None
    return render(request, 'shop/order.html', {'order': order, 'event': event})


@buyer_required
@require_POST
def pay(request, number):
    if deliver_payment(number, request.POST.get('outcome', 'success'), uuid4(), buyer=request.user) != 'queued':
        messages.error(request, 'Оплата недоступна: заказ уже обработан или выбран неверный исход.')
    return redirect('order', number=number)


@login_required
@require_POST
def cancel(request, number):
    if request.user.is_seller and not request.user.is_staff:
        return HttpResponseForbidden('Продавец не может отменить покупку.')
    if cancel_order(request.user, number):
        messages.success(request, 'Заказ отменён, резерв освобождён.')
    else:
        messages.error(request, 'Отменить можно только заказ, ожидающий оплаты.')
    return redirect('order', number=number)


@staff_required
@require_POST
def fulfillment(request, number, line_id, action):
    form = QuantityForm(request.POST)
    if form.is_valid() and fulfill_line(number, line_id, form.cleaned_data['quantity'], action):
        messages.success(request, 'Отгрузка зарегистрирована.' if action == 'ship' else 'Возврат зарегистрирован.')
    else:
        messages.error(request, 'Действие недоступно: проверьте состояние оплаты и количество по позиции.')
    return redirect('order', number=number)


def seller_parts(actor):
    return OrderPart.objects.filter(seller__account=actor)


@seller_required
@require_safe
def seller_dashboard(request):
    parts = seller_parts(request.user).select_related('order').prefetch_related('lines').order_by('-pk')
    return render(request, 'shop/seller_dashboard.html', {'parts': parts})


@seller_required
@require_safe
def seller_part(request, part_number):
    query = seller_parts(request.user).select_related('order').prefetch_related('lines')
    part = get_object_or_404(query, number=part_number)
    return render(request, 'shop/seller_part.html', {'part': part})


@seller_required
@require_POST
def seller_fulfillment(request, part_number, line_id, action):
    part = get_object_or_404(seller_parts(request.user), number=part_number)
    get_object_or_404(part.lines, pk=line_id)
    form = QuantityForm(request.POST)
    if form.is_valid() and fulfill_line(None, line_id, form.cleaned_data['quantity'], action, part=part):
        messages.success(request, 'Отгрузка зарегистрирована.' if action == 'ship' else 'Возврат зарегистрирован.')
    else:
        messages.error(request, 'Действие недоступно: проверьте состояние оплаты и количество по позиции.')
    return redirect('seller_part', part_number=part_number)


@staff_required
@require_http_methods(['GET', 'POST'])
def payment_simulator(request):
    result = None
    if request.method == 'POST':
        form = PaymentDeliveryForm(request.POST)
        if form.is_valid():
            result = deliver_payment(**form.cleaned_data)
    else:
        form = PaymentDeliveryForm(initial={
            'event_id': request.GET.get('event_id') or uuid4(),
            'number': request.GET.get('number', ''),
            'outcome': request.GET.get('outcome', PaymentEvent.Outcome.SUCCESS),
        })
    descriptions = {
        'queued': 'Событие принято в обработку. Заказ ожидает подтверждения.',
        'duplicate': 'Повтор события: состояние заказа и остатки не изменены.',
        'conflict': 'Конфликт: этот идентификатор уже связан с другим заказом или исходом.',
        'closed': 'Оплата уже закрыта. Событие принято без изменения заказа и остатков.',
        'missing': 'Заказ с таким номером не найден.',
    }
    return render(request, 'shop/payment_simulator.html', {
        'form': form, 'result': descriptions.get(result), 'result_code': result,
        'allow_pause': settings.P2_ALLOW_PAYMENT_PAUSE,
        'paused': PaymentControl.objects.filter(pk=1, paused=True).exists(),
    })


@staff_required
@require_POST
def payment_pause(request):
    if not settings.P2_ALLOW_PAYMENT_PAUSE:
        return HttpResponseForbidden('Управление паузой недоступно вне изолированного режима.')
    action = request.POST.get('action')
    if action in ('pause', 'resume'):
        set_payment_pause(action == 'pause')
    return redirect('payment_simulator')
