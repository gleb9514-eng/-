# -*- coding: utf-8 -*-
"""
database.py — работа с базой данных проекта «Маркетплейс бытовых услуг».

Здесь:
  * SCHEMA      — описание таблиц (SQL DDL), индексов, триггера и представления;
  * init_db()   — создание файла marketplace.db и наполнение тестовыми данными;
  * функции бизнес-логики (заказы, счета, «второй контур», споры).

Интерфейс (app.py) только вызывает эти функции.
"""
import hashlib
import math
import os
import sqlite3
import sys
from datetime import datetime, timedelta

# Файл БД лежит рядом с программой (и рядом с .exe, если программа собрана)
BASE_DIR = os.path.dirname(sys.executable if getattr(sys, "frozen", False)
                           else os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "marketplace.db")

# ---------------------------------------------------------------------------
# 1. СХЕМА БАЗЫ ДАННЫХ
# ---------------------------------------------------------------------------
SCHEMA = """
PRAGMA foreign_keys = ON;

-- Пользователи всех 4 ролей (по ТЗ, раздел 4)
CREATE TABLE users (
    user_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name     TEXT    NOT NULL,
    phone         TEXT    NOT NULL UNIQUE,
    email         TEXT,
    address       TEXT,
    password_hash TEXT    NOT NULL,
    role          TEXT    NOT NULL
                  CHECK (role IN ('client', 'relative', 'master', 'admin')),
    created_at    TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- Опека: какой родственник контролирует какого клиента («Второй контур»)
CREATE TABLE guardianships (
    guardianship_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id               INTEGER NOT NULL REFERENCES users(user_id),
    relative_id             INTEGER NOT NULL REFERENCES users(user_id),
    second_contour_enabled  INTEGER NOT NULL DEFAULT 1
                            CHECK (second_contour_enabled IN (0, 1)),
    daily_limit             REAL    NOT NULL DEFAULT 5000 CHECK (daily_limit >= 0),
    single_limit            REAL    NOT NULL DEFAULT 3000 CHECK (single_limit >= 0),
    UNIQUE (client_id, relative_id)
);

-- Профиль мастера (связь 1:1 с users)
CREATE TABLE master_profiles (
    master_id      INTEGER PRIMARY KEY REFERENCES users(user_id),
    specialization TEXT    NOT NULL,
    is_verified    INTEGER NOT NULL DEFAULT 0 CHECK (is_verified IN (0, 1)),
    rating         REAL    NOT NULL DEFAULT 0 CHECK (rating BETWEEN 0 AND 5)
);

-- Каталог услуг
CREATE TABLE service_categories (
    category_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE
);

CREATE TABLE services (
    service_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    category_id INTEGER NOT NULL REFERENCES service_categories(category_id),
    name        TEXT    NOT NULL,
    base_price  REAL    NOT NULL CHECK (base_price >= 0)
);

-- Заказ (карточка заказа, которую формирует «ИИ» из голосового/текстового запроса)
CREATE TABLE orders (
    order_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id    INTEGER NOT NULL REFERENCES users(user_id),
    master_id    INTEGER REFERENCES users(user_id),          -- пока NULL: мастер не назначен
    service_id   INTEGER NOT NULL REFERENCES services(service_id),
    raw_request  TEXT    NOT NULL,                           -- исходная фраза клиента
    address      TEXT,
    scheduled_at TEXT,
    status       TEXT    NOT NULL DEFAULT 'new'
                 CHECK (status IN ('new', 'accepted', 'invoiced', 'paid', 'cancelled')),
    created_at   TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- Счёт мастера
CREATE TABLE invoices (
    invoice_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id     INTEGER NOT NULL REFERENCES orders(order_id),
    total_amount REAL    NOT NULL CHECK (total_amount >= 0),
    status       TEXT    NOT NULL DEFAULT 'pending'
                 CHECK (status IN ('pending', 'approved', 'rejected', 'paid')),
    created_at   TEXT    NOT NULL DEFAULT (datetime('now', 'localtime')),
    decided_at   TEXT
);

-- Позиции сметы
CREATE TABLE invoice_items (
    item_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    invoice_id INTEGER NOT NULL REFERENCES invoices(invoice_id) ON DELETE CASCADE,
    title      TEXT    NOT NULL,
    quantity   REAL    NOT NULL CHECK (quantity > 0),
    unit_price REAL    NOT NULL CHECK (unit_price >= 0)
);

-- Платёж. Номер карты НЕ хранится — только токен процессингового центра (PCI DSS)
CREATE TABLE payments (
    payment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    invoice_id INTEGER NOT NULL REFERENCES invoices(invoice_id),
    amount     REAL    NOT NULL CHECK (amount > 0),
    card_token TEXT    NOT NULL,
    status     TEXT    NOT NULL DEFAULT 'success'
               CHECK (status IN ('success', 'failed')),
    paid_at    TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- Споры (разрешает администратор)
CREATE TABLE disputes (
    dispute_id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id   INTEGER NOT NULL REFERENCES orders(order_id),
    opened_by  INTEGER NOT NULL REFERENCES users(user_id),
    reason     TEXT    NOT NULL,
    status     TEXT    NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved')),
    resolution TEXT,
    created_at TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- Индексы для частых запросов
CREATE INDEX idx_orders_client   ON orders(client_id);
CREATE INDEX idx_orders_master   ON orders(master_id);
CREATE INDEX idx_orders_status   ON orders(status);
CREATE INDEX idx_invoices_order  ON invoices(order_id);
CREATE INDEX idx_items_invoice   ON invoice_items(invoice_id);
CREATE INDEX idx_payments_invoice ON payments(invoice_id);
CREATE INDEX idx_guard_relative  ON guardianships(relative_id);

-- «Второй контур»: платёж запрещён, если защита включена, а счёт не одобрен
CREATE TRIGGER trg_second_contour
BEFORE INSERT ON payments
WHEN EXISTS (
    SELECT 1
    FROM invoices i
    JOIN orders o        ON o.order_id  = i.order_id
    JOIN guardianships g ON g.client_id = o.client_id
    WHERE i.invoice_id = NEW.invoice_id
      AND g.second_contour_enabled = 1
      AND i.status <> 'approved'
)
BEGIN
    SELECT RAISE(ABORT, 'Второй контур: счёт не одобрен родственником');
END;

-- Удобное представление: заказ со всеми названиями
CREATE VIEW v_orders_full AS
SELECT o.order_id, o.client_id, c.full_name AS client, m.full_name AS master,
       s.name AS service, o.address, o.scheduled_at, o.status, o.created_at
FROM orders o
JOIN users    c ON c.user_id    = o.client_id
LEFT JOIN users m ON m.user_id  = o.master_id
JOIN services s ON s.service_id = o.service_id;
"""


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def hash_password(password):
    # Для учебного проекта достаточно SHA-256 с «солью». В реальном — bcrypt/argon2.
    return hashlib.sha256(("bytservice-salt" + password).encode("utf-8")).hexdigest()


