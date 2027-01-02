#!/usr/bin/env python3
"""Read-only Nyan Wallet prize redemption report."""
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
                os.execv(str(path), [str(path), str(Path(__file__).resolve()), *sys.argv[1:]])
    raise SystemExit("Не найден Python с PostgreSQL-драйвером. Запустите скрипт через Python окружения кошелька.")

def safe_name(uid, username, first):
    name = "@" + username if username else first or "Пользователь"
    name = "".join(c for c in str(name) if not unicodedata.category(c).startswith("C"))[:60]
    return f"{name} ({uid})"

def stamp(value):
    return value.astimezone(ZoneInfo("Europe/Moscow")).strftime("%d.%m.%Y %H:%M")


LABELS = {"pending": "Ожидает", "processing": "В работе",
          "viewed": "Просмотрено", "in_progress": "В обработке", "new": "Новая",
          "fulfilled": "Выдано", "cancelled": "Отменено"}

def main():
    if any(arg != "--all" for arg in sys.argv[1:]):
        raise SystemExit("Использование: nyan_prize_requests.py [--all]")
    all_rows = "--all" in sys.argv[1:]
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
        with conn:
            with conn.cursor() as cur:
                cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                cur.execute("SET LOCAL statement_timeout = '20s'")
                cur.execute("SELECT to_regclass('spend_request_meta'), to_regclass('prize_gifts')")
                meta, gifts = cur.fetchone()
                comment = "m.owner_comment" if meta else "NULL"
                recipient = "g.recipient_id" if gifts else "NULL"
                joins = (" LEFT JOIN spend_request_meta m ON m.request_id=r.id" if meta else "")
                joins += (" LEFT JOIN prize_gifts g ON g.request_id=r.id" if gifts else "")
                where = "" if all_rows else " WHERE r.status NOT IN ('fulfilled','cancelled')"
                cur.execute("""
                    SELECT r.id, r.telegram_id, u.username, u.first_name,
                           r.reward_title, r.cost, r.status, r.created_at, r.processed_at,
                """ + comment + ", " + recipient + """
                    FROM spend_requests r LEFT JOIN users u ON u.telegram_id=r.telegram_id
                """ + joins + where + " ORDER BY r.created_at DESC, r.id DESC")
                rows = cur.fetchall()
                print("Заявок на призы", len(rows), "(за всё время)")
                for status, label in LABELS.items():
                    print(f"{label} {sum(r[6] == status for r in rows)}")
                for ident, uid, username, first, title, cost, status, created, processed, note, target in rows:
                    print("\n" + "=" * 40)
                    print(f"Заявка #{ident} | {LABELS.get(status, status)}")
                    print("Автор", safe_name(uid, username, first))
                    print("Приз", title)
                    print("Стоимость", cost, "нянкоинов")
                    print("Создана", stamp(created), "МСК")
                    if processed:
                        print("Завершена", stamp(processed), "МСК")
                    if target:
                        print("Получатель Telegram ID", target)
                    if note:
                        print("Комментарий", note)
        conn.close()
    except Exception as exc:
        raise SystemExit("Не удалось прочитать отчёт. Тип ошибки: " + type(exc).__name__ + ". Изменений нет.")

if __name__ == "__main__":
    main()
