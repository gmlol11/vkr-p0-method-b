from uuid import UUID, uuid4

from django.core import signing
from django.db import transaction

from .cart import load_cart
from .models import Order, OrderLine, Product

QUOTE_SALT = 'shop.checkout.v1'


class CheckoutRejected(Exception):
    pass


def issue_quote(cart, buyer_id, session_key):
    return signing.dumps({'nonce': uuid4().hex, 'buyer': buyer_id, 'session': session_key,
                          'prices': cart.prices}, salt=QUOTE_SALT, compress=True)


@transaction.atomic
def place_order(items, buyer, contacts, token, session_key):
    if not items:
        raise CheckoutRejected('Корзина пуста. Добавьте товары из каталога.')
    cart = load_cart(items, lock=True)
    if not cart.available:
        raise CheckoutRejected('Не хватает товара. Проверьте количества в корзине.')
    try:
        quote = signing.loads(token, salt=QUOTE_SALT)
    except signing.BadSignature:
        quote = {}
    if (quote.get('buyer') != buyer.pk or quote.get('session') != session_key
            or quote.get('prices') != cart.prices):
        raise CheckoutRejected('Цены или состав корзины изменились. Проверьте актуальный итог и подтвердите заказ ещё раз.')

    number = UUID(hex=quote['nonce'])
    existing = Order.objects.filter(number=number, buyer=buyer).first()
    if existing:
        return existing
    order = Order.objects.create(number=number, buyer=buyer, total_minor=cart.total, **contacts)
    OrderLine.objects.bulk_create([
        OrderLine(order=order, product=line.product, sku=line.sku, name=line.product.name,
                  quantity=line.quantity, unit_price_minor=line.product.unit_price_minor)
        for line in cart.lines
    ])
    return order


@transaction.atomic
def pay_order(number, buyer, outcome):
    order = Order.objects.select_for_update().get(number=number, buyer=buyer)
    if order.status != Order.Status.PENDING:
        return False
    if outcome == 'decline':
        order.status = Order.Status.FAILED
        order.failure = Order.Failure.DECLINE
    elif outcome == 'success':
        lines = list(order.lines.all())
        locked = Product.objects.select_for_update().filter(pk__in=[line.product_id for line in lines]).order_by('pk')
        products = {product.pk: product for product in locked}
        if any(products[line.product_id].stock < line.quantity for line in lines):
            order.status = Order.Status.FAILED
            order.failure = Order.Failure.STOCK
        else:
            for line in lines:
                products[line.product_id].stock -= line.quantity
            Product.objects.bulk_update(products.values(), ['stock'])
            order.status = Order.Status.PAID
            order.confirmed_minor = order.total_minor
    else:
        raise ValueError('Недопустимый результат оплаты')
    order.save(update_fields=['status', 'failure', 'confirmed_minor'])
    return True
