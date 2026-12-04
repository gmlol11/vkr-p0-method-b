from dataclasses import dataclass

from .models import Product

CART_KEY = 'cart'


@dataclass(frozen=True)
class CartLine:
    sku: str
    quantity: int
    product: Product | None

    @property
    def subtotal(self):
        return self.quantity * self.product.unit_price_minor if self.product else 0

    @property
    def unavailable(self):
        return not self.product or self.quantity > self.product.stock


@dataclass(frozen=True)
class Cart:
    lines: list[CartLine]

    @property
    def total(self):
        return sum(line.subtotal for line in self.lines)

    @property
    def available(self):
        return bool(self.lines) and not any(line.unavailable for line in self.lines)

    @property
    def prices(self):
        return [[line.sku, line.quantity, line.product.unit_price_minor if line.product else None]
                for line in self.lines]


def contents(request):
    return request.session.get(CART_KEY, {})


def load_cart(items, *, lock=False):
    catalog = Product.objects.filter(sku__in=items).order_by('pk')
    if lock:
        catalog = catalog.select_for_update()
    products = {product.sku: product for product in catalog}
    return Cart([CartLine(sku, quantity, products.get(sku)) for sku, quantity in sorted(items.items())])


def cart_badge(request):
    return {'cart_count': sum(contents(request).values())}
