#!/usr/bin/env python3
"""Read-only local report of current Nyan Wallet collectible activity."""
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

def literal_database(source):
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr in ("setdefault", "__setitem__") and len(node.args) >= 2:
                if all(isinstance(a, ast.Constant) and isinstance(a.value, str) for a in node.args[:2]):
                    if node.args[0].value == "DATABASE_URL":
                        return node.args[1].value
            if node.func.attr == "update" and node.args and isinstance(node.args[0], ast.Dict):
                for key, value in zip(node.args[0].keys, node.args[0].values):
                    if isinstance(key, ast.Constant) and key.value == "DATABASE_URL" and isinstance(value, ast.Constant) and isinstance(value.value, str):
                        return value.value
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            for target in node.targets:
                if isinstance(target, ast.Subscript) and isinstance(target.slice, ast.Constant) and target.slice.value == "DATABASE_URL":
                    return node.value.value
    return None

def database_url():
    if os.getenv("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    if ENTRY.is_file():
        value = literal_database(ENTRY.read_text(encoding="utf-8", errors="replace"))
        if value:
            return value
    for path in (STAGE / ".env", HOME / "nyan-wallet-private/.env",
                 HOME / "nyan-wallet/.env", HOME / "new_bot/.env"):
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            match = re.match(r"^\s*(?:export\s+)?DATABASE_URL\s*=\s*(.*?)\s*$", line)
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
                os.execv(str(path), [str(path), str(Path(__file__).resolve())])
    raise SystemExit("Не найден Python с PostgreSQL-драйвером. Запустите скрипт через Python окружения кошелька.")

def safe_name(uid, username, first):
    name = "@" + username if username else first or "Пользователь"
    name = "".join(c for c in str(name) if not unicodedata.category(c).startswith("C"))[:60]
    return f"{name} ({uid})"

def stamp(value):
    return value.astimezone(ZoneInfo("Europe/Moscow")).strftime("%d.%m.%Y %H:%M")

def main():
    url = database_url()
    if not url:
        raise SystemExit("DATABASE_URL не найден в окружении, WSGI или известных .env. Секреты не выводились.")
    if url.startswith("postgresql+psycopg://") or url.startswith("postgresql+psycopg2://"):
        url = "postgresql://" + url.split("://", 1)[1]
    if not url.startswith(("postgresql://", "postgres://")):
        raise SystemExit("Неподдерживаемый тип базы. Изменений нет.")
    driver_python()
    try:
        try:
            import psycopg
            conn = psycopg.connect(url, connect_timeout=15)
        except ImportError:
            import psycopg2
            conn = psycopg2.connect(url, connect_timeout=15)
        with conn:
            with conn.cursor() as cur:
                cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                cur.execute("SET LOCAL statement_timeout = '20s'")
                cur.execute("SELECT completed_at FROM nyan_collectible_migrations WHERE name = 'reset_zero_v1'")
                row = cur.fetchone()
                since = row[0] if row else None
                cur.execute("SELECT count(*) FROM nyan_collectible_items")
                count = cur.fetchone()[0]
                cur.execute("SELECT count(*) FROM nyan_collectible_specials")
                special = cur.fetchone()[0]
                print("=== Нянмишка ===")
                print(f"Обычных экземпляров {count} из 30")
                print(f"Особых #000 {special}")
                if since:
                    print("Статистика после сброса", stamp(since), "МСК")
                cur.execute("""
                    SELECT e.created_at, e.kind, e.serial, e.actor_id, a.username, a.first_name,
                           e.recipient_id, b.username, b.first_name, e.anonymous
                    FROM nyan_collectible_events e
                    LEFT JOIN users a ON a.telegram_id = e.actor_id
                    LEFT JOIN users b ON b.telegram_id = e.recipient_id
                    WHERE (%s::timestamptz IS NULL OR e.created_at >= %s::timestamptz)
                    ORDER BY e.created_at, e.id
                """, (since, since))
                rows = cur.fetchall()
                purchases = sum(r[1] == "purchase" for r in rows)
                transfers = sum(r[1] == "transfer" for r in rows)
                print(f"Покупок {purchases}, передач {transfers}")
                print("\n=== История ===")
                if not rows:
                    print("Операций после сброса нет.")
                for date, kind, serial, actor, au, af, recipient, ru, rf, anonymous in rows:
                    sender = safe_name(actor, au, af)
                    if kind == "transfer":
                        target = safe_name(recipient, ru, rf)
                        print(f"{stamp(date)} | #{serial:03} | {sender} → {target}" + (" | анонимно" if anonymous else ""))
                    elif kind == "purchase":
                        print(f"{stamp(date)} | #{serial:03} | покупка | {sender}")
                    else:
                        print(f"{stamp(date)} | #{serial:03} | {kind} | {sender}")
                print("\n=== Текущие владельцы ===")
                cur.execute("""
                    SELECT i.serial, i.owner_id, u.username, u.first_name
                    FROM nyan_collectible_items i LEFT JOIN users u ON u.telegram_id=i.owner_id
                    UNION ALL
                    SELECT 0, s.owner_id, u.username, u.first_name
                    FROM nyan_collectible_specials s LEFT JOIN users u ON u.telegram_id=s.owner_id
                    ORDER BY 1, 2
                """)
                for serial, owner, username, first in cur.fetchall():
                    print(f"#{serial:03} | {safe_name(owner, username, first)}")
        conn.close()
    except Exception as exc:
        # Database exceptions can include connection details. Never print them.
        raise SystemExit("Не удалось прочитать отчёт. Тип ошибки: " + type(exc).__name__ + ". Изменений нет.")

if __name__ == "__main__":
    main()
