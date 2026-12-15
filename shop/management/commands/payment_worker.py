from time import sleep

from django.core.management.base import BaseCommand

from shop.models import PaymentControl, PaymentEvent
from shop.services import process_next_payment


class Command(BaseCommand):
    help = 'Запускает обработку учебных платежей или управляет её паузой в текущей БД.'

    def add_arguments(self, parser):
        parser.add_argument('action', choices=['run', 'pause', 'resume', 'status'])

    def handle(self, *args, **options):
        action = options['action']
        if action != 'run':
            if action in ('pause', 'resume'):
                PaymentControl.objects.update_or_create(pk=1, defaults={'paused': action == 'pause'})
            paused = PaymentControl.objects.filter(pk=1, paused=True).exists()
            queued = PaymentEvent.objects.filter(queued=True).count()
            self.stdout.write(f'Пауза: {"да" if paused else "нет"}. В очереди: {queued}.')
            return
        self.stdout.write('Обработчик учебной оплаты запущен. Остановка: Ctrl+C.')
        try:
            while True:
                event_id = process_next_payment()
                if event_id is None:
                    sleep(0.25)
                else:
                    self.stdout.write(f'Обработано событие: {event_id}')
        except KeyboardInterrupt:
            self.stdout.write('Обработчик остановлен.')
