#!/usr/bin/env python3
"""Open Nyan Wallet collectible gifts to all authenticated users."""
import hashlib
import os
from pathlib import Path
import shutil
import tempfile
import time
import urllib.error
import urllib.request

URL = "https://raw.githubusercontent.com/qwertsyik0/nyan-wallet/e368f7c2a032503a48ccc8996d8daa656f6e6dad/server/nyan_collectibles_live_v5.py"
SHA = "27cb18a630b26e5b9b1a320bc82c229bc4a02ee6f98503a1f6b1a15faee0d259"
V4_BLOCK = '\n# NYAN_LIVE_GIFT_HANDLERS_V4\nfrom server.backend_app import app as _nyan_app_v4\nfrom server.nyan_collectibles_live_v4 import install as _nyan_install_gifts_v4\n_nyan_install_gifts_v4(_nyan_app_v4)\n'

V5_BLOCK = """
# NYAN_LIVE_GIFT_HANDLERS_V5
from server.backend_app import app as _nyan_app_v5
from server.nyan_collectibles_live_v5 import install as _nyan_install_gifts_v5
_nyan_install_gifts_v5(_nyan_app_v5)
"""

def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".public-gifts-")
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

def status(version):
    req = urllib.request.Request(
        "https://nyanwallet.ru/nyan_api.wsgi/api/collectibles/live-check-" + version,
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
    module = home / "nyan-wallet-private/site-preparation/server/nyan_collectibles_live_v5.py"
    if not entry.is_file() or not os.access(entry, os.W_OK):
        raise SystemExit("WSGI не найден. Изменений нет.")
    source = entry.read_text(encoding="utf-8")
    if V5_BLOCK in source and status("v5") == 401:
        print("Подарки уже открыты для всех.")
        return
    if V4_BLOCK not in source or status("v4") != 401:
        raise SystemExit("Работающая версия подарков v4 не подтверждена. Изменений нет.")
    with urllib.request.urlopen(URL, timeout=45) as response:
        data = response.read(150000)
    if hashlib.sha256(data).hexdigest() != SHA:
        raise SystemExit("Контрольная сумма не совпала. Изменений нет.")
    compile(data, str(module), "exec")
    if module.exists() and module.read_bytes() != data:
        raise SystemExit("Локальный модуль отличается. Изменений нет.")
    updated = source.replace(V4_BLOCK, V5_BLOCK, 1)
    compile(updated, str(entry), "exec")
    backup = Path(tempfile.mkdtemp(prefix="nyan-public-gifts-backup-", dir=home))
    shutil.copy2(entry, backup / entry.name)
    old_module = module.read_bytes() if module.exists() else None
    if old_module is not None:
        shutil.copy2(module, backup / module.name)
    if entry.read_text(encoding="utf-8") != source:
        raise SystemExit("WSGI изменился во время проверки.")
    try:
        write(module, data)
        write(entry, updated.encode())
        for _ in range(15):
            time.sleep(3)
            if status("v5") == 401:
                print("Готово. Подарки открыты всем пользователям Nyan Wallet.")
                print("Тираж, балансы и инвентари сохранены. Копия:", backup)
                return
        raise RuntimeError("Новая версия API не подтвердилась")
    except BaseException:
        write(entry, source.encode())
        if old_module is None:
            module.unlink(missing_ok=True)
        else:
            write(module, old_module)
        print("Исходный WSGI восстановлен. Копия:", backup)
        raise

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit("Ошибка: " + str(exc))
