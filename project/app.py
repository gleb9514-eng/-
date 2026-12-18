# -*- coding: utf-8 -*-
"""
app.py — графический интерфейс «Маркетплейс бытовых услуг с ИИ-Защитником» (Pro UI + SQLite).
Запуск:  py app.py
"""
import csv
import os
import sqlite3
import math
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, simpledialog, ttk

import database as db

ROLE_RU = {"client": "Клиент (60+)", "relative": "Родственник / Опекун", "master": "Мастер", "admin": "Администратор"}
ORDER_RU = {"new": "Новый", "accepted": "Принят мастером", "invoiced": "Выставлен счёт",
            "paid": "Оплачен", "cancelled": "Отменён"}
INVOICE_RU = {"pending": "Ждёт одобрения", "approved": "Одобрен", "rejected": "Отклонён", "paid": "Оплачен"}

# Палитра по ГОСТ / Приложению №2 ТЗ
BLUE = "#0F2C59"
BLUE_HOVER = "#1E3A8A"
SIDEBAR_BG = "#0B2244"
GREEN = "#10B981"
GREEN_HOVER = "#059669"
ORANGE = "#F59E0B"
ORANGE_HOVER = "#D97706"
RED = "#DC2626"
RED_HOVER = "#B91C1C"
BG_MAIN = "#F1F5F9"
BG_CARD = "#FFFFFF"
BORDER = "#CBD5E1"
TEXT_MAIN = "#0F172A"
TEXT_MUTED = "#475569"
ROW_ALT = "#F8FAFC"


def make_btn(parent, text, command, bg=BLUE, hover=BLUE_HOVER, fg="white",
             font=("Segoe UI", 12, "bold"), padx=16, pady=10, state="normal"):
    btn = tk.Button(
        parent, text=text, command=command, bg=bg, fg=fg,
        activebackground=hover, activeforeground=fg,
        font=font, relief="flat", bd=0, cursor="hand2",
        padx=padx, pady=pady, state=state, disabledforeground="#94A3B8"
    )
    btn._orig_bg = bg
    btn._hover_bg = hover
    btn.bind("<Enter>", lambda _: btn.config(bg=btn._hover_bg) if btn["state"] == "normal" else None)
    btn.bind("<Leave>", lambda _: btn.config(bg=btn._orig_bg) if btn["state"] == "normal" else None)
    return btn


def set_btn_state(btn, state):
    btn.config(state=state, bg=btn._orig_bg if state == "normal" else "#E2E8F0")


