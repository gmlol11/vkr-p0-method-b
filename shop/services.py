from uuid import uuid4

from django.db import transaction
from django.http import Http404

from . import cart
from .models import Order, OrderLine, OrderPart, PaymentControl, PaymentEvent, Product, Seller


SHORTAGE = 'Для оформления не хватает товара. Измените количество в корзине.'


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
        return None, SHORTAGE
    if not cart.matches(token, revision, rows, buyer.pk):
        return None, 'Сумма или состав корзины изменились. Проверьте новый итог и подтвердите ещё раз.'
    order = Order.objects.create(owner=buyer, checkout_key=revision, total=snapshot['total'], **contacts)
    sellers = Seller.objects.in_bulk({row.product.seller_id for row in rows})
    parts = OrderPart.objects.bulk_create([
        OrderPart(order=order, seller=seller, seller_name=seller.name, commission_rate=seller.commission_rate)
        for seller in sellers.values()
    ])
    parts_by_seller = {part.seller_id: part for part in parts}
    lines = []
    for row in rows:
        product = row.product
        from_w1 = min(row.quantity, product.available_w1)
        from_w2 = row.quantity - from_w1
        product.reserved += from_w1
        product.reserved_w2 += from_w2
        lines.append(OrderLine(order=order, part=parts_by_seller[product.seller_id], product=product,
                               sku=product.sku, name=product.name,
                               unit_price=product.price, quantity=row.quantity, quantity_w2=from_w2))
    OrderLine.objects.bulk_create(lines)
    Product.objects.bulk_update([row.product for row in rows], ['reserved', 'reserved_w2'])
    return order, None


def locked_order(actor, number, *, staff_allowed):
    if not actor.is_authenticated:
        raise Http404
    orders = Order.objects.select_for_update().filter(number=number)
    if actor.is_staff:
        if not staff_allowed:
            raise Http404
    elif actor.is_seller:
        raise Http404
    else:
        orders = orders.filter(owner=actor)
    order = orders.first()
    if order is None:
        raise Http404
    return order


def release_reservation(order, *, consume=False):
    lines = {line.product_id: line for line in order.lines.all()}
    products = list(Product.objects.select_for_update().filter(pk__in=lines).order_by('pk'))
    for product in products:
        line = lines[product.pk]
        product.reserved -= line.quantity_w1
        product.reserved_w2 -= line.quantity_w2
        if consume:
            product.stock -= line.quantity_w1
            product.stock_w2 -= line.quantity_w2
    fields = ['reserved', 'reserved_w2']
    if consume:
        fields += ['stock', 'stock_w2']
    Product.objects.bulk_update(products, fields)


def enqueue_payment_event(order, event_id, outcome):
    if outcome not in PaymentEvent.Outcome.values:
        return 'invalid'
    can_queue = order.state == Order.State.PENDING
    event, created = PaymentEvent.objects.get_or_create(
        pk=event_id, defaults={'order': order, 'outcome': outcome, 'queued': can_queue},
    )
    if not created:
        return 'repeat' if event.order_id == order.pk and event.outcome == outcome else 'conflict'
    if not can_queue:
        return 'queued_already' if order.state == Order.State.CONFIRMING else 'closed'
    order.state = Order.State.CONFIRMING
    order.save(update_fields=['state'])
    return 'accepted'


@transaction.atomic
def process_next_payment():
    control, _ = PaymentControl.objects.select_for_update().get_or_create(pk=1)
    if control.paused:
        return None
    event = PaymentEvent.objects.filter(queued=True).first()
    if event is None:
        return None
    order = Order.objects.select_for_update().get(pk=event.order_id)
    if order.state != Order.State.CONFIRMING:
        raise RuntimeError('Событие в очереди не соответствует состоянию заказа.')
    success = event.outcome == PaymentEvent.Outcome.SUCCESS
    release_reservation(order, consume=success)
    if success:
        order.state = Order.State.PAID
        order.paid_amount = order.total
    else:
        order.state = Order.State.FAILED
        order.failure = Order.Failure.DECLINE
    order.save(update_fields=['state', 'failure', 'paid_amount'])
    event.queued = False
    event.save(update_fields=['queued'])
    return event.pk


@transaction.atomic
def pay_order(buyer, number, outcome):
    order = locked_order(buyer, number, staff_allowed=False)
    if order.state != Order.State.PENDING:
        return 'queued_already' if order.state == Order.State.CONFIRMING else 'closed'
    return enqueue_payment_event(order, str(uuid4()), outcome)


@transaction.atomic
def deliver_payment_event(staff, number, event_id, outcome):
    if not staff.is_staff:
        raise Http404
    order = locked_order(staff, number, staff_allowed=True)
    return enqueue_payment_event(order, event_id, outcome)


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
    return fulfill_locked_line(order, line, quantity, returning=returning)


def seller_parts(actor):
    if not actor.is_authenticated or actor.is_staff or not actor.is_seller:
        raise Http404
    return OrderPart.objects.filter(seller__account=actor)


@transaction.atomic
def fulfill_seller_line(actor, number, line_id, quantity, *, returning):
    part = seller_parts(actor).filter(number=number).first()
    if part is None:
        raise Http404
    order = Order.objects.select_for_update().get(pk=part.order_id)
    line = part.lines.filter(pk=line_id, order=order).first()
    if line is None:
        raise Http404
    return fulfill_locked_line(order, line, quantity, returning=returning)


def fulfill_locked_line(order, line, quantity, *, returning):
    if order.state != Order.State.PAID or quantity < 1:
        return 'Действие доступно только для оплаченных заказов и положительного количества.'
    if returning:
        if quantity > line.shipped - line.returned:
            return 'Нельзя вернуть больше отгруженного и ещё не возвращённого количества.'
        product = Product.objects.select_for_update().get(pk=line.product_id)
        to_w1 = min(quantity, line.shipped_w1 - line.returned_w1)
        to_w2 = quantity - to_w1
        product.stock += to_w1
        product.stock_w2 += to_w2
        product.save(update_fields=['stock', 'stock_w2'])
        line.returned += quantity
        line.returned_w2 += to_w2
        line.save(update_fields=['returned', 'returned_w2'])
    else:
        if quantity > line.quantity - line.shipped:
            return 'Нельзя отгрузить больше оставшегося количества.'
        from_w1 = min(quantity, line.quantity_w1 - line.shipped_w1)
        line.shipped_w2 += quantity - from_w1
        line.shipped += quantity
        line.save(update_fields=['shipped', 'shipped_w2'])
    return None
