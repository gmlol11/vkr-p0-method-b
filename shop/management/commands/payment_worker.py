from time import sleep

from django.core.management.base import BaseCommand
from django.db import OperationalError, close_old_connections, connection

from shop.services import process_next_payment


class Command(BaseCommand):
    help = 'Обрабатывает долговечную очередь учебной оплаты. Остановка: Ctrl+C.'

    def handle(self, *args, **options):
        self.stdout.write('Обработчик учебной оплаты запущен.')
        try:
            while True:
                close_old_connections()
                try:
                    if not process_next_payment():
                        sleep(0.25)
                except OperationalError as error:
                    self.stderr.write(f'PostgreSQL недоступен; повтор через секунду: {error}')
                    connection.close()
                    sleep(1)
        except KeyboardInterrupt:
            self.stdout.write('Обработчик остановлен.')
