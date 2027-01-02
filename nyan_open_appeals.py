#!/usr/bin/env python3
"""Read-only report of open Nyan Wallet appeals."""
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


LABELS = {"new": "Новая", "viewed": "Просмотрено", "in_progress": "В обработке", "approved": "Одобрено"}

def main():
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
                cur.execute("""
                    SELECT a.id, a.public_id, a.status, a.created_at, a.updated_at,
                           t.title, a.telegram_id, u.username, u.first_name, a.message
                    FROM appeals a
                    LEFT JOIN appeal_topics t ON t.id=a.topic_id
                    LEFT JOIN users u ON u.telegram_id=a.telegram_id
                    WHERE a.status IN ('new','viewed','in_progress','approved')
                    ORDER BY CASE a.status WHEN 'in_progress' THEN 0 WHEN 'viewed' THEN 1
                             WHEN 'new' THEN 2 ELSE 3 END, a.updated_at DESC
                """)
                rows = cur.fetchall()
                print("Активных обращений", len(rows))
                for status, label in LABELS.items():
                    print(f"{label} {sum(r[2] == status for r in rows)}")
                for ident, public, status, created, updated, topic, uid, username, first, message in rows:
                    print("\n" + "=" * 38)
                    print(f"Заявка {public or ident} | {LABELS.get(status, status)}")
                    print(f"Тема {topic or 'Без темы'}")
                    print("Автор", safe_name(uid, username, first))
                    print("Создана", stamp(created), "МСК")
                    print("Обновлена", stamp(updated), "МСК")
                    print("Текст", message)
                    cur.execute("""
                        SELECT author_role, body, created_at FROM appeal_messages
                        WHERE appeal_id=%s ORDER BY created_at, id
                    """, (ident,))
                    for role, body, date in cur.fetchall():
                        print(f"  {stamp(date)} | {role} | {body}")
        conn.close()
    except Exception as exc:
        raise SystemExit("Не удалось прочитать отчёт. Тип ошибки: " + type(exc).__name__ + ". Изменений нет.")

if __name__ == "__main__":
    main()
