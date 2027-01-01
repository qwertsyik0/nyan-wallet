#!/usr/bin/env python3
"""Hide edition size and remove the temporary gift diagnostics."""
import hashlib
import os
from pathlib import Path
import re
import shutil
import tempfile
import time
import urllib.error
import urllib.request

URL = "https://raw.githubusercontent.com/qwertsyik0/nyan-wallet/7fc9b9b295bce1e3f2906236551d845719008b1c/server/nyan_collectibles_live_v3.py"
SHA = "4efae4ba1a1754e11f2a09f573ea7498c764283fc76020551e324418e93c8625"
V2_BLOCK = '\n# NYAN_LIVE_GIFT_HANDLERS_V2\nfrom server.backend_app import app as _nyan_app_v2\nfrom server.nyan_collectibles_live_v2 import router as _nyan_gifts_v2\n_nyan_paths_v2 = {"/api/collectibles/state", "/api/collectibles/buy",\n                  "/api/collectibles/transfer", "/api/collectibles/live-check-v2"}\n_nyan_app_v2.router.routes[:] = [\n    r for r in _nyan_app_v2.router.routes if getattr(r, "path", "") not in _nyan_paths_v2\n]\n_nyan_app_v2.include_router(_nyan_gifts_v2)\n'
DIAG_BLOCK = '\n# NYAN_GIFT_WSGI_DIAGNOSTICS_V1\n# Register on the application used by the WSGI adapter on every entry reload.\nfrom server.backend_app import app as _nyan_fastapi_app\nfrom server.gift_diagnostics import router as _nyan_gift_diag\nif not any(getattr(r, "path", "") == "/api/collectibles/diagnostics"\n           for r in _nyan_fastapi_app.routes):\n    _nyan_fastapi_app.include_router(_nyan_gift_diag)\n'

V3_BLOCK = """
# NYAN_LIVE_GIFT_HANDLERS_V3
from server.backend_app import app as _nyan_app_v3
from server.nyan_collectibles_live_v3 import router as _nyan_gifts_v3
_nyan_paths_v3 = {"/api/collectibles/state", "/api/collectibles/buy",
    "/api/collectibles/transfer", "/api/collectibles/live-check-v2",
    "/api/collectibles/live-check-v3", "/api/collectibles/diagnostics"}
_nyan_app_v3.router.routes[:] = [
    r for r in _nyan_app_v3.router.routes if getattr(r, "path", "") not in _nyan_paths_v3
]
_nyan_app_v3.include_router(_nyan_gifts_v3)
"""
REG_DIAG = "\n# NYAN_GIFT_DIAGNOSTICS_V1\nfrom .gift_diagnostics import router as _gift_diag_router\nbackend_app.app.include_router(_gift_diag_router)\n"

def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".gift-polish-")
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

def status(path):
    try:
        req = urllib.request.Request("https://nyanwallet.ru/nyan_api.wsgi" + path,
            headers={"Cache-Control": "no-cache"})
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
    module = stage / "server/nyan_collectibles_live_v3.py"
    registry = stage / "server/__init__.py"
    if not entry.is_file() or not registry.is_file() or not os.access(entry, os.W_OK):
        raise SystemExit("WSGI не найден. Изменений нет.")
    source = entry.read_text(encoding="utf-8")
    if V2_BLOCK not in source:
        if V3_BLOCK in source and status("/api/collectibles/live-check-v3") == 401:
            print("Обновление уже установлено.")
            return
        raise SystemExit("Неизвестная версия WSGI. Изменений нет.")
    with urllib.request.urlopen(URL, timeout=45) as response:
        data = response.read(150000)
    if hashlib.sha256(data).hexdigest() != SHA:
        raise SystemExit("Контрольная сумма не совпала. Изменений нет.")
    compile(data, str(module), "exec")
    if module.exists() and module.read_bytes() != data:
        raise SystemExit("Локальный модуль отличается. Изменений нет.")
    updated = source.replace(V2_BLOCK, V3_BLOCK, 1).replace(DIAG_BLOCK, "", 1)
    compile(updated, str(entry), "exec")
    reg = registry.read_text(encoding="utf-8").replace(REG_DIAG, "", 1)
    compile(reg, str(registry), "exec")
    changes = {module: data, registry: reg.encode(), entry: updated.encode()}
    for root in (stage, public):
        index, js = root / "index.html", root / "nyan-collectibles.js"
        if not index.is_file() or not js.is_file():
            raise SystemExit("Файлы интерфейса не найдены. Изменений нет.")
        ui = js.read_text(encoding="utf-8")
        old = 'element("p", "Осталось " + state.remaining + " из " + state.limit)'
        if old in ui:
            ui = ui.replace(old, 'element("p", "Коллекционный подарок")', 1)
        elif 'element("p", "Коллекционный подарок")' not in ui:
            raise SystemExit("Неизвестная версия карточки. Изменений нет.")
        if "buy.disabled = state.remaining <= 0;" in ui:
            ui = ui.replace("buy.disabled = state.remaining <= 0;", "buy.disabled = !state.available;", 1)
        elif "buy.disabled = !state.available;" not in ui:
            raise SystemExit("Неизвестная версия кнопки. Изменений нет.")
        html = index.read_text(encoding="utf-8")
        html = re.sub(r'<script\b[^>]*src=["\'][^"\']*gift-diagnostics\.js(?:\?[^"\']*)?["\'][^>]*>\s*</script>', '', html, flags=re.I)
        html, count = re.subn(r"nyan-collectibles\.js\?v=beta[0-9]+(?:&nyantext=1)?",
                              "nyan-collectibles.js?v=beta5", html)
        if count != 1:
            raise SystemExit("Не найдено подключение подарков. Изменений нет.")
        changes[index], changes[js] = html.encode(), ui.encode()
    backup = Path(tempfile.mkdtemp(prefix="nyan-gift-polish-backup-", dir=home))
    originals = {}
    for path in changes:
        originals[path] = path.read_bytes() if path.exists() else None
        if originals[path] is not None:
            dest = backup / path.relative_to(home)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dest)
    written = []
    try:
        for path in [p for p in changes if p != entry] + [entry]:
            current = path.read_bytes() if path.exists() else None
            if current != originals[path]:
                raise RuntimeError("Файл изменился во время установки")
            write(path, changes[path])
            written.append(path)
        for _ in range(12):
            time.sleep(3)
            if status("/api/collectibles/live-check-v3") == 401 and status("/api/collectibles/diagnostics") == 404:
                print("Готово. Тираж скрыт, проверка удалена. Копия:", backup)
                print("Закройте и заново откройте Nyan Wallet.")
                return
        raise RuntimeError("Обновление API не подтвердилось")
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
