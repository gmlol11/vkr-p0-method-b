import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from decimal import Decimal
from http.client import HTTPException
from http.cookiejar import CookieJar
from secrets import token_urlsafe
from threading import Barrier
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPCookieProcessor, HTTPRedirectHandler, ProxyHandler, Request, build_opener
from uuid import UUID

from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.urls import reverse

from shop.models import Account, Order, Product, Seller

GROUPS = [('P2-WARM', 2)] + [(f'P2-R{index:02}', 8) for index in range(1, 11)]
CONTACTS = {'recipient': 'Анна Тестовая', 'phone': '+79990000001', 'address': 'Тестоград, Тестовая улица, дом 1'}
REJECTION = b'data-checkout-result="insufficient_stock"'


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class BrowserSession:
    def __init__(self, origin):
        self.origin = origin
        self.client = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()), NoRedirect())

    def request(self, path, fields=None):
        data = urlencode(fields).encode() if fields is not None else None
        request = Request(self.origin + path, data=data, headers={'Connection': 'close'})
        try:
            response = self.client.open(request, timeout=10)
        except HTTPError as error:
            response = error
        with response:
            return response.status, response.headers, response.read()


def form_value(body, name):
    match = re.search(rb'name="' + name.encode() + rb'" value="([^"]+)"', body)
    if not match:
        raise CommandError(f'Не найдено поле формы {name}; проверьте работающий магазин и подготовку корзины.')
    return match[1].decode()


def expect(actual, expected, phase):
    if actual != expected:
        raise CommandError(f'{phase}: HTTP {actual}, ожидался {expected}.')


@dataclass
class Participant:
    email: str
    session: BrowserSession
    fields: dict


def prepare_participant(origin, sku, email, password):
    session = BrowserSession(origin)
    login_path = reverse('login')
    status, _, body = session.request(login_path)
    expect(status, 200, 'Форма входа')
    status, _, _ = session.request(login_path, {
        'username': email, 'password': password, 'csrfmiddlewaretoken': form_value(body, 'csrfmiddlewaretoken'),
    })
    expect(status, 302, 'Вход')
    status, _, body = session.request(reverse('product', args=[sku]))
    expect(status, 200, 'Карточка товара')
    status, _, _ = session.request(reverse('cart_add', args=[sku]), {
        'quantity': 1, 'csrfmiddlewaretoken': form_value(body, 'csrfmiddlewaretoken'),
    })
    expect(status, 302, 'Добавление в корзину')
    status, _, body = session.request(reverse('checkout'))
    expect(status, 200, 'Форма оформления')
    fields = {**CONTACTS, 'csrfmiddlewaretoken': form_value(body, 'csrfmiddlewaretoken'), 'quote': form_value(body, 'quote')}
    return Participant(email, session, fields)


def order_number(location):
    match = re.fullmatch(r'/orders/([a-f0-9-]{36})/', location or '')
    try:
        return UUID(match[1]) if match else None
    except ValueError:
        return None


@dataclass
class Result:
    email: str
    elapsed_ms: float
    kind: str
    number: UUID | None = None


def submit_participant(participant, barrier):
    barrier.wait()
    started = monotonic()
    try:
        status, headers, body = participant.session.request(reverse('checkout'), participant.fields)
    except (URLError, OSError, HTTPException):
        return Result(participant.email, (monotonic() - started) * 1000, 'transport_error')
    elapsed = (monotonic() - started) * 1000
    number = order_number(headers.get('Location')) if status == 302 else None
    if number:
        return Result(participant.email, elapsed, 'accepted', number)
    if status == 200 and REJECTION in body:
        return Result(participant.email, elapsed, 'insufficient_stock')
    return Result(participant.email, elapsed, f'unexpected_http_{status}')


