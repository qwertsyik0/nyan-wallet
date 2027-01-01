#!/usr/bin/env python3
"""Attach the existing gift diagnostics to the live WSGI FastAPI application."""
import os
from pathlib import Path
import shutil
import tempfile
import time
import urllib.error
import urllib.request

MARKER = "# NYAN_GIFT_WSGI_DIAGNOSTICS_V1"
BLOCK = """
# NYAN_GIFT_WSGI_DIAGNOSTICS_V1
# Register on the application used by the WSGI adapter on every entry reload.
from server.backend_app import app as _nyan_fastapi_app
from server.gift_diagnostics import router as _nyan_gift_diag
if not any(getattr(r, "path", "") == "/api/collectibles/diagnostics"
           for r in _nyan_fastapi_app.routes):
    _nyan_fastapi_app.include_router(_nyan_gift_diag)
"""

def write(path, data):
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=".nyan-wsgi-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        shutil.copymode(path, temp)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)

def status():
    req = urllib.request.Request("https://nyanwallet.ru/nyan_api.wsgi/api/collectibles/diagnostics",
                                 headers={"Cache-Control": "no-cache"})
    try:
        with urllib.request.urlopen(req, timeout=12) as res:
            return res.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except OSError:
        return 0

def main():
    home = Path.home()
    entry = home / "domains/nyanwallet.ru/public_html/nyan_api.wsgi"
    module = home / "nyan-wallet-private/site-preparation/server/gift_diagnostics.py"
    if not entry.is_file() or not module.is_file() or not os.access(entry, os.W_OK):
        raise SystemExit("Не найден доступный WSGI или модуль проверки. Изменений нет.")
    before = entry.read_bytes()
    source = before.decode("utf-8")
    if "application" not in source or "server" not in source:
        raise SystemExit("Неизвестная точка входа WSGI. Изменений нет.")
    if MARKER in source:
        print("Подключение уже установлено. HTTP:", status())
        return
    after = (source.rstrip() + "\n\n" + BLOCK).encode()
    compile(after, str(entry), "exec")
    if status() == 401:
        print("Проверка уже отвечает. Откройте кошелёк заново.")
        return
    backup = Path(tempfile.mkdtemp(prefix="nyan-wsgi-backup-", dir=home))
    shutil.copy2(entry, backup / entry.name)
    if entry.read_bytes() != before:
        raise SystemExit("WSGI изменился во время проверки. Изменений нет.")
    write(entry, after)
    try:
        for _ in range(10):
            time.sleep(3)
            code = status()
            if code == 401:
                print("Готово. Проверка отвечает. Копия:", backup)
                print("Закройте и откройте кошелёк → Ещё → Проверка подарков.")
                return
        print("Маршрут не подтверждён. Возвращаю исходный WSGI. Копия:", backup)
        write(entry, before)
    except BaseException:
        write(entry, before)
        raise
    print("Нужен перезапуск Python-приложения в панели хостинга или проверка пути WSGI.")

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit("Ошибка: " + type(exc).__name__ + ": " + str(exc))
