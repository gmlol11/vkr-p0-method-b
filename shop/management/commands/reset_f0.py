import json
import shutil
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.sessions.models import Session
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from shop.demo_sellers import install_demo_sellers
from shop.models import Account, Order, PaymentControl, Product, Seller


class Command(BaseCommand):
    help = 'Явно сбрасывает магазин и все сессии до учебного F0 (только для отдельной учебной базы).'

    def add_arguments(self, parser):
        parser.add_argument('--confirm', action='store_true', help='Подтвердить удаление текущих данных.')
        parser.add_argument('--layout', choices=['single', 'split'], default='single',
                            help='single: F0 только на W1; split: двухскладской набор P2.')
        parser.add_argument('--sellers', choices=['single', 'mixed'], default='single',
                            help='single: все товары V1; mixed: P-B и P-D у V2.')

    def handle(self, *args, **options):
        if not options['confirm']:
            raise CommandError('Для сброса отдельной учебной базы укажите --confirm.')
        fixture = json.loads((settings.BASE_DIR / 'F0.json').read_text(encoding='utf-8'))
        products = []
        second_warehouse = {'P-A': 3, 'P-B': 2} if options['layout'] == 'split' else {}
        for row in fixture['products']:
            source = settings.BASE_DIR / row['image']
            if not source.is_file():
                raise CommandError(f'Отсутствует изображение: {row["image"]}')
            price = Decimal(row['price_rub'])
            if price * 100 != row['unit_price_minor']:
                raise CommandError(f'Несогласованная цена F0: {row["sku"]}')
            relative_image = Path('f0') / source.name
            stock_w2 = second_warehouse.get(row['sku'], 0)
            products.append((source, relative_image, Product(
                sku=row['sku'], name=row['name'], description=row['description'],
                image=relative_image.as_posix(), price=price, stock=row['stock'] - stock_w2, stock_w2=stock_w2,
            )))
        (settings.MEDIA_ROOT / 'f0').mkdir(parents=True, exist_ok=True)
        for source, relative_image, _ in products:
            shutil.copyfile(source, settings.MEDIA_ROOT / relative_image)
        with transaction.atomic():
            Session.objects.all().delete()
            Order.objects.all().delete()
            PaymentControl.objects.all().delete()
            Product.objects.all().delete()
            Seller.objects.all().delete()
            Account.objects.all().delete()
            sellers = install_demo_sellers()
            for _, _, product in products:
                use_v2 = options['sellers'] == 'mixed' and product.sku in ('P-B', 'P-D')
                product.seller = sellers['V2' if use_v2 else 'V1']
            Product.objects.bulk_create([product for _, _, product in products])
            for row in fixture['users']:
                create = Account.objects.create_superuser if row['role'] == 'admin' else Account.objects.create_user
                create(email=row['email'], password=row['password'])
        layout = options['layout']
        seller_layout = options['sellers']
        self.stdout.write(self.style.SUCCESS(f'F0 ({layout}, {seller_layout}) загружен: товары и аккаунты восстановлены, заказы и сессии очищены.'))