def create_fixture():
    password = token_urlsafe(22)
    encoded = make_password(password)
    accounts = {sku: [f'{sku.lower()}-{index + 1}@p2.example.test' for index in range(size)] for sku, size in GROUPS}
    emails = [email for participants in accounts.values() for email in participants]
    with transaction.atomic():
        image = Product.objects.filter(sku='P-A').values_list('image', flat=True).first()
        if not image:
            raise CommandError('Сначала загрузите учебный F0 в отдельную базу.')
        if Product.objects.filter(sku__in=accounts).exists() or Account.objects.filter(email__in=emails).exists():
            raise CommandError('Нагрузочные данные уже существуют. Для нового измерения сбросьте отдельную копию F0.')
        seller = Seller.objects.get(code='V1')
        Product.objects.bulk_create([
            Product(sku=sku, seller=seller, name=sku, description='Товар для замера P2', image=image, price=Decimal('100.00'), stock=0, stock_w2=1)
            for sku in accounts
        ])
        Account.objects.bulk_create([Account(email=email, password=encoded) for email in emails])
    return accounts, password


def verify_group(sku, results):
    winners = [result for result in results if result.kind == 'accepted']
    product = Product.objects.get(sku=sku)
    orders = Order.objects.filter(lines__product=product).select_related('buyer').prefetch_related('lines')
    orders = list(orders)
    if (len(winners) != 1 or sum(result.kind == 'insufficient_stock' for result in results) != len(results) - 1
            or len(orders) != 1 or (product.stock, product.reserved, product.stock_w2, product.reserved_w2) != (0, 0, 1, 1)):
        return False
    order = orders[0]
    lines = list(order.lines.all())
    return (order.number == winners[0].number and order.buyer.email == winners[0].email and order.total == Decimal('100.00')
            and order.status == Order.Status.PENDING and len(lines) == 1 and lines[0].product_id == product.pk
            and (lines[0].quantity, lines[0].allocated_w2) == (1, 1))


class Command(BaseCommand):
    help = 'Измеряет конкурентное подтверждение P2 через HTTP только на отдельной локальной копии.'

    def add_arguments(self, parser):
        parser.add_argument('--base-url', default='http://127.0.0.1:8000')
        parser.add_argument('--confirm-isolated', action='store_true')

    def handle(self, *args, **options):
        origin = options['base_url'].rstrip('/')
        target = urlsplit(origin)
        if (not options['confirm_isolated'] or target.scheme != 'http' or target.hostname not in ('127.0.0.1', 'localhost', '::1')
                or target.path or target.query or target.fragment or target.username is not None):
            raise CommandError('Укажите --confirm-isolated и локальный HTTP origin отдельной копии P2.')
        accounts, password = create_fixture()
        self.stdout.write('Подготовка 82 независимых сеансов; вход и заполнение корзин не измеряются.')
        batches = {sku: [prepare_participant(origin, sku, email, password) for email in accounts[sku]] for sku, _ in GROUPS}
        scheduled = {}
        with ThreadPoolExecutor(max_workers=82) as workers:
            start = monotonic() + 0.1
            for index, (sku, size) in enumerate(GROUPS):
                barrier = Barrier(size + 1)
                scheduled[sku] = [workers.submit(submit_participant, participant, barrier) for participant in batches[sku]]
                sleep(max(0, start + index * 3 - monotonic()))
                barrier.wait()
            sleep(max(0, start + 33 - monotonic()))
        passed = True
        measured = []
        for sku, _ in GROUPS:
            results = [future.result() for future in scheduled[sku]]
            valid = verify_group(sku, results)
            passed = passed and valid
            samples = ', '.join(f'{result.kind}: {result.elapsed_ms:.1f}' for result in results)
            self.stdout.write(f'{sku} [{"OK" if valid else "FAIL"}], мс: {samples}')
            if sku != 'P2-WARM':
                measured.extend(results)
        p95 = sorted(result.elapsed_ms for result in measured)[75]
        technical = sum(result.kind not in ('accepted', 'insufficient_stock') for result in measured)
        self.stdout.write(f'Основное окно: {len(measured)} ответов; p95={p95:.1f} мс; технических ошибок: {technical}.')
        if not passed or technical or p95 > 1500:
            raise CommandError('Критерии конкурентного оформления P2 не выполнены.')
