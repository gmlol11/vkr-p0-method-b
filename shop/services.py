from dataclasses import dataclass
from decimal import Decimal

from django.core import signing
from django.db import transaction
from django.shortcuts import get_object_or_404

from .models import Order, OrderLine, OrderPart, PaymentControl, PaymentEvent, Product, Seller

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
    else:
        products = products.select_related('seller')
    by_sku = {product.sku: product for product in products}
    return Quote([CartLine(sku, cart[sku], by_sku.get(sku)) for sku in sorted(cart)])


@transaction.atomic
def place_order(buyer, cart, token, contacts):
    quote = quote_cart(cart, lock=True)
    if not quote.orderable:
        return None, quote, 'insufficient_stock' if quote.lines else 'empty_cart'
    try:
        displayed = signing.loads(token, salt=QUOTE_SALT)
    except signing.BadSignature:
        displayed = None
    if displayed != quote.payload(buyer):
        return None, quote, 'quote_changed'
    order = Order.objects.create(buyer=buyer, total=quote.total, **contacts)
    sellers = Seller.objects.filter(pk__in={line.product.seller_id for line in quote.lines})
    parts = OrderPart.objects.bulk_create([
        OrderPart(order=order, seller=seller, seller_name=seller.name,
                  rate=seller.rate, commission_cap=seller.commission_cap) for seller in sellers
    ])
    parts_by_seller = {part.seller_id: part for part in parts}
    products = []
    order_lines = []
    for line in quote.lines:
        product = line.product
        from_w1, from_w2 = split_quantity(line.quantity, product.available_w1)
        product.reserved += from_w1
        product.reserved_w2 += from_w2
        order_lines.append(OrderLine(order=order, part=parts_by_seller[product.seller_id], product=product, sku=line.sku, name=product.name,
                                     price=product.price, quantity=line.quantity, allocated_w2=from_w2))
        products.append(product)
    OrderLine.objects.bulk_create(order_lines)
    Product.objects.bulk_update(products, ['reserved', 'reserved_w2'])
    return order, quote, ''


def split_quantity(quantity, available_w1):
    from_w1 = min(quantity, available_w1)
    return from_w1, quantity - from_w1


def _release_reservation(order, *, consume):
    quantities = {line.product_id: (line.allocated_w1, line.allocated_w2) for line in order.lines.all()}
    products = list(Product.objects.select_for_update().filter(pk__in=quantities).order_by('pk'))
    for product in products:
        from_w1, from_w2 = quantities[product.pk]
        product.reserved -= from_w1
        product.reserved_w2 -= from_w2
        if consume:
            product.stock -= from_w1
            product.stock_w2 -= from_w2
    fields = ['reserved', 'reserved_w2']
    if consume:
        fields += ['stock', 'stock_w2']
    Product.objects.bulk_update(products, fields)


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
        'order': order, 'outcome': outcome, 'applied': False, 'processed': not pending,
    })
    if not created:
        return _repeat_result(event, number, outcome)
    if not pending:
        return 'closed'
    order.status = Order.Status.PROCESSING
    order.save(update_fields=['status'])
    return 'queued'


@transaction.atomic
def set_payment_pause(paused):
    control, _ = PaymentControl.objects.select_for_update().get_or_create(pk=1)
    control.paused = paused
    control.save(update_fields=['paused'])


@transaction.atomic
def process_next_payment():
    control, _ = PaymentControl.objects.select_for_update().get_or_create(pk=1)
    if control.paused:
        return False
    event = PaymentEvent.objects.filter(processed=False).order_by('order_id', 'pk').first()
    if event is None:
        return False
    order = Order.objects.select_for_update().get(pk=event.order_id)
    success = event.outcome == PaymentEvent.Outcome.SUCCESS
    _release_reservation(order, consume=success)
    if success:
        order.status = Order.Status.PAID
        order.confirmed = order.total
    else:
        order.status = Order.Status.FAILED
        order.failure = Order.Failure.DECLINE
    order.save(update_fields=['failure', 'status', 'confirmed'])
    event.processed = True
    event.applied = True
    event.save(update_fields=['processed', 'applied'])
    return True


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
def fulfill_line(number, line_id, quantity, action, *, part=None):
    orders = Order.objects.select_for_update()
    if part is None:
        order = get_object_or_404(orders, number=number)
        lines = order.lines.all()
    else:
        order = get_object_or_404(orders, pk=part.order_id)
        lines = order.lines.filter(part=part)
    line = get_object_or_404(lines, pk=line_id)
    if order.status != Order.Status.PAID or quantity < 1:
        return False
    if action == 'ship' and quantity <= line.remaining_to_ship:
        _, from_w2 = split_quantity(quantity, line.allocated_w1 - line.shipped_w1)
        line.shipped += quantity
        line.shipped_w2 += from_w2
        line.save(update_fields=['shipped', 'shipped_w2'])
    elif action == 'return' and quantity <= line.remaining_to_return:
        from_w1, from_w2 = split_quantity(quantity, line.shipped_w1 - line.returned_w1)
        product = Product.objects.select_for_update().get(pk=line.product_id)
        product.stock += from_w1
        product.stock_w2 += from_w2
        product.save(update_fields=['stock', 'stock_w2'])
        line.returned += quantity
        line.returned_w2 += from_w2
        line.save(update_fields=['returned', 'returned_w2'])
    else:
        return False
    return True
