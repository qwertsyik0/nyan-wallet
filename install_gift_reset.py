#!/usr/bin/env python3
"""Reset active gifts once and grant two owner-only #000 instances."""
import hashlib
import os
from pathlib import Path
import re
import shutil
import tempfile
import time
import urllib.error
import urllib.request

URL = "https://raw.githubusercontent.com/qwertsyik0/nyan-wallet/22833a148d7dcf1e89aa17ddccffe13fae7040d4/server/nyan_collectibles_live_v4.py"
SHA = "9b9df7d962a17bbffdca72ceb996616615d446d5a685b0ad3171f11268060793"
V3_BLOCK = '\n# NYAN_LIVE_GIFT_HANDLERS_V3\nfrom server.backend_app import app as _nyan_app_v3\nfrom server.nyan_collectibles_live_v3 import router as _nyan_gifts_v3\n_nyan_paths_v3 = {"/api/collectibles/state", "/api/collectibles/buy",\n    "/api/collectibles/transfer", "/api/collectibles/live-check-v2",\n    "/api/collectibles/live-check-v3", "/api/collectibles/diagnostics"}\n_nyan_app_v3.router.routes[:] = [\n    r for r in _nyan_app_v3.router.routes if getattr(r, "path", "") not in _nyan_paths_v3\n]\n_nyan_app_v3.include_router(_nyan_gifts_v3)\n'

V4_BLOCK = """
# NYAN_LIVE_GIFT_HANDLERS_V4
from server.backend_app import app as _nyan_app_v4
from server.nyan_collectibles_live_v4 import install as _nyan_install_gifts_v4
_nyan_install_gifts_v4(_nyan_app_v4)
"""

def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".gift-reset-")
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
    req = urllib.request.Request("https://nyanwallet.ru/nyan_api.wsgi/api/collectibles/live-check-v4",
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
    public = home / "domains/nyanwallet.ru/public_html"
    entry = public / "nyan_api.wsgi"
    module = stage / "server/nyan_collectibles_live_v4.py"
    if not entry.is_file() or not os.access(entry, os.W_OK):
        raise SystemExit("WSGI не найден. Изменений нет.")
    source = entry.read_text(encoding="utf-8")
    if V4_BLOCK in source:
        print("Обновление уже установлено. Повторный сброс не выполняется. HTTP:", status())
        return
    if V3_BLOCK not in source:
        raise SystemExit("Не найдена предыдущая версия WSGI. Изменений нет.")
    with urllib.request.urlopen(URL, timeout=45) as response:
        data = response.read(150000)
    if hashlib.sha256(data).hexdigest() != SHA:
        raise SystemExit("Контрольная сумма не совпала. Изменений нет.")
    compile(data, str(module), "exec")
    if module.exists() and module.read_bytes() != data:
        raise SystemExit("Локальный модуль отличается. Изменений нет.")
    updated = source.replace(V3_BLOCK, V4_BLOCK, 1)
    compile(updated, str(entry), "exec")
    changes = {module: data}
    for root in (stage, public):
        js, index = root / "nyan-collectibles.js", root / "index.html"
        if not js.is_file() or not index.is_file():
            raise SystemExit("Файлы интерфейса не найдены. Изменений нет.")
        ui = js.read_text(encoding="utf-8")
        replacements = {
            "transferForm(item.serial)": "transferForm(item.serial, item.special_id)",
            "function transferForm(n)": "function transferForm(n, specialId)",
            '{serial:n, recipient:recipient.value.trim()': '{serial:n, ...(specialId ? {special_id:specialId} : {}), recipient:recipient.value.trim()',
        }
        for old, new in replacements.items():
            if old not in ui:
                raise SystemExit("Неизвестная версия интерфейса. Изменений нет.")
            ui = ui.replace(old, new, 1)
        html, count = re.subn(r"nyan-collectibles\.js\?v=beta[0-9]+", "nyan-collectibles.js?v=beta6", index.read_text(encoding="utf-8"))
        if count != 1:
            raise SystemExit("Не найдено подключение подарков. Изменений нет.")
        changes[js], changes[index] = ui.encode(), html.encode()
    changes[entry] = updated.encode()
    backup = Path(tempfile.mkdtemp(prefix="nyan-gift-reset-backup-", dir=home))
    originals = {}
    for path in changes:
        originals[path] = path.read_bytes() if path.exists() else None
        if originals[path] is not None:
            dest = backup / path.relative_to(home)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dest)
    written = []
    try:
        for path, content in changes.items():
            current = path.read_bytes() if path.exists() else None
            if current != originals[path]:
                raise RuntimeError("Файл изменился во время установки")
            write(path, content)
            written.append(path)
    except BaseException:
        for path in reversed(written):
            if originals[path] is None:
                path.unlink(missing_ok=True)
            else:
                write(path, originals[path])
        raise
    print("Файлы установлены. Копия:", backup, flush=True)
    for _ in range(15):
        time.sleep(3)
        if status() == 401:
            print("Готово. Коллекция сброшена, владельцу выданы два #000. Откройте кошелёк заново.")
            return
    print("Ответ нового API пока не подтверждён. Файлы оставлены на месте.")
    print("Перезапустите Python-приложение в панели хостинга. Повторный сброс защищён отметкой в БД.")

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit("Ошибка: " + str(exc))
