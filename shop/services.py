from django.db import transaction
from django.http import Http404

from . import cart
from .models import Order, OrderLine, Product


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
    return order, None


@transaction.atomic
def pay_order(buyer, number, outcome):
    if not buyer.is_authenticated or buyer.is_staff:
        raise Http404
    order = Order.objects.select_for_update().filter(number=number, owner=buyer).first()
    if order is None:
        raise Http404
    if order.state != Order.State.PENDING or outcome not in ('success', 'decline'):
        return order, False
    if outcome == 'decline':
        order.state = Order.State.FAILED
        order.failure = Order.Failure.DECLINE
    else:
        quantities = {line.product_id: line.quantity for line in order.lines.all()}
        products = list(Product.objects.select_for_update().filter(pk__in=quantities).order_by('pk'))
        if len(products) != len(quantities) or any(product.stock < quantities[product.pk] for product in products):
            order.state = Order.State.FAILED
            order.failure = Order.Failure.STOCK
        else:
            for product in products:
                product.stock -= quantities[product.pk]
            Product.objects.bulk_update(products, ['stock'])
            order.state = Order.State.PAID
            order.paid_amount = order.total
    order.save(update_fields=['state', 'failure', 'paid_amount'])
    return order, True
