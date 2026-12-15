from uuid import uuid4

from django.db import transaction
from django.http import Http404

from . import cart
from .models import Order, OrderLine, PaymentEvent, Product


@transaction.atomic
def place_order(buyer, contents, revision, token, contacts):
    rows = cart.rows_for(contents, lock=True)
    if not rows or len(rows) != len(contents):
        return None, 'Состав корзины изменился. Вернитесь в корзину и проверьте позиции.'
    existing = Order.objects.filter(checkout_key=revision, owner=buyer).first()
    if existing:
        return existing, None
    snapshot = cart.summary(rows)
    if snapshot['shortage']:
        return None, 'Для оформления не хватает товара. Измените количество в корзине.'
    if not cart.matches(token, revision, rows, buyer.pk):
        return None, 'Сумма или состав корзины изменились. Проверьте новый итог и подтвердите ещё раз.'
    order = Order.objects.create(owner=buyer, checkout_key=revision, total=snapshot['total'], **contacts)
    OrderLine.objects.bulk_create([
        OrderLine(order=order, product=row.product, sku=row.product.sku, name=row.product.name,
                  unit_price=row.product.price, quantity=row.quantity)
        for row in rows
    ])
    for row in rows:
        row.product.reserved += row.quantity
    Product.objects.bulk_update([row.product for row in rows], ['reserved'])
    return order, None


def locked_order(actor, number, *, staff_allowed):
    if not actor.is_authenticated:
        raise Http404
    orders = Order.objects.select_for_update().filter(number=number)
    if actor.is_staff:
        if not staff_allowed:
            raise Http404
    else:
        orders = orders.filter(owner=actor)
    order = orders.first()
    if order is None:
        raise Http404
    return order


def release_reservation(order, *, consume=False):
    quantities = dict(order.lines.values_list('product_id', 'quantity'))
    products = list(Product.objects.select_for_update().filter(pk__in=quantities).order_by('pk'))
    for product in products:
        quantity = quantities[product.pk]
        product.reserved -= quantity
        if consume:
            product.stock -= quantity
    Product.objects.bulk_update(products, ['reserved', 'stock'] if consume else ['reserved'])


def apply_payment_event(order, event_id, outcome):
    if outcome not in PaymentEvent.Outcome.values:
        return 'invalid'
    event, created = PaymentEvent.objects.get_or_create(pk=event_id, defaults={'order': order, 'outcome': outcome})
    if not created:
        return 'repeat' if event.order_id == order.pk and event.outcome == outcome else 'conflict'
    if order.state != Order.State.PENDING:
        return 'closed'
    success = outcome == PaymentEvent.Outcome.SUCCESS
    release_reservation(order, consume=success)
    if success:
        order.state = Order.State.PAID
        order.paid_amount = order.total
    else:
        order.state = Order.State.FAILED
        order.failure = Order.Failure.DECLINE
    order.save(update_fields=['state', 'failure', 'paid_amount'])
    return 'applied'


@transaction.atomic
def pay_order(buyer, number, outcome):
    order = locked_order(buyer, number, staff_allowed=False)
    if order.state != Order.State.PENDING:
        return 'closed'
    return apply_payment_event(order, str(uuid4()), outcome)


@transaction.atomic
def deliver_payment_event(staff, number, event_id, outcome):
    if not staff.is_staff:
        raise Http404
    order = locked_order(staff, number, staff_allowed=True)
    return apply_payment_event(order, event_id, outcome)


@transaction.atomic
def cancel_order(actor, number):
    order = locked_order(actor, number, staff_allowed=True)
    if order.state != Order.State.PENDING:
        return False
    release_reservation(order)
    order.state = Order.State.CANCELLED
    order.save(update_fields=['state'])
    return True


@transaction.atomic
def fulfill_order_line(staff, number, line_id, quantity, *, returning):
    if not staff.is_staff:
        raise Http404
    order = locked_order(staff, number, staff_allowed=True)
    line = order.lines.filter(pk=line_id).first()
    if line is None:
        raise Http404
    if order.state != Order.State.PAID or quantity < 1:
        return 'Действие доступно только для оплаченных заказов и положительного количества.'
    if returning:
        if quantity > line.shipped - line.returned:
            return 'Нельзя вернуть больше отгруженного и ещё не возвращённого количества.'
        product = Product.objects.select_for_update().get(pk=line.product_id)
        product.stock += quantity
        product.save(update_fields=['stock'])
        line.returned += quantity
        line.save(update_fields=['returned'])
    else:
        if quantity > line.quantity - line.shipped:
            return 'Нельзя отгрузить больше оставшегося количества.'
        line.shipped += quantity
        line.save(update_fields=['shipped'])
    return None