def init_db(reset=False):
    """Создаёт БД, если её нет (или пересоздаёт при reset=True)."""
    if reset and os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    if os.path.exists(DB_PATH):
        return
    conn = get_conn()
    conn.executescript(SCHEMA)
    _seed(conn)
    conn.commit()
    conn.close()


def _seed(conn):
    pw = hash_password("1234")  # у всех тестовых пользователей пароль 1234
    users = [
        ("Администратор Платформы", "+70000000001", "admin@bs.ru", None, "admin"),
        ("Мария Петровна Соколова", "+70000000002", "maria@mail.ru", "ул. Ленина, д. 5, кв. 12", "client"),
        ("Алексей Соколов", "+70000000003", "alex@mail.ru", None, "relative"),
        ("Сергей Водяной", "+70000000004", "sergey@bs.ru", None, "master"),
        ("Олег Электриков", "+70000000005", "oleg@bs.ru", None, "master"),
        ("Иван Новичков", "+70000000006", "ivan@bs.ru", None, "master"),
    ]
    for name, phone, email, addr, role in users:
        conn.execute("INSERT INTO users(full_name, phone, email, address, password_hash, role) "
                     "VALUES (?,?,?,?,?,?)", (name, phone, email, addr, pw, role))
    conn.execute("INSERT INTO guardianships(client_id, relative_id, second_contour_enabled, "
                 "daily_limit, single_limit) VALUES (2, 3, 1, 5000, 3000)")
    conn.executemany("INSERT INTO master_profiles(master_id, specialization, is_verified, rating) "
                     "VALUES (?,?,?,?)",
                     [(4, "Сантехника", 1, 4.8), (5, "Электрика", 1, 4.6), (6, "Помощь по дому", 0, 0)])
    cats = ["Сантехника", "Электрика", "Помощь по дому", "Доставка"]
    for c in cats:
        conn.execute("INSERT INTO service_categories(name) VALUES (?)", (c,))
    services = [
        (1, "Ремонт крана", 1200), (1, "Устранение протечки", 1800), (1, "Замена смесителя", 1500),
        (2, "Замена розетки", 800), (2, "Замена лампочки или светильника", 500),
        (3, "Ремонт замка", 1500), (3, "Мелкий ремонт по дому", 1000),
        (4, "Доставка продуктов", 400), (4, "Доставка лекарств", 350),
    ]
    conn.executemany("INSERT INTO services(category_id, name, base_price) VALUES (?,?,?)", services)