def make_card(parent, title=None, padx=20, pady=14):
    outer = tk.Frame(parent, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
    inner = tk.Frame(outer, bg=BG_CARD, padx=padx, pady=pady)
    inner.pack(fill="both", expand=True)
    if title:
        tk.Label(inner, text=title, bg=BG_CARD, fg=BLUE,
                 font=("Segoe UI", 14, "bold")).pack(anchor="w", pady=(0, 8))
    return outer, inner


def make_tree(parent, columns, height=7):
    frame = tk.Frame(parent, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
    tree = ttk.Treeview(frame, columns=[c[0] for c in columns], show="headings", height=height)
    for key, title, width in columns:
        tree.heading(key, text=title, anchor="w")
        tree.column(key, width=width, anchor="w")
    tree.tag_configure("odd", background="#FFFFFF")
    tree.tag_configure("even", background=ROW_ALT)
    tree.tag_configure("ok", background="#D1FAE5", foreground="#065F46")
    tree.tag_configure("warn", background="#FEF3C7", foreground="#92400E")
    tree.tag_configure("danger", background="#FEE2E2", foreground="#991B1B")
    sb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=sb.set)
    tree.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")
    return frame, tree


def fill(tree, rows, tag_fn=None):
    tree.delete(*tree.get_children())
    for idx, r in enumerate(rows):
        tag = tag_fn(r) if tag_fn else ("even" if idx % 2 else "odd")
        tree.insert("", "end", iid=str(r[0]), values=list(r), tags=(tag,))


def selected_id(tree):
    sel = tree.selection()
    if not sel:
        messagebox.showinfo("Выбор", "Сначала выберите строку в таблице")
        return None
    return int(sel[0])


def get_kpi_stats():
    conn = db.get_conn()
    total = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    pending = conn.execute("SELECT COUNT(*) FROM orders WHERE status IN ('new', 'accepted')").fetchone()[0]
    invoiced = conn.execute("SELECT COUNT(*) FROM invoices WHERE status = 'pending'").fetchone()[0]
    paid_sum = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM payments WHERE status = 'success'").fetchone()[0]
    conn.close()
    return total, pending, invoiced, paid_sum


def evaluate_price_risk(service_name, total_amount):
    conn = db.get_conn()
    row = conn.execute("SELECT base_price FROM services WHERE name = ?", (service_name,)).fetchone()
    conn.close()
    base = float(row["base_price"]) if row else 1000.0
    if total_amount > base * 1.5:
        pct = int(((total_amount / base) - 1.0) * 100) if base > 0 else 100
        return True, f"⚠ Оверпрайс (+{pct}% к норме {base:.0f} ₽)"
    return False, f"✔ Норма (база {base:.0f} ₽)"


def get_role_kpis(user):
    """Возвращает четыре метрики, отфильтрованные по роли текущего пользователя."""
    conn = db.get_conn()
    role, uid = user["role"], user["user_id"]
    if role == "client":
        where, params = "o.client_id=?", (uid,)
    elif role == "relative":
        where, params = "o.client_id IN (SELECT client_id FROM guardianships WHERE relative_id=?)", (uid,)
    elif role == "master":
        where, params = "o.master_id=?", (uid,)
    else:
        where, params = "1=1", ()
    q = f"FROM orders o WHERE {where}"
    total = conn.execute("SELECT COUNT(*) " + q, params).fetchone()[0]
    active = conn.execute("SELECT COUNT(*) " + q + " AND o.status IN ('new','accepted','invoiced')", params).fetchone()[0]
    done = conn.execute("SELECT COUNT(*) " + q + " AND o.status='paid'", params).fetchone()[0]
    revenue = conn.execute(
        "SELECT COALESCE(SUM(p.amount),0) FROM payments p JOIN invoices i ON i.invoice_id=p.invoice_id "
        "JOIN orders o ON o.order_id=i.order_id WHERE " + where + " AND p.status='success'", params
    ).fetchone()[0]
    conn.close()
    titles = {
        "client": ("Мои заказы", "В процессе", "Оплачено заказов", "Мои расходы"),
        "relative": ("Заказы подопечных", "Требуют внимания", "Оплачено заказов", "Расходы подопечных"),
        "master": ("Мои назначения", "В работе", "Завершено", "Стоимость работ"),
        "admin": ("Всего заказов", "В работе", "Оплачено заказов", "Оборот системы"),
    }[role]
    return [(titles[0], str(total), BLUE), (titles[1], str(active), "#0284C7"),
            (titles[2], str(done), GREEN), (titles[3], f"{revenue:,.0f} ₽".replace(",", " "), ORANGE_HOVER)]


def show_order_details(parent, order_id):
    """Подробная карточка заказа и состав сметы, если она выставлена."""
    conn = db.get_conn()
    o = conn.execute("SELECT * FROM v_orders_full WHERE order_id=?", (order_id,)).fetchone()
    inv = conn.execute("SELECT * FROM invoices WHERE order_id=? ORDER BY invoice_id DESC LIMIT 1", (order_id,)).fetchone()
    items = conn.execute("SELECT title, quantity, unit_price FROM invoice_items WHERE invoice_id=?", (inv['invoice_id'],)).fetchall() if inv else []
    conn.close()
    if not o:
        messagebox.showwarning("Заказ", "Этот заказ уже отсутствует в базе данных", parent=parent)
        return
    win = tk.Toplevel(parent)
    win.title(f"БытСервис • Заказ №{order_id}")
    win.geometry("650x530")
    win.minsize(540, 420)
    win.configure(bg=BG_MAIN)
    win.transient(parent.winfo_toplevel())
    card, box = make_card(win, f"Заказ №{order_id} • {ORDER_RU.get(o['status'],o['status'])}", padx=24, pady=20)
    card.pack(fill="both", expand=True, padx=16, pady=16)
    details = [
        ("Клиент", o['client']), ("Мастер", o['master'] or "Не назначен"),
        ("Услуга", o['service']), ("Адрес", o['address'] or "Не указан"),
        ("Дата визита", o['scheduled_at'] or "Не назначена"),
        ("Создан", o['created_at']),
    ]
    for title, value in details:
        r = tk.Frame(box, bg=BG_CARD)
        r.pack(fill="x", pady=3)
        tk.Label(r, text=title, width=16, anchor="w", bg=BG_CARD, fg=TEXT_MUTED,
                 font=("Segoe UI", 11)).pack(side="left")
        tk.Label(r, text=str(value), anchor="w", bg=BG_CARD, fg=TEXT_MAIN,
                 font=("Segoe UI", 11, "bold"), wraplength=410, justify="left").pack(side="left")
    tk.Frame(box, bg=BORDER, height=1).pack(fill="x", pady=12)
    if inv:
        tk.Label(box, text=f"Счёт №{inv['invoice_id']} • {INVOICE_RU[inv['status']]}", bg=BG_CARD,
                 fg=BLUE, font=("Segoe UI", 12, "bold")).pack(anchor="w", pady=(0, 7))
        for item in items:
            line = f"{item['title']} — {item['quantity']:g} × {item['unit_price']:,.0f} ₽"
            tk.Label(box, text=line, bg=BG_CARD, fg=TEXT_MAIN,
                     font=("Segoe UI", 11), anchor="w").pack(anchor="w")
        tk.Label(box, text=f"Итого: {inv['total_amount']:,.0f} ₽", bg=BG_CARD, fg=GREEN,
                 font=("Segoe UI", 14, "bold")).pack(anchor="w", pady=(12, 6))
    else:
        tk.Label(box, text="Смета пока не выставлена", bg=BG_CARD, fg=TEXT_MUTED,
                 font=("Segoe UI", 11)).pack(anchor="w")
    make_btn(box, "Закрыть", win.destroy, bg="#475569", hover="#334155", pady=7).pack(anchor="e", pady=(12,0))


# ---------------------------------------------------------------- КЛИЕНТ
class ClientNewOrder(tk.Frame):
    def __init__(self, parent, user, app):
        super().__init__(parent, bg=BG_MAIN)
        self.user, self.app, self.parsed = user, app, None
        self.parsed_input = None

        card1, box1 = make_card(self, f"Кабинет клиента • {user['full_name']}")
        card1.pack(fill="x", pady=(0, 12))

        tk.Label(box1, text="Опишите проблему или выберите пример текстового обращения:",
                 bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 12)).pack(anchor="w", pady=(0, 8))

        input_row = tk.Frame(box1, bg=BG_CARD)
        input_row.pack(fill="x", pady=(0, 10))

        self.entry = tk.Entry(input_row, font=("Segoe UI", 16), bd=2, relief="solid", fg=TEXT_MAIN)
        self.entry.pack(side="left", fill="x", expand=True, ipady=7)
        self.entry.bind("<KeyRelease>", lambda _: self.live_preview())
        self.entry.bind("<Return>", lambda _: self.parse())

        self.ai_badge = tk.Label(
            input_row, text="ИИ-подсказка: введите запрос",
            font=("Segoe UI", 11, "bold"), bg="#EFF6FF", fg=BLUE, padx=14, pady=10
        )
        self.ai_badge.pack(side="left", padx=(10, 0))

        presets_row = tk.Frame(box1, bg=BG_CARD)
        presets_row.pack(fill="x", pady=(0, 12))
        presets = [
            "💬 «Починить текущий кран завтра утром»",
            "💬 «Поменять розетку сегодня вечером»",
            "💬 «Отремонтировать замок на двери»",
            "💬 «Доставка лекарств из аптеки»",
        ]
        for label in presets:
            phrase = label.replace("💬 «", "").replace("»", "")
            make_btn(presets_row, label, lambda p=phrase: self.voice(p),
                     bg="#E2E8F0", hover="#CBD5E1", fg=TEXT_MAIN,
                     font=("Segoe UI", 10, "bold"), padx=10, pady=6).pack(side="left", padx=(0, 8))

        btn_row = tk.Frame(box1, bg=BG_CARD)
        btn_row.pack(fill="x")
        make_btn(btn_row, "🔍 Сформировать карточку", self.parse, bg=BLUE, hover=BLUE_HOVER, pady=10).pack(side="left", padx=(0, 10))
        self.confirm_btn = make_btn(btn_row, "✔ Подтвердить и вызвать мастера", self.confirm,
                                    bg=GREEN, hover=GREEN_HOVER, pady=10, state="disabled")
        self.confirm_btn.pack(side="left")
        set_btn_state(self.confirm_btn, "disabled")

        card2, box2 = make_card(self, "Карточка заявки • учебный разбор текста")
        card2.pack(fill="x")
        self.card_label = tk.Label(
            box2, text="Выберите пример выше или введите текст, чтобы ИИ собрал заявку.",
            bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 14), justify="left"
        )
        self.card_label.pack(anchor="w")

    def live_preview(self):
        text = self.entry.get().strip()
        if text != self.parsed_input:
            self.parsed = None
            set_btn_state(self.confirm_btn, "disabled")
        res = db.parse_request(text) if text else None
        if res:
            self.ai_badge.config(text=f"ИИ: {res['category']} • {res['service']} (~{res['price']:.0f} ₽)", bg="#DBEAFE", fg=BLUE)
        else:
            self.ai_badge.config(text="ИИ-подсказка: уточните задачу", bg="#F1F5F9", fg=TEXT_MUTED)

    def voice(self, phrase):
        self.entry.delete(0, "end")
        self.entry.insert(0, phrase)
        self.live_preview()
        self.parse()

    def parse(self):
        text = self.entry.get().strip()
        self.parsed = db.parse_request(text) if text else None
        self.parsed_input = text
        if not self.parsed:
            self.card_label.config(
                fg=ORANGE_HOVER,
                text="⚠ Не удалось распознать услугу. Попробуйте: «починить кран», «замена розетки» или «ремонт замка»."
            )
            set_btn_state(self.confirm_btn, "disabled")
            return
        p = self.parsed
        self.card_label.config(
            fg=TEXT_MAIN,
            text="Услуга:  %s   |   Категория:  %s   |   Базовая цена:  %.0f ₽\n"
                 "Время визита:  %s   |   Адрес:  %s" % (
                     p["service"], p["category"], p["price"],
                     p["scheduled_at"], self.user["address"] or "не указан"
                 )
        )
        set_btn_state(self.confirm_btn, "normal")

    def confirm(self):
        if not self.parsed or self.entry.get().strip() != self.parsed_input:
            messagebox.showwarning("Проверка заказа", "Текст изменился. Сформируйте карточку заново.")
            self.parse()
            return
        oid = db.create_order(self.user["user_id"], self.entry.get().strip(), self.parsed, self.user["address"])
        self.app.log(f"Клиент создал заказ #{oid}: «{self.parsed['service']}» ({self.parsed['scheduled_at']})")
        messagebox.showinfo("Готово", f"Заказ #{oid} создан! Ожидайте подтверждения мастера.")
        self.entry.delete(0, "end")
        self.parsed, self.parsed_input = None, None
        self.live_preview()
        self.card_label.config(fg=TEXT_MUTED, text="Выберите пример выше или введите текст, чтобы ИИ собрал заявку.")
        set_btn_state(self.confirm_btn, "disabled")
        self.app.refresh_all()
