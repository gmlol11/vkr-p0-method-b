from dataclasses import dataclass
from decimal import Decimal
from uuid import uuid4

from django.core import signing

from .models import Product

CART = 'cart'
REVISION = 'cart_revision'
QUOTE_SALT = 'shop.checkout.v1'
ZERO = Decimal('0.00')


@dataclass
class Row:
    product: Product
    quantity: int

    @property
    def subtotal(self):
        return self.product.price * self.quantity

    @property
    def shortage(self):
        return self.quantity > self.product.available


def navigation(request):
    return {'cart_count': sum(request.session.get(CART, {}).values())}


def quantities(session):
    return session.get(CART, {}).copy()


def store(session, contents):
    session[CART] = contents
    session[REVISION] = uuid4().hex


def rows_for(contents, *, lock=False):
    products = Product.objects.filter(pk__in=contents).order_by('pk')
    if lock:
        products = products.select_for_update()
    else:
        products = products.select_related('seller')
    return [Row(product, contents[str(product.pk)]) for product in products]


def summary(rows):
    return {
        'rows': rows, 'total': sum((row.subtotal for row in rows), ZERO),
        'shortage': any(row.shortage for row in rows),
    }


def quote_data(revision, rows, buyer_id):
    return [revision, buyer_id, [[row.product.pk, row.quantity, str(row.product.price), row.product.seller_id]
                                 for row in rows]]


def quote(revision, rows, buyer_id):
    return signing.dumps(quote_data(revision, rows, buyer_id), salt=QUOTE_SALT)


def matches(token, revision, rows, buyer_id):
    try:
        return signing.loads(token, salt=QUOTE_SALT) == quote_data(revision, rows, buyer_id)
    except signing.BadSignature:
        return False