# ---------------------------------------------------------------------------
# 2. «ИИ»-разбор запроса (упрощённая заглушка вместо LLM — для учебного проекта)
# ---------------------------------------------------------------------------
KEYWORDS = {  # название услуги -> ключевые слова (порядок важен: сначала более точные)
    "Замена смесителя": ["смесител"],
    "Устранение протечки": ["протеч", "труб", "потек"],
    "Ремонт крана": ["кран", "капает"],
    "Замена розетки": ["розетк", "выключател"],
    "Замена лампочки или светильника": ["лампочк", "светильник", "люстр"],
    "Ремонт замка": ["замок", "замка", "ключ", "двер"],
    "Мелкий ремонт по дому": ["полк", "гвозд", "повесит", "мелкий"],
    "Доставка лекарств": ["лекарств", "таблетк", "аптек"],
    "Доставка продуктов": ["продукт", "хлеб", "молок", "магазин"],
}


def parse_request(text):
    """Из фразы клиента делает «карточку заказа»: услуга + время визита."""
    t = text.lower()
    best, best_score = None, 0
    for name, words in KEYWORDS.items():
        score = sum(1 for w in words if w in t)
        if score > best_score:
            best, best_score = name, score
    if not best:
        return None
    conn = get_conn()
    svc = conn.execute("SELECT s.service_id, s.name, s.base_price, c.name AS category "
                       "FROM services s JOIN service_categories c USING(category_id) "
                       "WHERE s.name = ?", (best,)).fetchone()
    conn.close()

    day = datetime.now() + timedelta(days=1)          # по умолчанию — завтра
    if "сегодня" in t:
        day = datetime.now()
    elif "послезавтра" in t:
        day = datetime.now() + timedelta(days=2)
    hour = 9                                          # по умолчанию — утро
    if "днем" in t or "днём" in t:
        hour = 13
    elif "вечер" in t:
        hour = 18
    when = day.replace(hour=hour, minute=0, second=0, microsecond=0)
    return {"service_id": svc["service_id"], "service": svc["name"],
            "category": svc["category"], "price": svc["base_price"],
            "scheduled_at": when.strftime("%Y-%m-%d %H:%M")}


# ---------------------------------------------------------------------------
# 3. Бизнес-логика
# ---------------------------------------------------------------------------
def login(phone, password):
    conn = get_conn()
    row = conn.execute("SELECT * FROM users WHERE phone=? AND password_hash=?",
                       (phone.strip(), hash_password(password))).fetchone()
    conn.close()
    return row


def _query(sql, params=()):
    conn = get_conn()
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return rows


def _execute(sql, params=()):
    conn = get_conn()
    cur = conn.execute(sql, params)
    conn.commit()
    last = cur.lastrowid
    conn.close()
    return last


# --- клиент ---
def create_order(client_id, raw_request, parsed, address):
    return _execute("INSERT INTO orders(client_id, service_id, raw_request, address, scheduled_at) "
                    "VALUES (?,?,?,?,?)",
                    (client_id, parsed["service_id"], raw_request, address, parsed["scheduled_at"]))


