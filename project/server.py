"""Локальный сервер. Параллельная загрузка файлов, последовательные операции с базой."""
import json, secrets, sqlite3, webbrowser
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock, Thread
from urllib.parse import urlsplit
import sys
from datetime import datetime, timedelta
from contextlib import closing
import database as db

ROOT = Path(__file__).resolve().parent
FILES = {
    '/': ('index.html', 'text/html'),
    '/index.html': ('index.html', 'text/html'),
    '/app.js': ('app.js', 'text/javascript'),
    '/style.css': ('style.css', 'text/css'),
    '/home.svg': ('home.svg', 'image/svg+xml'),
}


class LocalServer(ThreadingHTTPServer):
    """Каждое подключение обслуживается отдельно, включая предварительные соединения браузера."""
    request_queue_size = 32

    def __init__(self, address, handler):
        super().__init__(address, handler)
        self.host = f'127.0.0.1:{self.server_port}'
        self.sessions = {}
        self.db_lock = Lock()


def rows(sql, *args):
    return [dict(r) for r in db._query(sql, args)]


def require(ok, message="Действие недоступно. Обновите список."):
    if not ok:
        raise ValueError(message)


def amount(value):
    x = float(value)
    require(0 <= x <= 10000000 and round(x, 2) == x, "Проверьте сумму и копейки")
    return x


def field(p, key):
    s = str(p.get(key, '')).strip()
    require(0 < len(s) <= 500, "Заполните все поля (до 500 символов)")
    return s


def state(u):
    uid, role = u['user_id'], u['role']
    filters = dict(client="o.client_id=?", relative="o.client_id IN (SELECT client_id FROM guardianships WHERE relative_id=?)",
                   master="(o.master_id=? OR o.status='new')", admin="? IS NOT NULL")
    orders = rows("""SELECT v.*, s.base_price, s.category_id, o.raw_request,
        i.invoice_id, i.total_amount, i.status AS bill
        FROM v_orders_full v JOIN orders o ON o.order_id=v.order_id
        JOIN services s ON s.service_id=o.service_id
        LEFT JOIN invoices i ON i.invoice_id=(SELECT MAX(invoice_id) FROM invoices WHERE order_id=o.order_id)
        WHERE """ + filters[role] + " ORDER BY v.order_id DESC", uid)
    for o in orders:
        if role == 'master' and o['status'] == 'new':
            o.update(address='После принятия', client='Клиент', raw_request='')
        o['items'] = [dict(x) for x in db.invoice_items(o['invoice_id'])] if o['invoice_id'] else []
    data = dict(role=role, name=u['full_name'], address=u['address'], orders=orders,
                services=rows("SELECT * FROM services"))
    if role == 'relative':
        data['limits'] = [dict(r) for r in db.wards(uid)]
    if role == 'admin':
        data['masters'] = [dict(r) for r in db.all_masters()]
        data['cases'] = [dict(r) for r in db.all_disputes()]
    if role == 'client':
        data['cases'] = rows("SELECT * FROM disputes WHERE opened_by=?", uid)
    return data


