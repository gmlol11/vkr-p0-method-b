from dataclasses import dataclass
from decimal import Decimal

from django.core import signing
from django.db import transaction
from django.shortcuts import get_object_or_404

from .models import Order, OrderLine, PaymentEvent, Product

CART_KEY = 'cart'
QUOTE_SALT = 'p0.checkout.v1'


@dataclass(frozen=True)
class CartLine:
    sku: str
    quantity: int
    product: Product | None

    @property
    def available(self):
        return self.product is not None and self.product.available_stock >= self.quantity

    @property
    def subtotal(self):
        return self.product.price * self.quantity if self.product else Decimal('0.00')


@dataclass(frozen=True)
class Quote:
    lines: list[CartLine]

    @property
    def total(self):
        return sum((line.subtotal for line in self.lines), Decimal('0.00'))

    @property
    def orderable(self):
        return bool(self.lines) and all(line.available for line in self.lines)

    def payload(self, buyer):
        return [buyer.pk, [
            [line.sku, line.quantity, str(line.product.price) if line.product else None]
            for line in self.lines
        ]]

    def sign(self, buyer):
        return signing.dumps(self.payload(buyer), salt=QUOTE_SALT)


def quote_cart(cart, *, lock=False):
    products = Product.objects.filter(sku__in=cart).order_by('pk')
    if lock:
        products = products.select_for_update()
    by_sku = {product.sku: product for product in products}
    return Quote([CartLine(sku, cart[sku], by_sku.get(sku)) for sku in sorted(cart)])


@transaction.atomic
def place_order(buyer, cart, token, contacts):
    quote = quote_cart(cart, lock=True)
    if not quote.orderable:
        return None, quote, 'Корзина пуста или товара недостаточно. Проверьте количество в корзине.'
    try:
        displayed = signing.loads(token, salt=QUOTE_SALT)
    except signing.BadSignature:
        displayed = None
    if displayed != quote.payload(buyer):
        return None, quote, 'Цены или состав корзины изменились. Проверьте новый итог и подтвердите ещё раз.'
    order = Order.objects.create(buyer=buyer, total=quote.total, **contacts)
    OrderLine.objects.bulk_create([
        OrderLine(order=order, product=line.product, sku=line.sku, name=line.product.name,
                  price=line.product.price, quantity=line.quantity)
        for line in quote.lines
    ])
    products = []
    for line in quote.lines:
        line.product.reserved += line.quantity
        products.append(line.product)
    Product.objects.bulk_update(products, ['reserved'])
    return order, quote, ''


def _release_reservation(order, *, consume):
    quantities = dict(order.lines.values_list('product_id', 'quantity'))
    products = list(Product.objects.select_for_update().filter(pk__in=quantities).order_by('pk'))
    for product in products:
        quantity = quantities[product.pk]
        product.reserved -= quantity
        if consume:
            product.stock -= quantity
    Product.objects.bulk_update(products, ['stock', 'reserved'] if consume else ['reserved'])


def _repeat_result(event, number, outcome):
    return 'duplicate' if event.order.number == number and event.outcome == outcome else 'conflict'


@transaction.atomic
def deliver_payment(number, outcome, event_id, *, buyer=None):
    orders = Order.objects.select_for_update()
    if buyer is not None:
        order = get_object_or_404(orders, number=number, buyer=buyer)
        if order.status != Order.Status.PENDING:
            return 'closed'
    else:
        event = PaymentEvent.objects.select_related('order').filter(pk=event_id).first()
        if event is not None:
            return _repeat_result(event, number, outcome)
        order = orders.filter(number=number).first()
        if order is None:
            return 'missing'
    if outcome not in PaymentEvent.Outcome.values:
        return 'invalid'

    pending = order.status == Order.Status.PENDING
    event, created = PaymentEvent.objects.get_or_create(pk=event_id, defaults={
        'order': order, 'outcome': outcome, 'applied': pending,
    })
    if not created:
        return _repeat_result(event, number, outcome)
    if not pending:
        return 'closed'

    success = outcome == PaymentEvent.Outcome.SUCCESS
    _release_reservation(order, consume=success)
    if success:
        order.status = Order.Status.PAID
        order.confirmed = order.total
    else:
        order.status = Order.Status.FAILED
        order.failure = Order.Failure.DECLINE
    order.save(update_fields=['failure', 'status', 'confirmed'])
    return 'applied'


@transaction.atomic
def cancel_order(actor, number):
    orders = Order.objects.select_for_update()
    if not actor.is_staff:
        orders = orders.filter(buyer=actor)
    order = get_object_or_404(orders, number=number)
    if order.status != Order.Status.PENDING:
        return False
    _release_reservation(order, consume=False)
    order.status = Order.Status.CANCELLED
    order.cancellation_reason = Order.Cancellation.REQUESTED
    order.save(update_fields=['status', 'cancellation_reason'])
    return True


@transaction.atomic
def fulfill_line(number, line_id, quantity, action):
    order = get_object_or_404(Order.objects.select_for_update(), number=number)
    line = get_object_or_404(order.lines, pk=line_id)
    if order.status != Order.Status.PAID or quantity < 1:
        return False
    if action == 'ship' and quantity <= line.remaining_to_ship:
        line.shipped += quantity
        line.save(update_fields=['shipped'])
    elif action == 'return' and quantity <= line.remaining_to_return:
        product = Product.objects.select_for_update().get(pk=line.product_id)
        product.stock += quantity
        product.save(update_fields=['stock'])
        line.returned += quantity
        line.save(update_fields=['returned'])
    else:
        return False
    return True