def client_orders(client_id):
    return _query("SELECT order_id, service, scheduled_at, status, master FROM v_orders_full "
                  "WHERE client_id = ? ORDER BY order_id DESC", (client_id,))


def open_dispute(order_id, user_id, reason):
    return _execute("INSERT INTO disputes(order_id, opened_by, reason) VALUES (?,?,?)",
                    (order_id, user_id, reason))


# --- родственник ---
def wards(relative_id):
    return _query("SELECT g.guardianship_id, u.full_name, g.second_contour_enabled, "
                  "g.daily_limit, g.single_limit FROM guardianships g "
                  "JOIN users u ON u.user_id = g.client_id WHERE g.relative_id = ?", (relative_id,))


def update_guardianship(g_id, enabled, daily, single):
    if not all(math.isfinite(float(v)) and float(v) >= 0 for v in (daily, single)):
        raise ValueError("Финансовые лимиты должны быть конечными неотрицательными числами")
    _execute("UPDATE guardianships SET second_contour_enabled=?, daily_limit=?, single_limit=? "
             "WHERE guardianship_id=?", (1 if enabled else 0, daily, single, g_id))


def relative_invoices(relative_id):
    return _query("SELECT i.invoice_id, u.full_name AS client, s.name AS service, "
                  "i.total_amount, i.status, o.order_id "
                  "FROM invoices i JOIN orders o ON o.order_id = i.order_id "
                  "JOIN services s ON s.service_id = o.service_id "
                  "JOIN users u ON u.user_id = o.client_id "
                  "JOIN guardianships g ON g.client_id = o.client_id "
                  "WHERE g.relative_id = ? ORDER BY i.invoice_id DESC", (relative_id,))


def invoice_items(invoice_id):
    return _query("SELECT title, quantity, unit_price, quantity*unit_price AS line_sum "
                  "FROM invoice_items WHERE invoice_id = ?", (invoice_id,))


def _check_limits(conn, invoice_id):
    """Проверка разового и дневного лимита. Возвращает текст ошибки или None."""
    row = conn.execute(
        "SELECT i.total_amount, o.client_id, g.single_limit, g.daily_limit "
        "FROM invoices i JOIN orders o ON o.order_id = i.order_id "
        "JOIN guardianships g ON g.client_id = o.client_id WHERE i.invoice_id = ?",
        (invoice_id,)).fetchone()
    if row is None:
        return None
    if row["total_amount"] > row["single_limit"]:
        return "Сумма %.0f ₽ превышает разовый лимит %.0f ₽" % (row["total_amount"], row["single_limit"])
    spent = conn.execute(
        "SELECT COALESCE(SUM(p.amount), 0) FROM payments p "
        "JOIN invoices i ON i.invoice_id = p.invoice_id "
        "JOIN orders o ON o.order_id = i.order_id "
        "WHERE o.client_id = ? AND p.status='success' AND date(p.paid_at) = date('now','localtime')",
        (row["client_id"],)).fetchone()[0]
    if spent + row["total_amount"] > row["daily_limit"]:
        return "Превышен дневной лимит %.0f ₽ (уже потрачено сегодня %.0f ₽)" % (row["daily_limit"], spent)
    return None


def decide_invoice(invoice_id, approve):
    """Родственник одобряет/отклоняет счёт. Возвращает (успех, сообщение)."""
    conn = get_conn()
    inv = conn.execute("SELECT status, order_id FROM invoices WHERE invoice_id=?", (invoice_id,)).fetchone()
    if inv["status"] != "pending":
        conn.close()
        return False, "Счёт уже обработан (статус: %s)" % inv["status"]
    if approve:
        err = _check_limits(conn, invoice_id)
        if err:
            conn.close()
            return False, err
    new_status = "approved" if approve else "rejected"
    conn.execute("UPDATE invoices SET status=?, decided_at=datetime('now','localtime') WHERE invoice_id=?",
                 (new_status, invoice_id))
    if not approve:  # отклонён — мастер должен выставить новый счёт
        conn.execute("UPDATE orders SET status='accepted' WHERE order_id=?", (inv["order_id"],))
    conn.commit()
    conn.close()
    return True, "Счёт одобрен" if approve else "Счёт отклонён"


