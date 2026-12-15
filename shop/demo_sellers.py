from decimal import Decimal

from django.db import transaction

from .models import Seller, User


DEMO_SELLERS = (
    ('V1', 'Бумага', '10.00', 'v1@p3.example.test', 'SellerOne!2026'),
    ('V2', 'Письмо', '12.50', 'v2@p3.example.test', 'SellerTwo!2026'),
)


@transaction.atomic
def provision_demo_sellers():
    sellers = {}
    for code, name, rate, email, password in DEMO_SELLERS:
        seller, _ = Seller.objects.select_for_update().get_or_create(
            code=code, defaults={'name': name, 'commission_rate': Decimal(rate)},
        )
        if seller.account_id is None:
            if User.objects.filter(email__iexact=email).exists():
                raise ValueError(f'Адрес {email} уже занят. Существующая учётная запись не изменена.')
            seller.account = User.objects.create_user(email=email, password=password)
            seller.save(update_fields=['account'])
        elif seller.account.email != email or seller.account.is_staff:
            raise ValueError(f'Для {code} уже назначена другая учётная запись.')
        sellers[code] = seller
    return sellers
