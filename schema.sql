-- SQL DDL базы данных «Маркетплейс бытовых услуг» (SQLite)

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