def act(u, a, p):
    role, uid = u['role'], u['user_id']
    d = state(u)
    k = int(p.get('id', 0))
    o = next((x for x in d['orders'] if x['order_id'] == k), None)
    if a == 'state':
        return d
    if role == 'client' and a == 'create':
        require(any(s['service_id'] == k for s in d['services']))
        t = datetime.fromisoformat(field(p, 'time'))
        require(t > datetime.now(), "Выберите будущее время визита")
        db.create_order(uid, field(p,'note'), dict(service_id=k, scheduled_at=t.strftime('%Y-%m-%d %H:%M')), field(p,'address'))
    elif role == 'client' and a == 'case' and o:
        require(not any(x['order_id']==k and x['status']=='open' for x in d['cases']), "Обращение уже открыто")
        db.open_dispute(k, uid, field(p,'reason'))
    elif role == 'master' and a == 'take' and o:
        require(*db.accept_order(k, uid))
    elif role == 'master' and a == 'invoice' and o and o['status']=='accepted':
        require(rows('SELECT is_verified FROM master_profiles WHERE master_id=?',uid)[0]['is_verified'])
        items = [(field(i,'name'), int(i['qty']), amount(i['price'])) for i in p['items']]
        require(items and all(0<q<=100 and x>0 for _,q,x in items), "Проверьте позиции")
        db.create_invoice(k, items)
    elif role == 'relative' and a == 'limits':
        require(any(x['guardianship_id']==k for x in d['limits']))
        daily, single = amount(p['daily']), amount(p['single'])
        require(single<=daily, "Разовый лимит выше дневного")
        db.update_guardianship(k, True, daily, single)
    elif role == 'relative' and o and a in ('yes','no','pay'):
        i = o['invoice_id']
        require(i and i==p['bill'])
        if a == 'pay':
            require(o['bill']=='approved')
            require(*db.pay_invoice(i))
        else:
            require(*db.decide_invoice(i, a=='yes'))
    elif role == 'admin' and a=='verify':
        db.set_verified(k, p['enable'] is True)
    elif role == 'admin' and a=='resolve':
        require(any(x['dispute_id']==k and x['status']=='open' for x in d['cases']))
        db.resolve_dispute(k, field(p,'answer'))
    else:
        require(False)
    return state(u)


class Handler(BaseHTTPRequestHandler):
    def send(self, body, mime='application/json', code=200):
        self.send_response(code)
        self.send_header('Content-Type', mime)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    # Не оставляем поток открытым бесконечно, если запрос так и не пришёл.
    timeout = 12

    def log_request(self, code='-', size='-'):
        # В консоли всегда должен быть виден адрес полной версии.
        if isinstance(code, int) and code >= 500:
            super().log_request(code, size)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path not in FILES or self.headers.get('Host') != self.server.host:
            return self.send_error(404)
        name, mime = FILES[path]
        try:
            body = (ROOT / name).read_bytes()
        except OSError:
            return self.send_error(500, "Missing application file")
        self.send(body, mime + '; charset=utf-8')

    def do_POST(self):
        try:
            host = self.server.host
            require(self.headers.get('Origin') == 'http://' + host and
                    self.headers.get('Host') == host)
            n = int(self.headers.get('Content-Length', 0))
            require(0 < n < 65536)
            payload = json.loads(self.rfile.read(n))
            require(isinstance(payload, dict))
            action = self.path[1:]
            key = self.headers.get('X-Session')
            # Захватываем блокировку после чтения запроса, освобождаем до отправки ответа.
            with self.server.db_lock:
                result = self.dispatch(action, key, payload)
            if isinstance(result, bytes):
                self.send(result, 'application/octet-stream')
            else:
                self.send(json.dumps(result).encode())
        except (ValueError, KeyError, TypeError, sqlite3.Error, OverflowError) as e:
            self.send(json.dumps({'error':str(e)}).encode(), code=400)

    def dispatch(self, action, key, payload):
        sessions = self.server.sessions
        if action == 'login':
            user = db.login(field(payload, 'phone'), field(payload, 'password'))
            require(user, "Проверьте телефон и пароль")
            key = secrets.token_hex(24)
            sessions[key] = user
            return dict(state(user), key=key)
        require(key in sessions, 'Войдите заново')
        user = sessions[key]
        if action == 'logout':
            sessions.pop(key)
            return {}
        if action == 'backup' and user['role'] == 'admin':
            with closing(db.get_conn()) as src, closing(sqlite3.connect(':memory:')) as dst:
                src.backup(dst)
                return dst.serialize()
        return act(user, action, payload)


def seed_demo():
    for index, (service, stage) in enumerate([(4,4),(8,4),(3,3),(1,1),(5,0)]):
        when = datetime.now()+timedelta(days=index-2)
        s = rows('SELECT * FROM services WHERE service_id=?',service)[0]
        oid = db.create_order(2,s['name'],dict(service_id=service,scheduled_at=when.strftime('%Y-%m-%d 14:00')),'Учебный адрес, дом 1')
        if stage:
            db.accept_order(oid,5 if service==4 else 4)
        if stage>=3:
            i = db.create_invoice(oid,[(s['name'],1,s['base_price'])])
            if stage==4:
                db.decide_invoice(i,True)
                db.pay_invoice(i)


