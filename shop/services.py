from dataclasses import dataclass
from decimal import Decimal

from django.core import signing
from django.db import transaction
from django.shortcuts import get_object_or_404

from .models import Order, OrderLine, Product

CART_KEY = 'cart'
QUOTE_SALT = 'p0.checkout.v1'


@dataclass(frozen=True)
class CartLine:
    sku: str
    quantity: int
    product: Product | None

    @property
    def available(self):
        return self.product is not None and self.product.stock >= self.quantity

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
    return order, quote, ''


@transaction.atomic
def simulate_payment(buyer, number, outcome):
    order = get_object_or_404(Order.objects.select_for_update(), number=number, buyer=buyer)
    if order.status != Order.Status.PENDING or outcome not in ('success', 'decline'):
        return False
    if outcome == 'decline':
        order.failure = Order.Failure.DECLINE
    else:
        quantities = {line.product_id: line.quantity for line in order.lines.all()}
        products = list(Product.objects.select_for_update().filter(pk__in=quantities).order_by('pk'))
        if len(products) != len(quantities) or any(product.stock < quantities[product.pk] for product in products):
            order.failure = Order.Failure.STOCK
        else:
            for product in products:
                product.stock -= quantities[product.pk]
            Product.objects.bulk_update(products, ['stock'])
    if order.failure:
        order.status = Order.Status.FAILED
    else:
        order.status = Order.Status.PAID
        order.confirmed = order.total
    order.save(update_fields=['failure', 'status', 'confirmed'])
    return True
