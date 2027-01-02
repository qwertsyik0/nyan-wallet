#!/usr/bin/env python3
"""Set a special wallet number and queue a personal greeting."""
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



def main():
    if len(sys.argv) != 4 or sys.argv[1] != "--set" or not all(v.isdigit() for v in sys.argv[2:]):
        raise SystemExit("Использование: set_wallet_sixes.py --set USER_ID OWNER_ID")
    uid, owner = map(int, sys.argv[2:])
    if uid == owner or min(uid, owner) <= 0:
        raise SystemExit("Некорректные ID.")
    configured = database_url("OWNER_TELEGRAM_ID")
    if configured and str(configured).strip() != str(owner):
        raise SystemExit("ID владельца не совпадает с конфигурацией. Изменений нет.")
    url = database_url()
    if not url:
        raise SystemExit("DATABASE_URL не найден. Секреты не выводились.")
    if url.startswith(("postgresql+psycopg://", "postgresql+psycopg2://")):
        url = "postgresql://" + url.split("://", 1)[1]
    if not url.startswith(("postgresql://", "postgres://")):
        raise SystemExit("Неподдерживаемый тип базы.")
    driver_python()
    number = "666666666666"
    try:
        try:
            import psycopg
            conn = psycopg.connect(url, connect_timeout=15)
        except ImportError:
            import psycopg2
            conn = psycopg2.connect(url, connect_timeout=15)
        with conn:
            with conn.cursor() as cur:
                cur.execute("SET LOCAL statement_timeout = '30s'")
                cur.execute("SELECT telegram_id, username, first_name FROM users WHERE telegram_id IN (%s,%s) ORDER BY telegram_id FOR UPDATE", (uid, owner))
                users = {r[0]: r for r in cur.fetchall()}
                if uid not in users or owner not in users:
                    raise RuntimeError("user missing")
                username = users[owner][1]
                signer = "@" + username if username and re.fullmatch(r"[A-Za-z0-9_]{5,32}", username) else "владельца Nyan Wallet"
                cur.execute("SELECT telegram_id FROM wallet_custom_numbers WHERE number=%s FOR UPDATE", (number,))
                taken = cur.fetchone()
                if taken and taken[0] != uid:
                    raise RuntimeError("number already assigned")
                cur.execute("SELECT request_id, number FROM wallet_custom_numbers WHERE telegram_id=%s FOR UPDATE", (uid,))
                current = cur.fetchone()
                key = f"owner-wallet-sixes:{uid}:v1"
                cur.execute("SELECT id FROM telegram_relay_outbox WHERE source_key=%s", (key,))
                queued = cur.fetchone()
                if current and current[1] == number and queued:
                    print("Номер уже установлен, уведомление было поставлено в очередь ранее.")
                    return
                if current:
                    request_id = current[0]
                else:
                    cur.execute("""SELECT id FROM spend_requests WHERE telegram_id=%s AND status='fulfilled'
                        AND reward_title ILIKE '%%Смена номера/дизайна кошелька%%'
                        ORDER BY id DESC LIMIT 1 FOR UPDATE""", (uid,))
                    previous = cur.fetchone()
                    if not previous:
                        raise RuntimeError("wallet number request missing")
                    request_id = previous[0]
                    cur.execute("SELECT 1 FROM wallet_custom_numbers WHERE request_id=%s", (request_id,))
                    if cur.fetchone():
                        raise RuntimeError("request already linked")
                body = '💗 Любимой Лоночке дарю\nШестёрки в номере с теплом.\nТебя я искренне ценю,\nПусть счастье наполняет дом!\n\nТвой номер кошелька NYAN 6666 6666 6666\nС любовью, ' + signer
                if current:
                    cur.execute("""UPDATE wallet_custom_numbers SET number=%s, notice_body=%s,
                        notice_state='queued', notice_message_id=NULL, created_at=now() WHERE telegram_id=%s""",
                        (number, body, uid))
                else:
                    cur.execute("""INSERT INTO wallet_custom_numbers
                        (telegram_id,number,request_id,created_at,notice_body,notice_state)
                        VALUES (%s,%s,%s,now(),%s,'queued')""", (uid, number, request_id, body))
                cur.execute("""INSERT INTO wallet_notifications (telegram_id,kind,title,body,is_read,created_at)
                    VALUES (%s,'wallet_number','Новый номер кошелька',%s,false,now())""", (uid, body))
                cur.execute("""INSERT INTO telegram_relay_outbox (source_key,chat_id,body,state,attempts,created_at)
                    VALUES (%s,%s,%s,'pending',0,now()) ON CONFLICT (source_key) DO NOTHING""", (key, uid, body))
        conn.close()
        print("Номер NYAN 6666 6666 6666 установлен. Личное уведомление в очереди Telegram.")
    except Exception as exc:
        raise SystemExit("Изменение не подтверждено. Тип ошибки: " + type(exc).__name__ +
                         ". Проверьте номер перед повтором.")

if __name__ == "__main__":
    main()
