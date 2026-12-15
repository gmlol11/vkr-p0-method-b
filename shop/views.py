from django.contrib import messages
from django.contrib.auth import get_user_model, login as auth_login, logout as auth_logout
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe, require_http_methods

from . import cart, services
from .forms import AccountForm, CheckoutForm, LoginForm, PaymentEventForm, QuantityForm
from .models import Order, Product

User = get_user_model()


@require_safe
def catalog(request):
    return render(request, 'shop/catalog.html', {'products': Product.objects.select_related('seller')})


@require_safe
def product_detail(request, sku):
    product = get_object_or_404(Product.objects.select_related('seller'), sku=sku)
    return render(request, 'shop/product.html', {'product': product})


@require_safe
@never_cache
def basket(request):
    return render(request, 'shop/cart.html', cart.summary(cart.rows_for(cart.quantities(request.session))))


@require_POST
def change_cart(request, sku, action):
    product = get_object_or_404(Product, sku=sku)
    contents = cart.quantities(request.session)
    key = str(product.pk)
    if action == 'remove':
        if contents.pop(key, None) is not None:
            cart.store(request.session, contents)
            messages.success(request, 'Товар удалён из корзины.')
        return redirect('cart')
    form = QuantityForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Количество должно быть положительным целым числом.')
    elif action == 'set' and key not in contents:
        messages.error(request, 'Этой позиции больше нет в корзине.')
    else:
        new_quantity = form.cleaned_data['quantity'] + (contents.get(key, 0) if action == 'add' else 0)
        if new_quantity > product.available:
            messages.error(request, f'Недостаточно товара «{product.name}». Доступно: {product.available} шт.')
        elif new_quantity > form.fields['quantity'].max_value:
            messages.error(request, 'Превышено максимальное количество для одной позиции.')
        else:
            contents[key] = new_quantity
            cart.store(request.session, contents)
            messages.success(request, 'Товар добавлен в корзину.' if action == 'add' else 'Количество обновлено.')
    return redirect('product', sku=sku) if action == 'add' else redirect('cart')


def account_target(request):
    target = request.POST.get('next') if request.method == 'POST' else request.GET.get('next')
    if url_has_allowed_host_and_scheme(target, {request.get_host()}, require_https=request.is_secure()):
        return target
    return ''


@require_http_methods(['GET', 'POST'])
@never_cache
def sign_in(request):
    target = account_target(request)
    if request.user.is_authenticated:
        return redirect('catalog')
    form = LoginForm(request.POST if request.method == 'POST' else None, request=request)
    form.fields['email'].widget.attrs['autocomplete'] = 'username'
    if request.method == 'POST' and form.is_valid():
        auth_login(request, form.user)
        if form.user.is_seller and not form.user.is_staff:
            return redirect('seller_home')
        return redirect(target or reverse('cart' if cart.quantities(request.session) else 'catalog'))
    return render(request, 'shop/account.html', {'form': form, 'target': target, 'register': False})


@require_http_methods(['GET', 'POST'])
@never_cache
def register(request):
    target = account_target(request)
    if request.user.is_authenticated:
        return redirect('catalog')
    form = AccountForm(request.POST if request.method == 'POST' else None)
    form.fields['email'].widget.attrs['autocomplete'] = 'username'
    form.fields['password'].widget.attrs['autocomplete'] = 'new-password'
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic():
                user = User.objects.create_user(**form.cleaned_data)
        except IntegrityError:
            form.add_error('email', 'Этот email уже зарегистрирован.')
        else:
            auth_login(request, user)
            messages.success(request, 'Аккаунт создан.')
            return redirect(target or reverse('cart' if cart.quantities(request.session) else 'catalog'))
    return render(request, 'shop/account.html', {'form': form, 'target': target, 'register': True})


@require_POST
def sign_out(request):
    auth_logout(request)
    return redirect('catalog')


def buyer_access(request):
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path(), reverse('login'))
    if request.user.is_staff or request.user.is_seller:
        raise PermissionDenied
    return None


@require_http_methods(['GET', 'POST'])
@never_cache
def checkout(request):
    response = buyer_access(request)
    if response:
        return response
    contents = cart.quantities(request.session)
    if not contents:
        messages.error(request, 'Корзина пуста. Добавьте товар, чтобы оформить заказ.')
        return redirect('cart')
    revision = request.session[cart.REVISION]
    form = CheckoutForm(request.POST if request.method == 'POST' else None)
    error = ''
    if request.method == 'POST' and form.is_valid():
        order, error = services.place_order(request.user, contents, revision, request.POST.get('quote', ''),
                                            form.cleaned_data)
        if order:
            request.session.pop(cart.CART, None)
            request.session.pop(cart.REVISION, None)
            messages.success(request, 'Заказ создан. Осталось оплатить его в учебном режиме.')
            return redirect('order', number=order.number)
    snapshot = cart.summary(cart.rows_for(contents))
    token = cart.quote(revision, snapshot['rows'], request.user.pk)
    return render(request, 'shop/checkout.html', {**snapshot, 'form': form, 'quote': token, 'error': error,
                                                 'stock_rejection': error == services.SHORTAGE})