def preflight():
    """Проверка комплекта файлов и доступа к SQLite без изменения записей."""
    missing = sorted({name for name, _ in FILES.values() if not (ROOT / name).is_file()})
    if missing:
        raise FileNotFoundError("Извлеките весь ZIP. Не хватает файлов " + ", ".join(missing))
    first_run = not Path(db.DB_PATH).exists()
    db.init_db()
    if first_run:
        seed_demo()
    with closing(db.get_conn()) as conn:
        conn.execute('BEGIN IMMEDIATE')
        try:
            conn.execute('SELECT order_id FROM v_orders_full LIMIT 1').fetchone()
            conn.execute('UPDATE disputes SET reason = reason WHERE 0')
        finally:
            conn.rollback()


def open_site(url):
    try:
        if webbrowser.open_new_tab(url):
            return
    except (OSError, webbrowser.Error):
        pass
    print('Откройте в браузере адрес', url, flush=True)


def self_test():
    """Проверяем ресурсы внутри сборки и запись обращения только во временную БД."""
    from http.client import HTTPConnection
    from tempfile import TemporaryDirectory
    original = db.DB_PATH
    with TemporaryDirectory() as tmp:
        try:
            db.DB_PATH = str(Path(tmp) / 'marketplace.db')
            preflight()
            with LocalServer(('127.0.0.1', 0), Handler) as http:
                thread = Thread(target=http.serve_forever, daemon=True)
                thread.start()

                def request(path, data=None, key=''):
                    with closing(HTTPConnection(http.host, timeout=6)) as conn:
                        if data is None:
                            conn.request('GET', path)
                        else:
                            conn.request('POST', path, json.dumps(data), {
                                'Origin': 'http://' + http.host, 'X-Session': key,
                                'Content-Type': 'application/json'})
                        response = conn.getresponse()
                        body = response.read()
                        if response.status != 200 or not body:
                            raise ValueError(f'Ошибка проверки {path} (HTTP {response.status})')
                        return body if data is None else json.loads(body)
                try:
                    for path, (name, _) in FILES.items():
                        if request(path) != (ROOT / name).read_bytes():
                            raise ValueError('Не удалось загрузить ' + name)
                    client = request('/login', {'phone': '+70000000002', 'password': '1234'})
                    request('/case', {'id': 4, 'reason': 'Тест сборки'}, client['key'])
                    admin = request('/login', {'phone': '+70000000001', 'password': '1234'})
                    if not any(c['order_id'] == 4 and c['reason'] == 'Тест сборки'
                               for c in admin['cases']):
                        raise ValueError('Обращение не найдено у администратора.')
                finally:
                    http.shutdown()
                    thread.join()
        finally:
            db.DB_PATH = original
    print('Проверка сервера, файлов интерфейса и SQLite пройдена.')


def main():
    if '--self-test' in sys.argv:
        self_test()
        return
    preflight()
    with LocalServer(('127.0.0.1', 0), Handler) as server:
        url = 'http://' + server.host + '/'
        print('База SQLite доступна. Оставьте это окно открытым.', flush=True)
        print('Если вкладка не открылась, скопируйте в браузер весь адрес ниже.\n', flush=True)
        print(url, flush=True)
        print('\nДля остановки нажмите Ctrl+C.', flush=True)
        if '--no-browser' not in sys.argv:
            Thread(target=open_site, args=(url,), daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print('Сервер остановлен.')


if __name__ == '__main__':
    try:
        main()
    except (OSError, sqlite3.Error, ValueError) as error:
        print('Ошибка запуска.', error)
        print('Проверьте, что архив извлечён полностью и папка доступна для записи.')
        sys.exit(1)