class ClientOrders(tk.Frame):
    def __init__(self, parent, user, app):
        super().__init__(parent, bg=BG_MAIN)
        self.user, self.app = user, app
        card, box = make_card(self, "История и статусы ваших заказов")
        card.pack(fill="both", expand=True)

        f, self.tree = make_tree(box, [("id", "№", 55), ("service", "Услуга", 260), ("when", "Когда", 160),
                                       ("status", "Статус", 180), ("master", "Мастер", 220)], height=8)
        f.pack(fill="both", expand=True, pady=(0, 12))

        row = tk.Frame(box, bg=BG_CARD)
        row.pack(anchor="w")
        make_btn(row, "⚠ Открыть спор по заказу", self.dispute, bg=ORANGE, hover=ORANGE_HOVER).pack(side="left", padx=(0, 10))
        make_btn(row, "📄 Сохранить чек (.txt)", self.export_receipt, bg="#475569", hover="#334155").pack(side="left", padx=(0, 10))
        make_btn(row, "🔎 Подробнее", self.details, bg=BLUE, hover=BLUE_HOVER).pack(side="left")

    def refresh(self):
        def tag_fn(r):
            if r[3] == ORDER_RU["paid"]:
                return "ok"
            if r[3] == ORDER_RU["invoiced"]:
                return "warn"
            return "odd"
        fill(self.tree, [(r["order_id"], r["service"], r["scheduled_at"], ORDER_RU[r["status"]],
                          r["master"] or "—") for r in db.client_orders(self.user["user_id"])], tag_fn)

    def details(self):
        oid = selected_id(self.tree)
        if oid is not None:
            show_order_details(self, oid)

    def dispute(self):
        oid = selected_id(self.tree)
        if oid:
            reason = simpledialog.askstring("Спор", "Опишите проблему:")
            if reason:
                db.open_dispute(oid, self.user["user_id"], reason)
                self.app.log(f"Клиент открыл спор по заказу #{oid}: {reason}")
                messagebox.showinfo("Спор", "Обращение отправлено администратору")

    def export_receipt(self):
        oid = selected_id(self.tree)
        if not oid:
            return
        conn = db.get_conn()
        o = conn.execute("SELECT * FROM v_orders_full WHERE order_id = ?", (oid,)).fetchone()
        inv = conn.execute("SELECT * FROM invoices WHERE order_id = ? ORDER BY invoice_id DESC LIMIT 1", (oid,)).fetchone()
        items = conn.execute("SELECT * FROM invoice_items WHERE invoice_id = ?", (inv["invoice_id"],)).fetchall() if inv else []
        conn.close()
        fname = filedialog.asksaveasfilename(
            parent=self, title="Сохранить чек", defaultextension=".txt",
            initialfile=f"receipt_order_{oid}.txt", filetypes=[("Текстовый файл", "*.txt")]
        )
        if not fname:
            return
        lines = [
            "==================================================",
            "       БЫТСЕРВИС — ЭЛЕКТРОННЫЙ ЧЕК И СМЕТА",
            "==================================================",
            f"Номер заказа:     #{o['order_id']}",
            f"Дата создания:    {o['created_at']}",
            f"Клиент:           {o['client']}",
            f"Исполнитель:      {o['master'] or 'Не назначен'}",
            f"Услуга:           {o['service']}",
            f"Адрес:            {o['address'] or 'Не указан'}",
            f"Статус:           {ORDER_RU[o['status']]}",
            "--------------------------------------------------",
        ]
        if inv:
            lines.append(f"Счёт №{inv['invoice_id']} ({INVOICE_RU[inv['status']]}):")
            for it in items:
                lines.append(f"  • {it['title']}: {it['quantity']} x {it['unit_price']:.0f} ₽ = {it['quantity']*it['unit_price']:.0f} ₽")
            lines.append(f"ИТОГО К ОПЛАТЕ:   {inv['total_amount']:.0f} ₽")
        else:
            lines.append("Счёт мастером ещё не выставлен.")
        lines.append("==================================================")
        with open(fname, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        self.app.log(f"Сформирован электронный чек: {fname}")
        messagebox.showinfo("Чек сохранён", f"Файл сохранён:\n{fname}")


# ---------------------------------------------------------------- РОДСТВЕННИК
class RelativeInvoices(tk.Frame):
    def __init__(self, parent, user, app):
        super().__init__(parent, bg=BG_MAIN)
        self.user, self.app = user, app
        card, box = make_card(self, "Финансовый кабинет родственника • Счета на согласование")
        card.pack(fill="both", expand=True)

        f, self.tree = make_tree(box, [("id", "Счёт №", 70), ("client", "Клиент", 200), ("service", "Услуга", 210),
                                       ("sum", "Сумма, ₽", 95), ("risk", "ИИ-Анализ цены", 210), ("status", "Статус", 145)], height=5)
        f.pack(fill="x")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.show_items())

        tk.Label(box, text="Детализация сметы по выбранному счёту:", bg=BG_CARD, fg=BLUE,
                 font=("Segoe UI", 12, "bold")).pack(anchor="w", pady=(10, 4))
        f2, self.items = make_tree(box, [("t", "Наименование", 360), ("q", "Кол-во", 80),
                                         ("p", "Цена, ₽", 100), ("s", "Сумма, ₽", 100)], height=3)
        f2.pack(fill="x", pady=(0, 12))

        row = tk.Frame(box, bg=BG_CARD)
        row.pack(anchor="w")
        make_btn(row, "✔ Одобрить счёт", lambda: self.decide(True), bg=GREEN, hover=GREEN_HOVER).pack(side="left", padx=(0, 10))
        make_btn(row, "✖ Отклонить", lambda: self.decide(False), bg=RED, hover=RED_HOVER).pack(side="left", padx=(0, 10))
        make_btn(row, "💳 Оплатить (демо)", self.pay, bg=BLUE, hover=BLUE_HOVER).pack(side="left")

    def refresh(self):
        rows = []
        for r in db.relative_invoices(self.user["user_id"]):
            _, risk_lbl = evaluate_price_risk(r["service"], r["total_amount"])
            rows.append((r["invoice_id"], r["client"], r["service"], "%.0f" % r["total_amount"],
                         risk_lbl, INVOICE_RU[r["status"]]))

        def tag_fn(row):
            if row[5] == INVOICE_RU["paid"] or row[5] == INVOICE_RU["approved"]:
                return "ok"
            if row[5] == INVOICE_RU["rejected"]:
                return "danger"
            if "Оверпрайс" in row[4]:
                return "warn"
            return "odd"

        fill(self.tree, rows, tag_fn)
        self.items.delete(*self.items.get_children())

    def show_items(self):
        self.items.delete(*self.items.get_children())
        sel = self.tree.selection()
        if sel:
            for i, r in enumerate(db.invoice_items(int(sel[0]))):
                tag = "even" if i % 2 else "odd"
                self.items.insert("", "end", iid=str(i), values=(
                    r["title"], r["quantity"], "%.0f" % r["unit_price"], "%.0f" % r["line_sum"]
                ), tags=(tag,))

    def _result(self, res, action_name, iid):
        ok, msg = res
        self.app.log(f"{action_name} (счёт #{iid}): {msg}")
        (messagebox.showinfo if ok else messagebox.showwarning)("Результат", msg)
        self.app.refresh_all()

    def decide(self, approve):
        iid = selected_id(self.tree)
        if iid:
            self._result(db.decide_invoice(iid, approve), "Решение родственника", iid)

    def pay(self):
        iid = selected_id(self.tree)
        if iid:
            self._result(db.pay_invoice(iid), "Попытка оплаты", iid)