@require_safe
@never_cache
def history(request):
    response = buyer_access(request)
    if response:
        return response
    orders = Order.objects.filter(owner=request.user).prefetch_related('lines__part')
    return render(request, 'shop/history.html', {'orders': orders})


@require_safe
@never_cache
def order_detail(request, number):
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path(), reverse('login'))
    orders = Order.objects.select_related('owner').prefetch_related('parts__lines')
    if not request.user.is_staff:
        if request.user.is_seller:
            raise Http404
        orders = orders.filter(owner=request.user)
    order = get_object_or_404(orders, number=number)
    return render(request, 'shop/order.html', {'order': order, 'event_form': PaymentEventForm()})


@require_POST
@never_cache
def pay(request, number):
    result = services.pay_order(request.user, number, request.POST.get('outcome'))
    if result == 'accepted':
        messages.success(request, 'Заявка принята. Заказ ожидает подтверждения оплаты.')
    elif result != 'repeat':
        messages.error(request, {'closed': 'Оплата этого заказа уже закрыта.',
                                 'queued_already': 'Заявка на оплату уже принята.',
                                 'conflict': 'Конфликт идентификатора уведомления.',
                                 'invalid': 'Выберите учебный исход: успех или отказ.'}[result])
    return redirect('order', number=number)


@require_POST
@never_cache
def cancel(request, number):
    if services.cancel_order(request.user, number):
        messages.success(request, 'Заказ отменён, резерв освобождён.')
    else:
        messages.error(request, 'Отменить можно только заказ, ожидающий оплаты.')
    return redirect('order', number=number)


@require_POST
@never_cache
def payment_event(request, number):
    if not request.user.is_staff:
        raise Http404
    form = PaymentEventForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Укажите корректный ID уведомления и учебный исход.')
    else:
        result = services.deliver_payment_event(request.user, number, **form.cleaned_data)
        if result == 'conflict':
            messages.error(request, 'Конфликт: у этого ID уже есть другой номер заказа или исход.')
        else:
            messages.success(request, {
                'accepted': 'Уведомление принято в очередь.',
                'queued_already': 'Заявка уже в очереди; новое уведомление её не заменило.',
                'repeat': 'Это уведомление уже получено. Изменений нет.',
                'closed': 'Оплата уже закрыта. Финансовый результат не изменился.',
            }[result])
    return redirect('order', number=number)


@require_POST
@never_cache
def fulfillment(request, number, line_id, returning):
    if not request.user.is_staff:
        raise Http404
    form = QuantityForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Количество должно быть положительным целым числом.')
    else:
        error = services.fulfill_order_line(request.user, number, line_id, form.cleaned_data['quantity'],
                                            returning=returning)
        if error:
            messages.error(request, error)
        else:
            messages.success(request, 'Возврат принят.' if returning else 'Отгрузка сохранена.')
    return redirect('order', number=number)


@require_safe
@never_cache
def seller_home(request):
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path(), reverse('login'))
    parts = services.seller_parts(request.user).select_related('order').prefetch_related('lines').order_by('-pk')
    return render(request, 'shop/seller_home.html', {'parts': parts, 'seller': request.user.seller_profile})


@require_safe
@never_cache
def seller_part(request, number):
    parts = services.seller_parts(request.user).select_related('order').prefetch_related('lines')
    part = get_object_or_404(parts, number=number)
    return render(request, 'shop/seller_part.html', {'part': part})


@require_POST
@never_cache
def seller_fulfillment(request, number, line_id, returning):
    part = get_object_or_404(services.seller_parts(request.user), number=number)
    if not part.lines.filter(pk=line_id).exists():
        raise Http404
    form = QuantityForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Количество должно быть положительным целым числом.')
    else:
        error = services.fulfill_seller_line(request.user, number, line_id, form.cleaned_data['quantity'],
                                             returning=returning)
        if error:
            messages.error(request, error)
        else:
            messages.success(request, 'Возврат принят.' if returning else 'Отгрузка сохранена.')
    return redirect('seller_part', number=number)


def csrf_failure(request, reason=''):
    return render(request, '403.html', status=403)
