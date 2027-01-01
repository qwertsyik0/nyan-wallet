#!/usr/bin/env python3
"""Find the running Nyan Wallet API and repair collectible registration."""
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request

URL = "https://raw.githubusercontent.com/qwertsyik0/nyan-wallet/e39666500a1481f70db0afc7e10f1216e4d93716/server/nyan_collectibles.py"
SHA = "ba67c0d517649739ae5776806f7f2e775afeadf94f5aecad78d782042f1521e9"
MARKER = "# NYAN_COLLECTIBLES_BETA_V1"
REG = """
# NYAN_COLLECTIBLES_BETA_V1
from .nyan_collectibles import register_collectibles as _register_collectibles
if os.getenv("NYAN_RESTORE_SCHEMA_ONLY") == "1":
    backend_app.Base.metadata.create_all(backend_app.engine)
else:
    _register_collectibles(backend_app.app)
"""

def atomic(path, data):
    fd, tmp = tempfile.mkstemp(prefix=".collectibles-", dir=path.parent)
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

def check():
    try:
        with urllib.request.urlopen("https://nyanwallet.ru/api/collectibles/state", timeout=12) as r:
            return False
    except urllib.error.HTTPError as e:
        return e.code == 401 and "initData" in e.read(500).decode(errors="replace")
    except OSError:
        return False

def main():
    if check():
        print("API подарков уже подключён. Закройте и откройте кошелёк в Telegram.")
        return
    home = Path.home()
    root = home / "nyan-wallet-private/site-preparation"
    wsgi = home / "domains/nyanwallet.ru/public_html/nyan_api.wsgi"
    if not all(p.is_file() for p in (root / "server/backend_app.py",
                root / "server/__init__.py", wsgi)):
        raise SystemExit("Не найдены исходники WSGI или точка входа: " + str(root) + " / " + str(wsgi))
    if not os.access(wsgi, os.W_OK):
        raise SystemExit("Нет прав на обновление времени WSGI: " + str(wsgi))
    print("WSGI:", wsgi, "Исходники:", root)
    registry = root / "server/__init__.py"
    module = root / "server/nyan_collectibles.py"
    original = registry.read_bytes()
    text = original.decode()
    if MARKER not in text:
        if "from . import backend_app as backend_app" not in text or "import os" not in text:
            raise SystemExit("Неизвестная структура server/__init__.py. Изменения не внесены.")
        text = text.rstrip() + "\n\n" + REG
    elif REG.strip() not in text:
        raise SystemExit("Обнаружена другая регистрация подарков. Изменения не внесены.")
    with urllib.request.urlopen(URL, timeout=45) as response:
        data = response.read(100000)
    if hashlib.sha256(data).hexdigest() != SHA:
        raise SystemExit("Контрольная сумма модуля не совпала.")
    compile(data, str(module), "exec")
    compile(text, str(registry), "exec")
    old_module = module.read_bytes() if module.exists() else None
    if old_module is not None and old_module != data:
        raise SystemExit("Локальный модуль отличается. Изменения не внесены.")
    backup = Path(tempfile.mkdtemp(prefix="collectibles-api-backup-", dir=Path.home()))
    shutil.copy2(registry, backup / "__init__.py")
    if old_module is not None:
        shutil.copy2(module, backup / "nyan_collectibles.py")
    try:
        atomic(module, data)
        atomic(registry, text.encode())
    except BaseException:
        atomic(registry, original)
        if old_module is None:
            module.unlink(missing_ok=True)
        else:
            atomic(module, old_module)
        raise
    print("Файлы API обновлены. Копия:", backup)
    # SprintHost reloads this application via the WSGI entry point.
    os.utime(wsgi, None)
    print("Обновлено время WSGI для перезагрузки.")
    for _ in range(10):
        time.sleep(2)
        if check():
            print("Готово. API подарков отвечает. Закройте и откройте кошелёк.")
            return
    print("Маршрут пока не подтверждён. Проверьте /api/health и журнал ошибок хостинга.")
    print("Исходники сохранены, резервная копия:", backup)

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit("Ошибка: " + str(exc))