class RelativeLimits(tk.Frame):
    def __init__(self, parent, user, app):
        super().__init__(parent, bg=BG_MAIN)
        self.user, self.app = user, app
        card, box = make_card(self, "Подопечные и настройки финансового «Второго контура»")
        card.pack(fill="both", expand=True)

        f, self.tree = make_tree(box, [("id", "№", 50), ("client", "Клиент", 280), ("on", "Второй контур", 140),
                                       ("day", "Дневной лимит, ₽", 150), ("one", "Разовый лимит, ₽", 150)], height=4)
        f.pack(fill="x", pady=(0, 14))
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.load())

        settings = tk.Frame(box, bg="#F8FAFC", highlightbackground=BORDER, highlightthickness=1, padx=18, pady=12)
        settings.pack(fill="x")
        tk.Label(settings, text="Выберите подопечного в таблице выше для изменения лимитов:",
                 bg="#F8FAFC", fg=BLUE, font=("Segoe UI", 12, "bold")).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))

        self.on = tk.BooleanVar()
        self.day, self.one = tk.StringVar(), tk.StringVar()
        tk.Checkbutton(
            settings, text="Включить «Второй контур» (блокировать списание без подтверждения в БД)",
            variable=self.on, bg="#F8FAFC", activebackground="#F8FAFC", fg=TEXT_MAIN,
            font=("Segoe UI", 12), cursor="hand2"
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 8))

        tk.Label(settings, text="Дневной лимит, ₽:", bg="#F8FAFC", fg=TEXT_MAIN, font=("Segoe UI", 12)).grid(row=2, column=0, sticky="w", pady=5)
        ttk.Entry(settings, textvariable=self.day, width=16).grid(row=2, column=1, sticky="w", padx=12)
        tk.Label(settings, text="Разовый лимит, ₽:", bg="#F8FAFC", fg=TEXT_MAIN, font=("Segoe UI", 12)).grid(row=3, column=0, sticky="w", pady=5)
        ttk.Entry(settings, textvariable=self.one, width=16).grid(row=3, column=1, sticky="w", padx=12)

        make_btn(settings, "💾 Сохранить настройки защиты", self.save, bg=GREEN, hover=GREEN_HOVER).grid(row=4, column=0, columnspan=2, pady=(12, 0), sticky="w")

    def refresh(self):
        fill(self.tree, [(r["guardianship_id"], r["full_name"], "Включён" if r["second_contour_enabled"] else "Выключен",
                          "%.0f" % r["daily_limit"], "%.0f" % r["single_limit"])
                         for r in db.wards(self.user["user_id"])])

    def load(self):
        sel = self.tree.selection()
        if sel:
            v = self.tree.item(sel[0], "values")
            self.on.set(v[2] == "Включён")
            self.day.set(v[3])
            self.one.set(v[4])

    def save(self):
        gid = selected_id(self.tree)
        if gid:
            try:
                d_val, s_val = float(self.day.get()), float(self.one.get())
                if not all(math.isfinite(v) and v >= 0 for v in (d_val, s_val)):
                    raise ValueError("Лимиты должны быть неотрицательными конечными числами")
                db.update_guardianship(gid, self.on.get(), d_val, s_val)
            except ValueError:
                messagebox.showerror("Ошибка", "Укажите корректные неотрицательные числовые лимиты")
                return
            self.app.log(f"Обновлены лимиты опеки #{gid}: дневной={d_val:.0f} ₽, разовый={s_val:.0f} ₽")
            self.app.refresh_all()
            messagebox.showinfo("Сохранено", "Настройки защиты обновлены")


