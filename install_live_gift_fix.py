#!/usr/bin/env python3
"""Install live gift handlers without changing balances or historical gifts."""
import hashlib
import os
from pathlib import Path
import shutil
import tempfile
import time
import urllib.error
import urllib.request

URL = "https://raw.githubusercontent.com/qwertsyik0/nyan-wallet/57cb0d6fe442940e0955c14928cbbfcea1643a0a/server/nyan_collectibles_live_v2.py"
SHA = "32d7f9e9213088c813d4abac3da8fd896596b7ba8857155332c542a8981d1e63"
MARKER = "# NYAN_LIVE_GIFT_HANDLERS_V2"
BLOCK = """
# NYAN_LIVE_GIFT_HANDLERS_V2
from server.backend_app import app as _nyan_app_v2
from server.nyan_collectibles_live_v2 import router as _nyan_gifts_v2
_nyan_paths_v2 = {"/api/collectibles/state", "/api/collectibles/buy",
                  "/api/collectibles/transfer", "/api/collectibles/live-check-v2"}
_nyan_app_v2.router.routes[:] = [
    r for r in _nyan_app_v2.router.routes if getattr(r, "path", "") not in _nyan_paths_v2
]
_nyan_app_v2.include_router(_nyan_gifts_v2)
"""

def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".live-gifts-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        if path.exists():
            shutil.copymode(path, tmp)
        else:
            os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def status():
    req = urllib.request.Request("https://nyanwallet.ru/nyan_api.wsgi/api/collectibles/live-check-v2",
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
    stage = home / "nyan-wallet-private/site-preparation"
    entry = home / "domains/nyanwallet.ru/public_html/nyan_api.wsgi"
    module = stage / "server/nyan_collectibles_live_v2.py"
    if not entry.is_file() or not (stage / "server/nyan_collectibles.py").is_file() or not os.access(entry, os.W_OK):
        raise SystemExit("Не найден установленный WSGI. Изменений нет.")
    source = entry.read_text(encoding="utf-8")
    if "application" not in source or "server" not in source:
        raise SystemExit("Неизвестная точка входа. Изменений нет.")
    with urllib.request.urlopen(URL, timeout=45) as response:
        data = response.read(150000)
    if hashlib.sha256(data).hexdigest() != SHA:
        raise SystemExit("Контрольная сумма не совпала. Изменений нет.")
    compile(data, str(module), "exec")
    if module.exists() and module.read_bytes() != data:
        raise SystemExit("Локальный модуль отличается. Изменений нет.")
    if MARKER in source:
        if status() == 401:
            print("Обновлённые обработчики уже подключены.")
            return
        raise SystemExit("Подключение уже записано, но приложение не перезагрузилось. Перезапустите Python-приложение в панели хостинга.")
    after = (source.rstrip() + "\n\n" + BLOCK).encode()
    compile(after, str(entry), "exec")
    changes = {entry: after, module: data}
    for root in (stage, home / "domains/nyanwallet.ru/public_html"):
        js = root / "nyan-collectibles.js"
        index = root / "index.html"
        if not js.is_file() or not index.is_file():
            raise SystemExit("Не найдены файлы интерфейса подарков. Изменений нет.")
        ui = js.read_text(encoding="utf-8")
        old = '      state = await api("state");\n      selected = "inventory";'
        new = '      try { state = await api("state"); } catch (_) {}\n      selected = "inventory";'
        if old in ui:
            # Only replace the occurrence inside submit, not the initial open.
            ui = ui.replace(old, new, 1)
        elif new not in ui:
            raise SystemExit("Неизвестная версия интерфейса. Изменений нет.")
        oldbase = 'const base = typeof API_BASE !== "undefined" ? API_BASE : "https://nyan-wallet-bridge.qwertsyik.workers.dev";'
        if oldbase in ui:
            ui = ui.replace(oldbase, 'const base = "https://nyanwallet.ru";', 1)
        elif 'const base = "https://nyanwallet.ru";' not in ui:
            raise SystemExit("Неизвестный адрес API в интерфейсе. Изменений нет.")
        html = index.read_text(encoding="utf-8")
        import re
        html, count = re.subn(r"nyan-collectibles\.js\?v=beta[0-9]+(?:&nyantext=1)?",
                              "nyan-collectibles.js?v=beta4", html)
        if count != 1:
            raise SystemExit("Не найдено однозначное подключение подарков. Изменений нет.")
        changes[js] = ui.encode()
        changes[index] = html.encode()
    backup = Path(tempfile.mkdtemp(prefix="nyan-live-gifts-backup-", dir=home))
    shutil.copy2(entry, backup / entry.name)
    originals = {}
    for path in changes:
        originals[path] = path.read_bytes() if path.exists() else None
        if originals[path] is not None:
            dest = backup / path.relative_to(home)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dest)
    if entry.read_text(encoding="utf-8") != source:
        raise SystemExit("WSGI изменился во время проверки.")
    written = []
    try:
        # Install the module before making the WSGI import it.
        order = [module] + [p for p in changes if p not in (module, entry)] + [entry]
        for path in order:
            current = path.read_bytes() if path.exists() else None
            if current != originals[path]:
                raise RuntimeError("Файл изменился во время установки")
            write(path, changes[path])
            written.append(path)
        for _ in range(12):
            time.sleep(3)
            if status() == 401:
                print("Готово. Новые обработчики отвечают. Копия:", backup)
                print("Закройте и заново откройте кошелёк. Проверьте текущий инвентарь.")
                return
        raise RuntimeError("Новый маршрут не подтвердился")
    except BaseException:
        for path in reversed(written):
            if originals[path] is None:
                path.unlink(missing_ok=True)
            else:
                write(path, originals[path])
        print("Исходные файлы восстановлены. Копия:", backup)
        raise

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit("Ошибка: " + str(exc))
