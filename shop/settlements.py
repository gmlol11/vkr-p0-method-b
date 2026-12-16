from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP, localcontext


ZERO = Decimal('0.00')


@dataclass(frozen=True)
class Settlement:
    paid: Decimal = ZERO
    refunded: Decimal = ZERO
    base: Decimal = ZERO
    commission: Decimal = ZERO
    payable: Decimal = ZERO


def calculate_settlement(*, paid, rate, lines, commission_cap=None):
    if not paid:
        return Settlement()
    with localcontext() as context:
        context.prec = 50
        original = ZERO
        refunded = ZERO
        for line in lines:
            original += line.price * line.quantity
            refunded += line.price * line.returned
        base = original - refunded
        commission = (base * rate / 100).quantize(ZERO, rounding=ROUND_HALF_UP)
        if commission_cap is not None:
            commission = min(commission, commission_cap)
        return Settlement(original, refunded, base, commission, base - commission)