# ---------------------------------------------------------------- МАСТЕР
class InvoiceDialog(tk.Toplevel):
    def __init__(self, parent, order_id, service_name, on_done):
        super().__init__(parent)
        self.title("Счёт по заказу №%d (%s)" % (order_id, service_name))
        self.configure(bg=BG_MAIN)
        self.order_id, self.service_name, self.on_done, self.items = order_id, service_name, on_done, []
        self.geometry("660x500")
        self.title_v, self.qty_v, self.price_v = tk.StringVar(), tk.StringVar(value="1"), tk.StringVar()

        card, box = make_card(self, "Детализированная смета мастера (с ИИ-проверкой цены)", padx=16, pady=14)
        card.pack(fill="both", expand=True, padx=14, pady=14)

        row = tk.Frame(box, bg=BG_CARD)
        row.pack(fill="x", pady=(0, 10))
        for text, var, w in (("Наименование работы / материала", self.title_v, 26),
                             ("Кол-во", self.qty_v, 7), ("Цена, ₽", self.price_v, 10)):
            col = tk.Frame(row, bg=BG_CARD)
            col.pack(side="left", padx=(0, 8))
            tk.Label(col, text=text, bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 10, "bold")).pack(anchor="w")
            ttk.Entry(col, textvariable=var, width=w).pack(ipady=3)
        make_btn(row, "+ Добавить", self.add, bg=BLUE, hover=BLUE_HOVER, pady=6, padx=12).pack(side="left", pady=(16, 0))

        test_row = tk.Frame(box, bg=BG_CARD)
        test_row.pack(fill="x", pady=(0, 10))
        make_btn(test_row, "⚠ Заполнить тест оверпрайса (3500 + 1500 ₽)", self.fill_overprice,
                 bg=ORANGE, hover=ORANGE_HOVER, font=("Segoe UI", 10, "bold"), padx=10, pady=5).pack(side="left")

        f, self.tree = make_tree(box, [("t", "Наименование", 290), ("q", "Кол-во", 70), ("p", "Цена, ₽", 90), ("s", "Сумма, ₽", 90)], 6)
        f.pack(fill="both", expand=True)

        bottom = tk.Frame(box, bg=BG_CARD)
        bottom.pack(fill="x", pady=(12, 0))
        self.total = tk.Label(bottom, text="Итого: 0 ₽", bg=BG_CARD, fg=BLUE, font=("Segoe UI", 14, "bold"))
        self.total.pack(side="left")
        make_btn(bottom, "✔ Отправить на согласование", self.send, bg=GREEN, hover=GREEN_HOVER).pack(side="right")

    def _recalc(self):
        self.tree.delete(*self.tree.get_children())
        for idx, (t, q, p) in enumerate(self.items):
            tag = "even" if idx % 2 else "odd"
            self.tree.insert("", "end", values=(t, q, "%.0f" % p, "%.0f" % (q * p)), tags=(tag,))
        tot = sum(q * p for _, q, p in self.items)
        is_over, risk_txt = evaluate_price_risk(self.service_name, tot)
        self.total.config(text=f"Итого: {tot:.0f} ₽  ({risk_txt})", fg=ORANGE_HOVER if is_over else BLUE)

    def fill_overprice(self):
        self.items = [("Срочный ремонт / замена узла", 1.0, 3500.0), ("Комплект комплектующих", 1.0, 1500.0)]
        self._recalc()

    def add(self):
        try:
            q, p = float(self.qty_v.get().replace(",", ".")), float(self.price_v.get().replace(",", "."))
            assert q > 0 and p >= 0 and self.title_v.get().strip()
        except (ValueError, AssertionError):
            messagebox.showerror("Ошибка", "Заполните название, количество (>0) и цену числами", parent=self)
            return
        self.items.append((self.title_v.get().strip(), q, p))
        self._recalc()
        self.title_v.set("")
        self.price_v.set("")

    def send(self):
        if not self.items:
            messagebox.showwarning("Счёт", "Добавьте хотя бы одну позицию", parent=self)
            return
        inv_id = db.create_invoice(self.order_id, self.items)
        self.on_done(inv_id, sum(q * p for _, q, p in self.items))
        self.destroy()
        messagebox.showinfo("Счёт", "Счёт отправлен родственнику клиента на согласование")
class MasterOrders(tk.Frame):
    def __init__(self, parent, user, app):
        super().__init__(parent, bg=BG_MAIN)
        self.user, self.app = user, app
        card, box = make_card(self, "Кабинет мастера • Доступные и принятые заказы")
        card.pack(fill="both", expand=True)

        f, self.tree = make_tree(box, [("id", "№", 50), ("service", "Услуга", 210), ("client", "Клиент", 200),
                                       ("addr", "Адрес", 210), ("when", "Когда", 140), ("status", "Статус", 140)], height=8)
        f.pack(fill="both", expand=True, pady=(0, 12))

        row = tk.Frame(box, bg=BG_CARD)
        row.pack(anchor="w")
        make_btn(row, "✔ Принять заказ", self.accept, bg=GREEN, hover=GREEN_HOVER).pack(side="left", padx=(0, 10))
        make_btn(row, "📄 Выставить детализированную смету", self.invoice, bg=BLUE, hover=BLUE_HOVER).pack(side="left", padx=(0, 10))
        make_btn(row, "🔎 Подробнее", self.details, bg="#475569", hover="#334155").pack(side="left")

    def refresh(self):
        def tag_fn(r):
            if r[5] == ORDER_RU["paid"]:
                return "ok"
            if r[5] == ORDER_RU["accepted"]:
                return "warn"
            return "odd"
        fill(self.tree, [(r["order_id"], r["service"], r["client"], r["address"] or "", r["scheduled_at"],
                          ORDER_RU[r["status"]]) for r in db.master_orders(self.user["user_id"])], tag_fn)

    def details(self):
        oid = selected_id(self.tree)
        if oid is not None:
            show_order_details(self, oid)

    def accept(self):
        oid = selected_id(self.tree)
        if oid:
            ok, msg = db.accept_order(oid, self.user["user_id"])
            self.app.log(f"Мастер ({self.user['full_name']}) по заказу #{oid}: {msg}")
            (messagebox.showinfo if ok else messagebox.showwarning)("Заказ", msg)
            self.app.refresh_all()

    def invoice(self):
        oid = selected_id(self.tree)
        if not oid:
            return
        vals = self.tree.item(str(oid), "values")
        if vals[5] != ORDER_RU["accepted"]:
            messagebox.showwarning("Счёт", "Счёт можно выставить только по принятому заказу")
            return

        def on_sent(inv_id, total):
            self.app.log(f"Мастер выставил счёт #{inv_id} по заказу #{oid} на сумму {total:.0f} ₽")
            self.app.refresh_all()

        InvoiceDialog(self, oid, vals[1], on_sent)


