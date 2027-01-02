#!/usr/bin/env python3
"""Issue three explicitly authorized prizes for cancelled requests 27–29."""
import ast
import datetime
import importlib.util
import os
from pathlib import Path
import re
import subprocess
import sys
import unicodedata
from zoneinfo import ZoneInfo

HOME = Path.home()
STAGE = HOME / "nyan-wallet-private/site-preparation"
ENTRY = HOME / "domains/nyanwallet.ru/public_html/nyan_api.wsgi"

def literal_database(source, setting="DATABASE_URL"):
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr in ("setdefault", "__setitem__") and len(node.args) >= 2:
                if all(isinstance(a, ast.Constant) and isinstance(a.value, str) for a in node.args[:2]):
                    if node.args[0].value == setting:
                        return node.args[1].value
            if node.func.attr == "update" and node.args and isinstance(node.args[0], ast.Dict):
                for key, value in zip(node.args[0].keys, node.args[0].values):
                    if isinstance(key, ast.Constant) and key.value == setting and isinstance(value, ast.Constant) and isinstance(value.value, str):
                        return value.value
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            for target in node.targets:
                if isinstance(target, ast.Subscript) and isinstance(target.slice, ast.Constant) and target.slice.value == setting:
                    return node.value.value
    return None

def database_url(setting="DATABASE_URL"):
    if os.getenv(setting):
        return os.environ[setting]
    if ENTRY.is_file():
        value = literal_database(ENTRY.read_text(encoding="utf-8", errors="replace"), setting)
        if value:
            return value
    for path in (STAGE / ".env", HOME / "nyan-wallet-private/.env",
                 HOME / "nyan-wallet/.env", HOME / "new_bot/.env"):
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            match = re.match(r"^\s*(?:export\s+)?" + re.escape(setting) + r"\s*=\s*(.*?)\s*$", line)
            if match:
                value = match.group(1).strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
                    value = value[1:-1]
                if value:
                    return value
    return None

