from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from shop.demo_sellers import install_demo_sellers


class Command(BaseCommand):
    help = 'Готовит учебные кабинеты V1 и V2 без изменения товаров, заказов и существующих ставок.'

    def add_arguments(self, parser):
        parser.add_argument('--confirm-demo', action='store_true')

    def handle(self, *args, **options):
        if not options['confirm_demo']:
            raise CommandError('Подтвердите создание аккаунтов с учебными паролями: --confirm-demo.')
        with transaction.atomic():
            install_demo_sellers()
        self.stdout.write(self.style.SUCCESS('Учебные кабинеты V1 и V2 готовы.'))
