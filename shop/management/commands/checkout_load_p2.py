import json
import math
import os
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from decimal import Decimal
from http.client import HTTPConnection, HTTPException
from threading import Barrier, BrokenBarrierError
from time import perf_counter, sleep
from urllib.parse import urlencode
from uuid import uuid4

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections, transaction
from django.test import Client
from django.urls import reverse

from shop import cart
from shop.models import Order, OrderLine, Product, User

CHECKOUT_PATH = '/checkout/'
STOCK_REJECTION = b'data-checkout-error="shortage"'


@dataclass
class Checkout:
    cookie: str
    payload: bytes


def exchange(port, method, cookie, payload=None):
    connection = HTTPConnection('127.0.0.1', port, timeout=8)
    headers = {'Cookie': cookie}
    if payload is not None:
        headers.update({'Content-Type': 'application/x-www-form-urlencoded', 'Origin': f'http://127.0.0.1:{port}'})
    try:
        connection.request(method, CHECKOUT_PATH, body=payload, headers=headers)
        response = connection.getresponse()
        return response.status, response.headers, response.read()
    finally:
        connection.close()


def prepare(port, product, user, contacts):
    client = Client()
    client.force_login(user)
    session = client.session
    cart.store(session, {str(product.pk): 1})
    session.save()
    cookies = client.cookies
    morsel = cookies[settings.SESSION_COOKIE_NAME]
    session_cookie = f'{morsel.key}={morsel.coded_value}'
    status, headers, body = exchange(port, 'GET', session_cookie)
    if status != 200 or b'data-checkout-error=' in body:
        raise CommandError(f'{product.sku}: форма оформления недоступна ({status}). Проверьте БД, сервер и секрет.')
    for header in headers.get_all('Set-Cookie', []):
        cookies.load(header)
    fields = {}
    for field in ('quote', 'csrfmiddlewaretoken'):
        match = re.search(rb'name="' + field.encode() + rb'"\s+value="([^"]+)"', body)
        if match is None:
            raise CommandError(f'{product.sku}: форма не содержит {field}.')
        fields[field] = match[1].decode('ascii')
    cookie = '; '.join(f'{name}={morsel.coded_value}' for name, morsel in cookies.items())
    return Checkout(cookie, urlencode({**contacts, **fields}).encode('ascii'))


def submit(port, checkout, barrier):
    try:
        barrier.wait(timeout=8)
    except BrokenBarrierError:
        return 'error', 0.0
    started = perf_counter()
    try:
        status, headers, body = exchange(port, 'POST', checkout.cookie, checkout.payload)
    except (OSError, HTTPException):
        return 'error', (perf_counter() - started) * 1000
    elapsed = (perf_counter() - started) * 1000
    if status == 302 and re.fullmatch(r'/orders/[a-f0-9-]{36}/', headers.get('Location', '')):
        return 'accepted', elapsed
    if status == 200 and STOCK_REJECTION in body:
        return 'shortage', elapsed
    return 'error', elapsed


class Command(BaseCommand):
    help = 'Подготавливает и измеряет оформление P2. Только локальная изолированная копия.'

    def add_arguments(self, parser):
        parser.add_argument('--port', type=int, default=8000)
        parser.add_argument('--isolated', action='store_true', help='Подтвердить работу с одноразовой учебной БД.')

    def handle(self, *args, **options):
        if not options['isolated'] or not os.environ.get('DJANGO_SECRET_KEY'):
            raise CommandError('Используйте --isolated и одинаковый DJANGO_SECRET_KEY у сервера и команды.')
        port = options['port']
        if not 1 <= port <= 65535:
            raise CommandError('Некорректный порт.')
        if reverse('checkout') != CHECKOUT_PATH:
            raise CommandError('Изменился маршрут оформления.')
        skus = ['P2-WARM', *(f'P2-R{number:02}' for number in range(1, 11))]
        fixture = json.loads((settings.BASE_DIR / 'F0.json').read_text(encoding='utf-8'))
        contact = fixture['contacts']['K1']
        contacts = {'recipient': contact['name'], 'phone': contact['phone'], 'address': contact['address']}
        example = Product.objects.filter(sku='P-A').values('image', 'seller_id').first()
        if not example or not example['image']:
            raise CommandError('Сначала загрузите F0 в изолированную БД.')
        if Product.objects.filter(sku__in=skus).exists():
            raise CommandError('Учебные SKU уже существуют. Начните с чистой копии F0.')
        alias = f'p2-{uuid4().hex}'
        password = make_password(f'Synthetic-{alias}')
        with transaction.atomic():
            products = Product.objects.bulk_create([
                Product(sku=sku, name=sku, description='Учебное оформление P2', **example,
                        price=Decimal('100.00'), stock=0, stock_w2=1) for sku in skus
            ])
            users = iter(User.objects.bulk_create([
                User(email=f'{alias}-{index}@p2.example.test', password=password) for index in range(82)
            ]))
        groups = []
        try:
            for index, product in enumerate(products):
                groups.append([prepare(port, product, next(users), contacts) for _ in range(2 if index == 0 else 8)])
        except (OSError, HTTPException) as exc:
            raise CommandError(f'Не удалось подготовить локальные HTTP-сеансы: {exc}') from exc
        close_old_connections()
        with ThreadPoolExecutor(max_workers=82) as pool:
            def dispatch(group):
                barrier = Barrier(len(group))
                return [pool.submit(submit, port, checkout, barrier) for checkout in group]

            warm_start = perf_counter()
            futures = [dispatch(groups[0])]
            main_start = warm_start + 3
            for index, group in enumerate(groups[1:]):
                sleep(max(0, main_start + 3 * index - perf_counter()))
                futures.append(dispatch(group))
            sleep(max(0, main_start + 30 - perf_counter()))
            runs = [[future.result() for future in group] for group in futures]

        valid = True
        for product, run in zip(products, runs):
            kinds = [kind for kind, _ in run]
            product.refresh_from_db()
            lines = list(OrderLine.objects.filter(product=product).select_related('order'))
            inventory_ok = (product.stock, product.reserved, product.stock_w2, product.reserved_w2) == (0, 0, 1, 1)
            order_ok = (len(lines) == 1 and lines[0].quantity == lines[0].quantity_w2 == 1
                        and lines[0].order.state == Order.State.PENDING and lines[0].order.paid_amount == 0)
            valid &= kinds.count('accepted') == 1 and kinds.count('shortage') == len(run) - 1 and inventory_ok and order_ok
            self.stdout.write(f'{product.sku}: принято {kinds.count("accepted")}, отказов {kinds.count("shortage")}, '
                              f'ошибок {kinds.count("error")}, резерв W2 {product.reserved_w2}.')
        measured = [result for group in runs[1:] for result in group]
        times = sorted(elapsed for _, elapsed in measured)
        p95 = times[math.ceil(0.95 * len(times)) - 1]
        errors = sum(kind == 'error' for kind, _ in measured)
        self.stdout.write(f'Без прогрева: {len(times)} ответов, p95={p95:.1f} мс, технических ошибок={errors}.')
        if not valid or errors or p95 > 1500 or Order.objects.filter(owner__email__startswith=alias).count() != 11:
            raise CommandError('Нагрузочная проверка P2 не пройдена.')