# ---------------------------------------------------------------- АДМИНИСТРАТОР
class AdminMasters(tk.Frame):
    def __init__(self, parent, user, app):
        super().__init__(parent, bg=BG_MAIN)
        self.app = app
        card, box = make_card(self, "Модерация и верификация мастеров")
        card.pack(fill="both", expand=True)

        f, self.tree = make_tree(box, [("id", "№", 50), ("name", "Мастер", 280), ("spec", "Специализация", 200),
                                       ("ver", "Верифицирован", 140), ("rating", "Рейтинг", 90)], height=8)
        f.pack(fill="both", expand=True, pady=(0, 12))

        row = tk.Frame(box, bg=BG_CARD)
        row.pack(anchor="w")
        make_btn(row, "✔ Верифицировать", lambda: self.set(True), bg=GREEN, hover=GREEN_HOVER).pack(side="left", padx=(0, 10))
        make_btn(row, "✖ Снять верификацию", lambda: self.set(False), bg=RED, hover=RED_HOVER).pack(side="left")

    def refresh(self):
        def tag_fn(r):
            return "ok" if r[3] == "Да" else "danger"
        fill(self.tree, [(r["user_id"], r["full_name"], r["specialization"], "Да" if r["is_verified"] else "Нет",
                          r["rating"]) for r in db.all_masters()], tag_fn)

    def set(self, value):
        mid = selected_id(self.tree)
        if mid:
            db.set_verified(mid, value)
            self.app.log(f"Администратор изменил статус верификации мастера #{mid} -> {'Верифицирован' if value else 'Заблокирован'}")
            self.app.refresh_all()


class AdminDisputes(tk.Frame):
    def __init__(self, parent, user, app):
        super().__init__(parent, bg=BG_MAIN)
        self.app = app
        card, box = make_card(self, "Разрешение спорных ситуаций")
        card.pack(fill="both", expand=True)

        f, self.tree = make_tree(box, [("id", "№", 50), ("order", "Заказ", 70), ("who", "Кто открыл", 190),
                                       ("reason", "Причина", 290), ("status", "Статус", 100), ("res", "Решение", 230)], height=8)
        f.pack(fill="both", expand=True, pady=(0, 12))
        make_btn(box, "⚖ Закрыть спор с решением", self.resolve, bg=BLUE, hover=BLUE_HOVER).pack(anchor="w")

    def refresh(self):
        def tag_fn(r):
            return "warn" if r[4] == "Открыт" else "ok"
        fill(self.tree, [(r["dispute_id"], r["order_id"], r["who"], r["reason"],
                          "Открыт" if r["status"] == "open" else "Решён", r["resolution"]) for r in db.all_disputes()], tag_fn)

    def resolve(self):
        did = selected_id(self.tree)
        if did:
            text = simpledialog.askstring("Решение", "Введите решение по спору:")
            if text:
                db.resolve_dispute(did, text)
                self.app.log(f"Администратор закрыл спор #{did}: {text}")
                self.app.refresh_all()
class AdminOrders(tk.Frame):
    def __init__(self, parent, user, app):
        super().__init__(parent, bg=BG_MAIN)
        self.app = app
        self.search_var = tk.StringVar()
        self.filter_var = tk.StringVar(value="Все заказы")

        card, box = make_card(self, "Мониторинг всех заказов платформы")
        card.pack(fill="both", expand=True)

        toolbar = tk.Frame(box, bg=BG_CARD)
        toolbar.pack(fill="x", pady=(0, 10))

        tk.Label(toolbar, text="Поиск:", bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 11)).pack(side="left", padx=(0, 6))
        se = ttk.Entry(toolbar, textvariable=self.search_var, width=26)
        se.pack(side="left", padx=(0, 14))
        se.bind("<KeyRelease>", lambda _: self.refresh())

        tk.Label(toolbar, text="Статус:", bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 11)).pack(side="left", padx=(0, 6))
        cb = ttk.Combobox(
            toolbar, textvariable=self.filter_var, state="readonly", width=20,
            values=["Все заказы", "Новый", "Принят мастером", "Выставлен счёт", "Оплачен", "Отменён"]
        )
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda _: self.refresh())

        make_btn(toolbar, "🗑 Сбросить БД", self.reset_db, bg="#475569", hover="#334155",
                 font=("Segoe UI", 10, "bold"), padx=12, pady=6).pack(side="right", padx=(8, 0))
        make_btn(toolbar, "📊 Экспорт в CSV", self.export_csv, bg="#0284C7", hover="#0369A1",
                 font=("Segoe UI", 10, "bold"), padx=12, pady=6).pack(side="right", padx=(8, 0))
        make_btn(toolbar, "💾 Копия БД", self.backup_db, bg=GREEN, hover=GREEN_HOVER,
                 font=("Segoe UI", 10, "bold"), padx=10, pady=6).pack(side="right")

        f, self.tree = make_tree(box, [("id", "№", 55), ("client", "Клиент", 210), ("master", "Мастер", 190),
                                       ("service", "Услуга", 210), ("when", "Когда", 140), ("status", "Статус", 140)], height=7)
        f.pack(fill="both", expand=True)
        make_btn(box, "🔎 Подробности выбранного заказа", self.details, bg=BLUE,
                 hover=BLUE_HOVER, pady=7).pack(anchor="w", pady=(12, 0))
        self._visible_rows = []

    def details(self):
        oid = selected_id(self.tree)
        if oid is not None:
            show_order_details(self, oid)

    def refresh(self):
        q = self.search_var.get().strip().lower()
        flt = self.filter_var.get()
        rows = []
        for r in db.all_orders():
            st_ru = ORDER_RU[r["status"]]
            if flt != "Все заказы" and st_ru != flt:
                continue
            searchable = " ".join(str(v or "") for v in (r["order_id"], r["service"], r["client"], r["master"]))
            if q and q not in searchable.lower():
                continue
            rows.append((r["order_id"], r["client"], r["master"] or "—", r["service"], r["scheduled_at"], st_ru))

        def tag_fn(row):
            if row[5] == ORDER_RU["paid"]:
                return "ok"
            if row[5] == ORDER_RU["invoiced"]:
                return "warn"
            return "odd"

        self._visible_rows = rows
        fill(self.tree, rows, tag_fn)

    def export_csv(self):
        fname = filedialog.asksaveasfilename(
            parent=self, title="Экспорт отфильтрованных заказов", defaultextension=".csv",
            initialfile="bytservice_orders.csv", filetypes=[("CSV таблица", "*.csv")]
        )
        if not fname:
            return
        with open(fname, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f, delimiter=";")
            writer.writerow(["ID", "Клиент", "Мастер", "Услуга", "Дата визита", "Статус"])
            writer.writerows(self._visible_rows)
        self.app.log(f"Администратор выгрузил {len(self._visible_rows)} заказов в {fname}")
        messagebox.showinfo("Экспорт завершён", f"Выгружено строк: {len(self._visible_rows)}\nФайл: {fname}")

    def backup_db(self):
        fname = filedialog.asksaveasfilename(
            parent=self, title="Создать резервную копию SQLite", defaultextension=".db",
            initialfile=f"bytservice_backup_{datetime.now():%Y%m%d_%H%M}.db",
            filetypes=[("SQLite база данных", "*.db")]
        )
        if not fname:
            return
        try:
            with db.get_conn() as source, sqlite3.connect(fname) as destination:
                source.backup(destination)
        except (OSError, sqlite3.Error) as exc:
            messagebox.showerror("Резервная копия", str(exc))
            return
        self.app.log(f"Создана резервная копия базы: {fname}")
        messagebox.showinfo("Резервная копия", f"Данные сохранены в:\n{fname}")

    def reset_db(self):
        if messagebox.askyesno("Сброс БД", "Пересоздать базу marketplace.db с начальными тестовыми данными?"):
            db.init_db(reset=True)
            self.app.log("База данных сброшена к исходному состоянию")
            self.app.refresh_all()


