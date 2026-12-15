from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError

from shop.demo_sellers import provision_demo_sellers


class Command(BaseCommand):
    help = 'Добавляет входы учебных продавцов, не меняя товары, заказы и ставки.'

    def handle(self, *args, **options):
        try:
            provision_demo_sellers()
        except (ValueError, IntegrityError) as exc:
            raise CommandError(f'Учебные входы не созданы: {exc}') from exc
        self.stdout.write('Учебные продавцы V1 и V2 доступны.')
