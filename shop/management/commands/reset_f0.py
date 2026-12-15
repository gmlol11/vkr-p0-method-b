import json
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.admin.models import LogEntry
from django.contrib.sessions.models import Session
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from shop.demo_sellers import provision_demo_sellers
from shop.models import Order, PaymentControl, Product, Seller, User


class Command(BaseCommand):
    help = 'Сбрасывает данные выделенного учебного магазина и загружает F0.json.'

    def add_arguments(self, parser):
        parser.add_argument('--yes', action='store_true', help='Подтвердить удаление текущих учебных данных.')
        parser.add_argument('--layout', choices=['p2', 'w1'], default='p2', help='Разложить F0 по двум складам или только по W1.')
        parser.add_argument('--sellers', choices=['mixed', 'single'], default='mixed', help='Смешанный каталог или все товары у V1.')

    def handle(self, *args, **options):
        if not options['yes']:
            raise CommandError('Сброс удалит товары, заказы, аккаунты и сессии. Для подтверждения передайте --yes.')
        try:
            fixture = json.loads((settings.BASE_DIR / 'F0.json').read_text(encoding='utf-8'))
            payloads = []
            for item in fixture['products']:
                price = Decimal(item['price_rub'])
                if price != Decimal(item['unit_price_minor']).scaleb(-2):
                    raise ValueError(f'Несогласованная цена: {item["sku"]}')
                image = settings.BASE_DIR / item['image']
                stock_w2 = {'P-A': 3, 'P-B': 2}.get(item['sku'], 0) if options['layout'] == 'p2' else 0
                payloads.append((Product(sku=item['sku'], name=item['name'], description=item['description'],
                                         price=price, stock=item['stock'] - stock_w2, stock_w2=stock_w2),
                                 image.name, image.read_bytes()))
        except (OSError, KeyError, ValueError, ArithmeticError) as exc:
            raise CommandError(f'Не удалось прочитать данные F0: {exc}') from exc
        with transaction.atomic():
            LogEntry.objects.all().delete()
            Session.objects.all().delete()
            Order.objects.all().delete()
            PaymentControl.objects.all().delete()
            Product.objects.all().delete()
            Seller.objects.all().delete()
            User.objects.all().delete()
            sellers = provision_demo_sellers()
            for product, image_name, image_content in payloads:
                code = 'V2' if options['sellers'] == 'mixed' and product.sku in ('P-B', 'P-D') else 'V1'
                product.seller = sellers[code]
                product.image.save(image_name, ContentFile(image_content), save=False)
                product.full_clean()
                product.save()
            for item in fixture['users']:
                create = User.objects.create_superuser if item['role'] == 'admin' else User.objects.create_user
                create(email=item['email'], password=item['password'])
        self.stdout.write(self.style.SUCCESS(f'F0 загружен: {len(payloads)} товара, {len(fixture["users"]) + len(sellers)} аккаунтов.'))