TABS = {
    "client": [("1. Новый заказ (ИИ)", ClientNewOrder), ("2. Мои заказы и чеки", ClientOrders)],
    "relative": [("1. Счета на оплату", RelativeInvoices), ("2. Защита и лимиты", RelativeLimits)],
    "master": [("1. Рабочие заказы и сметы", MasterOrders)],
    "admin": [("1. Мастера", AdminMasters), ("2. Споры", AdminDisputes), ("3. Все заказы и экспорт", AdminOrders)],
}
# ---------------------------------------------------------------- ГЛАВНОЕ ОКНО
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("БытСервис 2.1 — учебный прототип • Python / Tkinter / SQLite")
        self.geometry("1220x800")
        self.minsize(1040, 680)
        self.configure(bg=BG_MAIN)
        self.logs = []

        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(".", font=("Segoe UI", 11), background=BG_MAIN, foreground=TEXT_MAIN)
        style.configure("TEntry", padding=6, fieldbackground="#FFFFFF")
        style.configure("Treeview", rowheight=32, font=("Segoe UI", 11),
                        background="#FFFFFF", fieldbackground="#FFFFFF", borderwidth=0)
        style.configure("Treeview.Heading", font=("Segoe UI", 11, "bold"),
                        background="#E2E8F0", foreground=TEXT_MAIN, relief="flat", padding=(8, 8))
        style.map("Treeview", background=[("selected", "#DBEAFE")], foreground=[("selected", BLUE)])

        self.bind_all("<F1>", lambda _: self.show_help())
        self.bind_all("<Control-r>", lambda _: self.refresh_all())
        self.show_login()

    def show_help(self):
        text = (
            "БЫТСЕРВИС • СПРАВКА\n\n"
            "Клиент: оформляйте заявку текстом, просматривайте заказы и чеки.\n"
            "Мастер: принимайте заявки и выставляйте сметы.\n"
            "Родственник: проверяйте счета и устанавливайте лимиты.\n"
            "Администратор: проверяйте мастеров, споры, заказы, отчёты и резервную копию.\n\n"
            "F1 — справка; Ctrl+R — обновить данные.\n\n"
            "Важно: распознавание текста выполняется по ключевым словам; "
            "запись голоса и списание реальных денег не выполняются. "
            "Это учебная демонстрация, не настоящий банк или ИИ-сервис."
        )
        messagebox.showinfo("Справка • БытСервис", text, parent=self)

    def clear(self):
        for w in self.winfo_children():
            w.destroy()

    def log(self, msg):
        ts = datetime.now().strftime("%H:%M:%S")
        self.logs.insert(0, f"[{ts}] {msg}")
        if hasattr(self, "log_box") and self.log_box.winfo_exists():
            self.log_box.delete(0, tk.END)
            for line in self.logs[:40]:
                self.log_box.insert(tk.END, line)

    def _quick_fill(self, phone):
        self.phone.set(phone)
        self.pwd.set("1234")

    def show_login(self):
        self.clear()
        tk.Frame(self, bg=BLUE, height=8).pack(fill="x")

        wrapper = tk.Frame(self, bg=BG_MAIN)
        wrapper.place(relx=0.5, rely=0.5, anchor="center")

        card, box = make_card(wrapper, padx=38, pady=30)
        card.pack()

        tk.Label(box, text="🛡 БЫТСЕРВИС", bg=BG_CARD, fg=GREEN,
                 font=("Segoe UI", 14, "bold")).pack(anchor="center")
        tk.Label(box, text="Маркетплейс бытовых услуг\nс ИИ-Защитником", bg=BG_CARD, fg=BLUE,
                 font=("Segoe UI", 22, "bold"), justify="center").pack(pady=(4, 6))
        tk.Label(box, text="Платформа безопасных бытовых услуг (60+) • SQLite + Второй контур",
                 bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 11)).pack(pady=(0, 20))

        form = tk.Frame(box, bg=BG_CARD)
        form.pack(fill="x")
        self.phone, self.pwd = tk.StringVar(), tk.StringVar()

        tk.Label(form, text="Номер телефона", bg=BG_CARD, fg=TEXT_MAIN,
                 font=("Segoe UI", 11, "bold")).pack(anchor="w")
        ttk.Entry(form, textvariable=self.phone, width=34, font=("Segoe UI", 13)).pack(fill="x", pady=(4, 12))

        tk.Label(form, text="Пароль", bg=BG_CARD, fg=TEXT_MAIN,
                 font=("Segoe UI", 11, "bold")).pack(anchor="w")
        e = ttk.Entry(form, textvariable=self.pwd, show="•", width=34, font=("Segoe UI", 13))
        e.pack(fill="x", pady=(4, 18))
        e.bind("<Return>", lambda _: self.do_login())

        make_btn(form, "Войти в систему", self.do_login, bg=BLUE, hover=BLUE_HOVER,
                 font=("Segoe UI", 13, "bold"), pady=11).pack(fill="x")

        tk.Frame(box, bg=BORDER, height=1).pack(fill="x", pady=(20, 12))
        tk.Label(box, text="Быстрый вход для демонстрации (пароль 1234):",
                 bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(0, 8))

        demo_accounts = [
            ("👵 Клиент (Мария)", "+70000000002"),
            ("👨 Родственник (Алексей)", "+70000000003"),
            ("🔧 Мастер (проверен)", "+70000000004"),
            ("⚠ Мастер (не проверен)", "+70000000006"),
            ("🛡 Администратор", "+70000000001"),
        ]
        grid = tk.Frame(box, bg=BG_CARD)
        grid.pack(fill="x")
        for idx, (label, ph) in enumerate(demo_accounts):
            b = make_btn(grid, label, lambda p=ph: self._quick_fill(p),
                         bg="#F1F5F9", hover="#E2E8F0", fg=TEXT_MAIN,
                         font=("Segoe UI", 10, "bold"), padx=10, pady=7)
            b.grid(row=idx // 2, column=idx % 2, sticky="ew", padx=3, pady=3)
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=1)

    def do_login(self):
        user = db.login(self.phone.get(), self.pwd.get())
        if not user:
            messagebox.showerror("Вход", "Неверный телефон или пароль")
            return
        self.log(f"Вход в систему: {user['full_name']} ({ROLE_RU[user['role']]})")
        self.show_main(user)

    def show_main(self, user):
        self.clear()
        self.current_user = user

        top = tk.Frame(self, bg=BLUE, height=62, padx=22)
        top.pack(fill="x")
        top.pack_propagate(False)

        tk.Label(top, text="🛡 БЫТСЕРВИС", font=("Segoe UI", 17, "bold"), bg=BLUE, fg="#FFFFFF").pack(side="left")
        tk.Label(top, text=f"  |  {user['full_name']} ({ROLE_RU[user['role']]})",
                 font=("Segoe UI", 12), bg=BLUE, fg="#CBD5E1").pack(side="left")

        make_btn(top, "❔ Справка", self.show_help, bg=BLUE_HOVER, hover="#334155",
                 font=("Segoe UI", 11, "bold"), padx=12, pady=6).pack(side="right", padx=(0, 8), pady=13)
        make_btn(top, "⟳ Обновить", self.refresh_all, bg=BLUE_HOVER, hover="#334155",
                 font=("Segoe UI", 11, "bold"), padx=12, pady=6).pack(side="right", padx=(0, 8), pady=13)
        make_btn(top, "Выйти", self.show_login, bg=BLUE_HOVER, hover=RED,
                 font=("Segoe UI", 11, "bold"), padx=14, pady=6).pack(side="right", pady=13)
        tk.Label(top, text="● Защита платежей: учебная модель", font=("Segoe UI", 11, "bold"),
                 bg=GREEN, fg="#FFFFFF", padx=12, pady=5).pack(side="right", padx=(0, 12), pady=15)
        tk.Label(top, text="SQLite: marketplace.db", font=("Segoe UI", 10),
                 bg=BLUE_HOVER, fg="#E2E8F0", padx=10, pady=5).pack(side="right", padx=(0, 10), pady=16)

        container = tk.Frame(self, bg=BG_MAIN)
        container.pack(fill="both", expand=True)

        sidebar = tk.Frame(container, bg=SIDEBAR_BG, width=250, padx=14, pady=18)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        tk.Label(sidebar, text="РАЗДЕЛЫ КАБИНЕТА", font=("Segoe UI", 10, "bold"),
                 bg=SIDEBAR_BG, fg="#94A3B8").pack(anchor="w", padx=8, pady=(0, 10))

        self.frames = {}
        self.nav_btns = {}

        workspace = tk.Frame(container, bg=BG_MAIN, padx=20, pady=14)
        workspace.pack(side="right", fill="both", expand=True)

        kpi_row = tk.Frame(workspace, bg=BG_MAIN)
        kpi_row.pack(fill="x", pady=(0, 12))
        self.kpi_lbls = {}
        kpis = get_role_kpis(user)
        for idx, (title, value, color) in enumerate(kpis):
            c = tk.Frame(kpi_row, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1, padx=14, pady=8)
            c.pack(side="left", fill="x", expand=True, padx=(0 if idx == 0 else 10, 0))
            tk.Label(c, text=title, font=("Segoe UI", 10), bg=BG_CARD, fg=TEXT_MUTED).pack(anchor="w")
            lbl = tk.Label(c, text=value, font=("Segoe UI", 17, "bold"), bg=BG_CARD, fg=color)
            lbl.pack(anchor="w")
            self.kpi_lbls[idx] = (c, lbl)

        content = tk.Frame(workspace, bg=BG_MAIN)
        content.pack(fill="both", expand=True)

        for title, cls in TABS[user["role"]]:
            frame = cls(content, user, self)
            self.frames[title] = frame
            btn = tk.Button(
                sidebar, text=title, font=("Segoe UI", 12, "bold"), anchor="w",
                padx=14, pady=11, relief="flat", bd=0, cursor="hand2",
                command=lambda t=title: self.switch_tab(t)
            )
            btn.pack(fill="x", pady=4)
            self.nav_btns[title] = btn

        hint = tk.Frame(sidebar, bg="#16325C", padx=12, pady=12)
        hint.pack(side="bottom", fill="x")
        tk.Label(hint, text="СЦЕНАРИЙ ЗАЩИТЫ:", font=("Segoe UI", 10, "bold"),
                 bg="#16325C", fg="#38BDF8").pack(anchor="w")
        tk.Label(
            hint,
            text="1. Клиент создаёт заказ\n2. Мастер выставляет счёт\n3. Родственник одобряет\n4. Учебная имитация оплаты",
            font=("Segoe UI", 10), justify="left", bg="#16325C", fg="#E2E8F0"
        ).pack(anchor="w", pady=(4, 0))

        tk.Label(workspace, text="Журнал безопасности и аудита действий (в реальном времени):",
                 font=("Segoe UI", 11, "bold"), bg=BG_MAIN, fg=TEXT_MAIN).pack(anchor="w", pady=(10, 4))
        self.log_box = tk.Listbox(workspace, font=("Consolas", 10), height=4,
                                  bg="#0F172A", fg="#E2E8F0", selectbackground="#334155", bd=0)
        self.log_box.pack(fill="x")
        for line in self.logs[:40]:
            self.log_box.insert(tk.END, line)

        first_tab = TABS[user["role"]][0][0]
        self.switch_tab(first_tab)

    def switch_tab(self, title):
        for t, f in self.frames.items():
            if t == title:
                f.pack(fill="both", expand=True)
            else:
                f.pack_forget()
        for t, b in self.nav_btns.items():
            b.config(bg=BLUE if t == title else SIDEBAR_BG, fg="#FFFFFF" if t == title else "#CBD5E1")
        self.refresh_all()

    def refresh_all(self):
        if hasattr(self, "kpi_lbls") and hasattr(self, "current_user"):
            for i, (title, val, _) in enumerate(get_role_kpis(self.current_user)):
                self.kpi_lbls[i][1].config(text=val)
        if hasattr(self, "frames"):
            for f in self.frames.values():
                if hasattr(f, "refresh"):
                    f.refresh()


if __name__ == "__main__":
    db.init_db()
    App().mainloop()
