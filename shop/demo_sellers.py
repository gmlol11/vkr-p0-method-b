from decimal import Decimal

from django.core.management.base import CommandError

from .models import Account, Seller


def install_demo_sellers():
    entries = (
        ('V1', 'Бумага', '10.00', 'v1@p3.example.test', 'SellerOne!2026'),
        ('V2', 'Письмо', '12.50', 'v2@p3.example.test', 'SellerTwo!2026'),
    )
    sellers = {}
    for code, name, rate, email, password in entries:
        seller, _ = Seller.objects.get_or_create(code=code, defaults={'name': name, 'rate': Decimal(rate)})
        if seller.account_id is None:
            if Account.objects.filter(email=email).exists():
                raise CommandError(f'Адрес {email} уже занят: существующий аккаунт не будет привязан к продавцу.')
            seller.account = Account.objects.create_user(email=email, password=password)
            seller.save(update_fields=['account'])
        sellers[code] = seller
    return sellers
