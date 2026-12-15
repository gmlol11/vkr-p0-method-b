import json
import shutil
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.sessions.models import Session
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from shop.models import Account, Order, Product


class Command(BaseCommand):
    help = 'Явно сбрасывает магазин и все сессии до учебного F0 (только для отдельной базы P0).'

    def add_arguments(self, parser):
        parser.add_argument('--confirm', action='store_true', help='Подтвердить удаление текущих данных.')

    def handle(self, *args, **options):
        if not options['confirm']:
            raise CommandError('Для сброса отдельной учебной базы укажите --confirm.')
        fixture = json.loads((settings.BASE_DIR / 'F0.json').read_text(encoding='utf-8'))
        products = []
        for row in fixture['products']:
            source = settings.BASE_DIR / row['image']
            if not source.is_file():
                raise CommandError(f'Отсутствует изображение: {row["image"]}')
            price = Decimal(row['price_rub'])
            if price * 100 != row['unit_price_minor']:
                raise CommandError(f'Несогласованная цена F0: {row["sku"]}')
            relative_image = Path('f0') / source.name
            products.append((source, relative_image, Product(
                sku=row['sku'], name=row['name'], description=row['description'],
                image=relative_image.as_posix(), price=price, stock=row['stock'],
            )))
        (settings.MEDIA_ROOT / 'f0').mkdir(parents=True, exist_ok=True)
        for source, relative_image, _ in products:
            shutil.copyfile(source, settings.MEDIA_ROOT / relative_image)
        with transaction.atomic():
            Session.objects.all().delete()
            Order.objects.all().delete()
            Product.objects.all().delete()
            Account.objects.all().delete()
            Product.objects.bulk_create([product for _, _, product in products])
            for row in fixture['users']:
                create = Account.objects.create_superuser if row['role'] == 'admin' else Account.objects.create_user
                create(email=row['email'], password=row['password'])
        self.stdout.write(self.style.SUCCESS('F0 загружен: товары и аккаунты восстановлены, заказы и сессии очищены.'))
