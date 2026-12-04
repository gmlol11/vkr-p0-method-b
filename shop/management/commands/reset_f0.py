import json
from decimal import Decimal
from pathlib import PurePosixPath

from django.conf import settings
from django.contrib.sessions.models import Session
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from shop.models import Account, Order, Product


class Command(BaseCommand):
    help = 'Заменить данные учебного магазина содержимым F0.json.'

    def add_arguments(self, parser):
        parser.add_argument('--yes', action='store_true', help='Подтвердить удаление текущих учебных данных.')

    def handle(self, *args, **options):
        if not options['yes']:
            raise CommandError('Команда удаляет заказы, товары, аккаунты и сеансы. Для подтверждения добавьте --yes.')
        try:
            fixture = json.loads((settings.BASE_DIR / 'F0.json').read_text(encoding='utf-8'))
            if fixture['id'] != 'F0' or fixture['currency'] != 'RUB' or fixture['orders'] or not fixture['cart_empty']:
                raise ValueError('Ожидается исходный F0 с пустыми заказами и корзинами')
            products = [self.fixture_product(item) for item in fixture['products']]
            users = fixture['users']
            if not all(user['role'] in ('admin', 'buyer') and user['email'] and user['password'] for user in users):
                raise ValueError('Некорректные учётные записи F0')
        except (OSError, KeyError, ValueError, ArithmeticError) as error:
            raise CommandError(f'Не удалось прочитать F0: {error}') from error

        with transaction.atomic():
            Session.objects.all().delete()
            Order.objects.all().delete()
            Product.objects.all().delete()
            Account.objects.all().delete()
            Product.objects.bulk_create(products)
            for user in users:
                create = Account.objects.create_superuser if user['role'] == 'admin' else Account.objects.create_user
                create(email=user['email'], password=user['password'])
        self.stdout.write(self.style.SUCCESS(f'{fixture["version"]}: товары — {len(products)}, аккаунты — {len(users)}.'))

    @staticmethod
    def fixture_product(item):
        image = PurePosixPath(item['image'])
        if image.parent != PurePosixPath('assets') or not (settings.BASE_DIR / image).is_file():
            raise ValueError(f'Не найдено локальное изображение: {image}')
        price, stock = item['unit_price_minor'], item['stock']
        if (type(price) is not int or price <= 0 or Decimal(item['price_rub']) * 100 != price
                or type(stock) is not int or stock < 0):
            raise ValueError(f'Некорректная цена или остаток: {item["sku"]}')
        return Product(sku=item['sku'], name=item['name'], description=item['description'],
                       fixture_image=str(image), unit_price_minor=price, stock=stock)
