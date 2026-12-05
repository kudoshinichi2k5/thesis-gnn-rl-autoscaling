"""
locustfile.py - driver luồng đến MỞ cho phiên đối chứng, ghi TỪNG request phía client.

Một user Locust duy nhất phát lại trace của phiên (session_trace.build_session_trace) theo thời gian
thực: mỗi session bắt đầu đúng thời điểm đã lên lịch trong greenlet riêng, không chờ request trước
(luồng mở). Hành vi của một session (trang chủ + K hành động, think time, tỉ lệ hành động, form
checkout) giống hệt driver của dataset (load-testing/locustfile.py) để tải giữa hai bên tương đương.

Chạy (run-session.sh gọi):
    SESSION_SPEC=session-v1.json OUT_DIR=... locust -f locustfile.py --headless --users 1 \
        --spawn-rate 1 --run-time <duration+drain>s --host http://...
Env: SESSION_SPEC, OUT_DIR, MAX_CONCURRENT (400, như dataset): giới hạn số session đang chạy để bảo
     vệ loadgen 1 vCPU; arrival vượt giới hạn bị BỎ và đếm trong driver_report.json.

Kết quả trong OUT_DIR:
    arrival_trace.csv, designed_rate.csv, trace_meta.json   trace đã phát (session_trace.write_trace)
    requests.csv      mỗi request một dòng: thời điểm bắt đầu/kết thúc (epoch), độ trễ, mã HTTP, lỗi
    driver_report.json  thời điểm bắt đầu trace, số session đã lên lịch/đã phát/bị bỏ, số request
"""
import csv
import json
import os
import random
import time
from datetime import datetime

import gevent
from gevent.pool import Pool
from locust import HttpUser, constant, events, task
from locust.clients import HttpSession

import arrival_models as am
import session_trace as st

SPEC = st.load_spec(os.environ.get('SESSION_SPEC', 'session-v1.json'))
OUT_DIR = os.environ.get('OUT_DIR', os.path.join('results', 'adhoc'))
MAX_CONCURRENT = int(os.environ.get('MAX_CONCURRENT', 400))
SEED = int(SPEC['seed'])
THINK = float(SPEC['session']['think_mean_sec'])

# Giống load-testing/locustfile.py
PRODUCT_IDS = ('0PUK6V6EV0', '1YMWWN1N4O', '2ZYFJ3GM2N', '66VCHSJNUP', '6E92ZMYYFZ',
               '9SIQT8TOJO', 'L9ECAV7KIM', 'LS4PSXUNUM', 'OLJCESPC7Z')
CURRENCIES = ('USD', 'EUR', 'CAD', 'JPY', 'GBP', 'TRY')
ACTIONS = (('browse', 12), ('product', 7), ('view_cart', 3), ('add', 3), ('checkout', 1), ('currency', 1))
CHECKOUT_FORM = {
    'email': 'math-shopper@example.com', 'street_address': '1600 Amphitheatre Parkway', 'zip_code': '94043',
    'city': 'Mountain View', 'state': 'CA', 'country': 'United States',
    'credit_card_number': '4111111111111111',  # số Visa thử nghiệm, qua được Luhn
    'credit_card_expiration_month': '12',
    'credit_card_expiration_year': str(datetime.now().year + 2), 'credit_card_cvv': '672',
}

REQUEST_FIELDS = ['request_id', 'session_source', 'phase', 'endpoint', 't_start', 't_end',
                  'latency_ms', 'status', 'ok', 'error']
STATS = {'planned': 0, 'started': 0, 'dropped': 0, 'sessions_completed': 0, 'sessions_failed': 0,
         'requests_completed': 0, 'requests_censored': 0, 'max_in_flight': 0}
LOG = None
REPORT_WRITTEN = False


class RequestLog:
    """Ghi requests.csv; request còn dang dở khi phiên kết thúc được ghi với error=censored."""

    def __init__(self, directory):
        os.makedirs(directory, exist_ok=True)
        self.stream = open(os.path.join(directory, 'requests.csv'), 'x', newline='', encoding='utf-8')
        self.writer = csv.DictWriter(self.stream, fieldnames=REQUEST_FIELDS)
        self.writer.writeheader()
        self.open = {}
        self.next_id = 0
        self.last_flush = time.monotonic()

    def begin(self, source, phase, endpoint):
        self.next_id += 1
        self.open[self.next_id] = dict(request_id=self.next_id, session_source=source, phase=phase,
                                       endpoint=endpoint, t_start=time.time(), t_end='', latency_ms='',
                                       status='', ok='', error='')
        return self.next_id, time.monotonic()

    def finish(self, request_id, started, response=None, error=None):
        row = self.open.pop(request_id)
        status = int(getattr(response, 'status_code', 0) or 0)
        transport = error or getattr(response, 'error', None)
        ok = transport is None and 0 < status < 400
        row.update(t_end=time.time(), latency_ms=round((time.monotonic() - started) * 1000, 3),
                   status=status, ok=int(ok),
                   error='' if ok else (type(transport).__name__ if transport is not None
                                        else f'HTTP_{status}'))
        self.writer.writerow(row)
        STATS['requests_completed'] += 1
        if time.monotonic() - self.last_flush > 5:
            self.stream.flush()
            self.last_flush = time.monotonic()

    def close(self):
        for row in self.open.values():
            row.update(error='censored')
            self.writer.writerow(row)
        STATS['requests_censored'] = len(self.open)
        self.open.clear()
        self.stream.close()