def driver_python():
    if any(importlib.util.find_spec(m) for m in ("psycopg", "psycopg2")):
        return
    candidates = [HOME / "nyan-wallet/.venv/bin/python", HOME / "nyan-wallet-private/.venv/bin/python",
                  STAGE / ".venv/bin/python", HOME / ".venv/bin/python"]
    for path in candidates:
        if path.is_file():
            result = subprocess.run([str(path), "-c",
                "import importlib.util,sys;sys.exit(not any(importlib.util.find_spec(x) for x in ('psycopg','psycopg2')))"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
            if result.returncode == 0:
                os.execv(str(path), [str(path), str(Path(__file__).resolve()), *sys.argv[1:]])
    raise SystemExit("Не найден Python с PostgreSQL-драйвером. Запустите скрипт через Python окружения кошелька.")

def safe_name(uid, username, first):
    name = "@" + username if username else first or "Пользователь"
    name = "".join(c for c in str(name) if not unicodedata.category(c).startswith("C"))[:60]
    return f"{name} ({uid})"

def stamp(value):
    return value.astimezone(ZoneInfo("Europe/Moscow")).strftime("%d.%m.%Y %H:%M")


import secrets

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"

def queue_owner_copy(cur, owner, uid, ident, body):
    copy = f"📋 Копия выдачи\nПолучатель Telegram ID {uid}\n{body}"
    cur.execute("""INSERT INTO telegram_relay_outbox
        (source_key,chat_id,body,state,attempts,created_at)
        VALUES (%s,%s,%s,'pending',0,now()) ON CONFLICT (source_key) DO NOTHING""",
        (f"manual-prize:{ident}:owner-copy:v1", owner, copy))

def main():
    if len(sys.argv) != 4 or sys.argv[1] != "--issue" or not all(x.isdigit() for x in sys.argv[2:]):
        raise SystemExit("Использование: issue_random_prizes.py --issue USER_ID OWNER_ID")
    UID, OWNER = map(int, sys.argv[2:])
    if UID == OWNER or min(UID, OWNER) <= 0:
        raise SystemExit("Некорректные ID.")
    configured_owner = database_url("OWNER_TELEGRAM_ID")
    if configured_owner and str(configured_owner).strip() != str(OWNER):
        raise SystemExit("ID копии не совпадает с владельцем в конфигурации. Изменений нет.")
    url = database_url()
    if not url:
        raise SystemExit("DATABASE_URL не найден. Секреты не выводились.")
    if url.startswith(("postgresql+psycopg://", "postgresql+psycopg2://")):
        url = "postgresql://" + url.split("://", 1)[1]
    if not url.startswith(("postgresql://", "postgres://")):
        raise SystemExit("Неподдерживаемый тип базы.")
    driver_python()
    try:
        try:
            import psycopg
            conn = psycopg.connect(url, connect_timeout=15)
        except ImportError:
            import psycopg2
            conn = psycopg2.connect(url, connect_timeout=15)
        results = []
        with conn:
            with conn.cursor() as cur:
                cur.execute("SET LOCAL statement_timeout = '30s'")
                cur.execute("SELECT pg_advisory_xact_lock(735104927)")
                cur.execute("""CREATE TABLE IF NOT EXISTS nyan_manual_prize_awards (
                    request_id INTEGER PRIMARY KEY, telegram_id BIGINT NOT NULL,
                    award_type TEXT NOT NULL, code VARCHAR(7) UNIQUE,
                    amount INTEGER, created_at TIMESTAMPTZ NOT NULL DEFAULT now())""")
                cur.execute("""SELECT id, telegram_id, reward_title, status FROM spend_requests
                    WHERE id IN (27,28,29) ORDER BY id FOR UPDATE""")
                requests = cur.fetchall()
                if len(requests) != 3 or any(r[1] != UID or "случайный подарок" not in r[2].lower() for r in requests):
                    raise RuntimeError("request mismatch")
                cur.execute("SELECT 1 FROM users WHERE telegram_id=%s", (OWNER,))
                if not cur.fetchone():
                    raise RuntimeError("owner missing")
                cur.execute("SELECT balance FROM users WHERE telegram_id=%s FOR UPDATE", (UID,))
                if not cur.fetchone():
                    raise RuntimeError("user missing")
                for ident, uid, title, status in requests:
                    cur.execute("SELECT award_type, code, amount FROM nyan_manual_prize_awards WHERE request_id=%s", (ident,))
                    existing = cur.fetchone()
                    if existing:
                        if status != "fulfilled":
                            raise RuntimeError("inconsistent award status")
                        cur.execute("SELECT owner_comment FROM spend_request_meta WHERE request_id=%s", (ident,))
                        saved = cur.fetchone()
                        if not saved or not saved[0]:
                            raise RuntimeError("award description missing")
                        queue_owner_copy(cur, OWNER, UID, ident, saved[0])
                        results.append((ident, "уже выдано, копия в очереди", existing[1] or "50 нянкоинов"))
                        continue
                    if status != "cancelled":
                        raise RuntimeError("request is not cancelled")
                    code = None
                    amount = None
                    if ident in (27, 28):
                        for _ in range(100):
                            candidate = "".join(secrets.choice(ALPHABET) for _ in range(7))
                            cur.execute("SELECT 1 FROM nyan_manual_prize_awards WHERE code=%s", (candidate,))
                            if cur.fetchone():
                                continue
                            cur.execute("SELECT to_regclass('promo_codes')")
                            if cur.fetchone()[0]:
                                cur.execute("SELECT 1 FROM promo_codes WHERE upper(code)=%s LIMIT 1", (candidate,))
                                if cur.fetchone():
                                    continue
                            code = candidate
                            break
                        if not code:
                            raise RuntimeError("code generation failed")
                    if ident == 27:
                        kind = "account_discount_15"
                        body = (f"🎁 Заявка #{ident} выполнена.\nВам доступна скидка 15% на покупку аккаунта.\n"
                                f"Промокод {code}\nПредоставьте продавцу перед покупкой.")
                    elif ident == 28:
                        kind = "stars_rate_1_49"
                        body = (f"⭐ Заявка #{ident} выполнена.\nОдна покупка Telegram Stars по курсу 1,49 за звезду.\n"
                                f"Промокод {code}\nПредоставьте продавцу перед покупкой.")
                    else:
                        kind, amount = "nyan_credits", 50
                        body = (f"🐾 Заявка #{ident} выполнена. Вам начислено 50 нянкоинов!\n"
                                "Нянкоины в кошельке звенят,\nПусть добрые новости чаще летят!")
                        cur.execute("UPDATE users SET balance=balance+%s WHERE telegram_id=%s", (amount, UID))
                        cur.execute("""INSERT INTO transactions (telegram_id, amount, operation_type, description, created_at)
                            VALUES (%s,%s,'owner_grant',%s,now())""", (UID, amount, f"Награда за заявку #{ident}"))
                    cur.execute("""INSERT INTO nyan_manual_prize_awards
                        (request_id, telegram_id, award_type, code, amount) VALUES (%s,%s,%s,%s,%s)""",
                        (ident, UID, kind, code, amount))
                    cur.execute("UPDATE spend_requests SET status='fulfilled', processed_at=now() WHERE id=%s", (ident,))
                    cur.execute("""INSERT INTO spend_request_meta (request_id, owner_comment, updated_at)
                        VALUES (%s,%s,now()) ON CONFLICT (request_id) DO UPDATE
                        SET owner_comment=EXCLUDED.owner_comment, updated_at=EXCLUDED.updated_at""", (ident, body))
                    cur.execute("""INSERT INTO wallet_notifications (telegram_id, kind, title, body, is_read, created_at)
                        VALUES (%s,'reward_status','Приз выдан',%s,false,now())""", (UID, body))
                    cur.execute("""INSERT INTO telegram_relay_outbox
                        (source_key,chat_id,body,state,attempts,created_at)
                        VALUES (%s,%s,%s,'pending',0,now())""", (f"manual-prize:{ident}:v1", UID, body))
                    queue_owner_copy(cur, OWNER, UID, ident, body)
                    results.append((ident, "выдано, уведомление и копия в очереди", code or "50 нянкоинов"))
        conn.close()
        for ident, state, prize in results:
            print(f"#{ident} | {state} | {prize}")
    except Exception as exc:
        # Never disclose connection strings or credentials in terminal output.
        raise SystemExit("Выдача не завершена. Тип ошибки: " + type(exc).__name__ +
                         ". Транзакция отменена. Проверьте заявки перед повтором.")

if __name__ == "__main__":
    main()