def pay_invoice(invoice_id):
    """Оплата. Если «второй контур» включён, а счёт не одобрен — сработает триггер БД."""
    conn = get_conn()
    inv = conn.execute("SELECT status, total_amount, order_id FROM invoices WHERE invoice_id=?",
                       (invoice_id,)).fetchone()
    if inv["status"] in ("paid", "rejected"):
        conn.close()
        return False, "Счёт нельзя оплатить (статус: %s)" % inv["status"]
    err = _check_limits(conn, invoice_id)
    if err:
        conn.close()
        return False, err
    try:
        conn.execute("INSERT INTO payments(invoice_id, amount, card_token) VALUES (?,?,?)",
                     (invoice_id, inv["total_amount"], "tok_demo_4242"))
    except sqlite3.IntegrityError as e:   # сработал триггер trg_second_contour
        conn.close()
        return False, str(e)
    conn.execute("UPDATE invoices SET status='paid' WHERE invoice_id=?", (invoice_id,))
    conn.execute("UPDATE orders SET status='paid' WHERE order_id=?", (inv["order_id"],))
    conn.commit()
    conn.close()
    return True, "Оплата прошла успешно"


# --- мастер ---
def master_orders(master_id):
    return _query(
        "SELECT o.order_id, s.name AS service, u.full_name AS client, o.address, "
        "o.scheduled_at, o.status FROM orders o "
        "JOIN services s ON s.service_id = o.service_id "
        "JOIN users u ON u.user_id = o.client_id "
        "WHERE o.master_id = ? OR (o.master_id IS NULL AND o.status = 'new') "
        "ORDER BY o.order_id DESC", (master_id,))



def accept_order(order_id, master_id):
    prof = _query("SELECT is_verified FROM master_profiles WHERE master_id=?", (master_id,))[0]
    if not prof["is_verified"]:
        return False, "Ваш профиль ещё не верифицирован администратором"
    conn = get_conn()
    cur = conn.execute("UPDATE orders SET master_id=?, status='accepted' "
                       "WHERE order_id=? AND status='new' AND master_id IS NULL", (master_id, order_id))
    conn.commit()
    conn.close()
    return (True, "Заказ принят") if cur.rowcount else (False, "Заказ уже занят")


def create_invoice(order_id, items):
    """items — список (название, количество, цена за единицу)."""
    total = sum(q * p for _, q, p in items)
    conn = get_conn()
    inv_id = conn.execute("INSERT INTO invoices(order_id, total_amount) VALUES (?,?)",
                          (order_id, total)).lastrowid
    conn.executemany("INSERT INTO invoice_items(invoice_id, title, quantity, unit_price) VALUES (?,?,?,?)",
                     [(inv_id, t, q, p) for t, q, p in items])
    conn.execute("UPDATE orders SET status='invoiced' WHERE order_id=?", (order_id,))
    conn.commit()
    conn.close()
    return inv_id


# --- администратор ---
def all_masters():
    return _query("SELECT u.user_id, u.full_name, mp.specialization, mp.is_verified, mp.rating "
                  "FROM master_profiles mp JOIN users u ON u.user_id = mp.master_id")


def set_verified(master_id, value):
    _execute("UPDATE master_profiles SET is_verified=? WHERE master_id=?", (1 if value else 0, master_id))


def all_disputes():
    return _query("SELECT d.dispute_id, d.order_id, u.full_name AS who, d.reason, d.status, "
                  "COALESCE(d.resolution, '') AS resolution FROM disputes d "
                  "JOIN users u ON u.user_id = d.opened_by ORDER BY d.dispute_id DESC")


def resolve_dispute(dispute_id, resolution):
    _execute("UPDATE disputes SET status='resolved', resolution=? WHERE dispute_id=?",
             (resolution, dispute_id))


def all_orders():
    return _query("SELECT order_id, client, master, service, scheduled_at, status "
                  "FROM v_orders_full ORDER BY order_id DESC")


if __name__ == "__main__":
    # python database.py  -> создать БД; python database.py reset -> пересоздать с нуля
    init_db(reset=len(sys.argv) > 1 and sys.argv[1] == "reset")
    print("База данных готова:", DB_PATH)