class Client:
    """Một người mua với cookie (shop_session-id) và giỏ hàng riêng."""

    def __init__(self, user, rng, source, phase):
        self.http = HttpSession(base_url=user.host, request_event=user.environment.events.request, user=user)
        self.rng, self.source, self.phase = rng, source, phase
        self.cart_has_items = False

    def request(self, method, path, name, **kwargs):
        request_id, started = LOG.begin(self.source, self.phase, name)
        try:
            response = self.http.request(method, path, name=name, **kwargs)
        except Exception as exc:
            LOG.finish(request_id, started, error=exc)
            raise
        LOG.finish(request_id, started, response=response)
        return response

    def do(self, action):
        rng = self.rng
        if action == 'browse':
            self.request('GET', '/', name='GET /')
        elif action == 'product':
            self.request('GET', f'/product/{rng.choice(PRODUCT_IDS)}', name='GET /product/[id]')
        elif action == 'view_cart':
            self.request('GET', '/cart', name='GET /cart')
        elif action == 'add':
            r = self.request('POST', '/cart', data={'product_id': rng.choice(PRODUCT_IDS), 'quantity': 1},
                             name='POST /cart')
            self.cart_has_items = self.cart_has_items or 0 < r.status_code < 400
        elif action == 'checkout':
            if not self.cart_has_items:            # checkout giỏ rỗng không phải request thật
                return self.do('add')
            self.request('POST', '/cart/checkout', data=CHECKOUT_FORM, name='POST /cart/checkout')
            self.cart_has_items = False
        elif action == 'currency':
            self.request('POST', '/setCurrency', data={'currency_code': rng.choice(CURRENCIES)},
                         name='POST /setCurrency')

    def random_action(self):
        names, weights = zip(*ACTIONS)
        return self.rng.choices(names, weights=weights)[0]


class SessionDriver(HttpUser):
    """Đúng một instance (--users 1): phát lại trace của phiên theo thời gian thực."""
    wait_time = constant(0)

    def _session(self, ev):
        client = Client(self, random.Random(SEED * 1_000_003 + ev['source']), ev['source'], ev['phase'])
        try:
            client.do('browse')
            for _ in range(ev['size']):            # K ~ Geometric hành động
                gevent.sleep(am.exponential(client.rng, THINK))
                client.do(client.random_action())
            STATS['sessions_completed'] += 1
        except Exception:
            STATS['sessions_failed'] += 1
        finally:
            client.http.close()

    def on_stop(self):
        if hasattr(self, 'pool'):
            self.pool.kill(block=True)

    @task
    def drive(self):
        global LOG
        if LOG is not None:
            raise RuntimeError('mỗi tiến trình chỉ được có một driver')
        trace = st.build_session_trace(SPEC)
        meta = st.write_trace(trace, OUT_DIR)
        LOG = RequestLog(OUT_DIR)
        pool = self.pool = Pool(MAX_CONCURRENT)
        t0 = time.monotonic()
        STATS.update(trace_start_epoch=time.time(), trace_sha256=meta['trace_sha256'],
                     session_id=SPEC['session_id'], duration=trace['duration'],
                     evaluation_window=trace['evaluation_window'], max_concurrent=MAX_CONCURRENT)
        with open(os.path.join(OUT_DIR, 'driver_started.json'), 'w') as f:
            json.dump({k: STATS[k] for k in ('trace_start_epoch', 'trace_sha256', 'session_id')}, f)
        for ev in trace['events']:
            delay = ev['t'] - (time.monotonic() - t0)
            if delay > 0:
                gevent.sleep(delay)
            STATS['planned'] += 1
            if pool.full():
                STATS['dropped'] += 1
                continue
            STATS['started'] += 1
            pool.spawn(self._session, ev)
            STATS['max_in_flight'] = max(STATS['max_in_flight'], len(pool))
        STATS['trace_end_epoch'] = STATS['trace_start_epoch'] + trace['duration']
        while True:                                # hết trace: chờ --run-time dừng phiên (drain)
            gevent.sleep(30)


@events.test_stop.add_listener
def _report(environment, **_):
    global REPORT_WRITTEN
    if REPORT_WRITTEN:
        return
    REPORT_WRITTEN = True
    if LOG is not None:
        LOG.close()
    STATS['stop_epoch'] = time.time()
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, 'driver_report.json'), 'w') as f:
        json.dump(STATS, f, indent=1)
    if STATS['dropped']:
        print(f"[driver] {STATS['dropped']} arrival bị bỏ (MAX_CONCURRENT={MAX_CONCURRENT}): loadgen quá tải")
