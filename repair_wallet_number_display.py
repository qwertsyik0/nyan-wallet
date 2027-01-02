#!/usr/bin/env python3
"""Refresh custom wallet numbers in the live API and wallet card."""
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import urllib.request

MARKER = "# NYAN_WALLET_NUMBER_DISPLAY_V1"
BLOCK = """
# NYAN_WALLET_NUMBER_DISPLAY_V1
from sqlalchemy import text as _wnd_sql
from server import backend_app as _wnd_core
from server import transfers as _wnd_transfers

def _wnd_number(uid):
    with _wnd_core.SessionLocal() as session:
        value = session.execute(_wnd_sql(
            "SELECT number FROM wallet_custom_numbers WHERE telegram_id = :uid"
        ), {"uid": int(uid)}).scalar_one_or_none()
    if value and len(value) == 12 and value.isdigit():
        return "NYAN " + " ".join(value[i:i+4] for i in range(0, 12, 4))
    return None

if not hasattr(_wnd_core, "_wnd_original_serialize"):
    _wnd_core._wnd_original_serialize = _wnd_core.serialize_user

def _wnd_serialize(user):
    result = _wnd_core._wnd_original_serialize(user)
    number = _wnd_number(user.telegram_id)
    if number:
        result["wallet_number"] = number
    return result

_wnd_core.serialize_user = _wnd_serialize

if not hasattr(_wnd_transfers, "_wnd_original_recipient"):
    _wnd_transfers._wnd_original_recipient = _wnd_transfers.serialize_recipient

def _wnd_recipient(user, address, alias):
    result = _wnd_transfers._wnd_original_recipient(user, address, alias)
    number = _wnd_number(user.telegram_id)
    if number:
        result["wallet_address"] = number
        result["wallet_address_compact"] = number.replace(" ", "")
    return result

_wnd_transfers.serialize_recipient = _wnd_recipient
if not any(getattr(r, "path", "") == "/api/wallet-number-display-version" for r in _wnd_core.app.routes):
    @_wnd_core.app.get("/api/wallet-number-display-version", include_in_schema=False)
    def _wnd_version():
        return {"version": "wallet-number-display-v1"}
"""

def atomic(path, data):
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".wallet-number-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        shutil.copymode(path, tmp)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def healthy():
    try:
        req = urllib.request.Request(
            "https://nyanwallet.ru/nyan_api.wsgi/api/wallet-number-display-version",
            headers={"Cache-Control": "no-cache"})
        with urllib.request.urlopen(req, timeout=10) as response:
            return json.load(response).get("version") == "wallet-number-display-v1"
    except (OSError, ValueError):
        return False

def main():
    home = Path.home()
    entry = home / "domains/nyanwallet.ru/public_html/nyan_api.wsgi"
    if not entry.is_file() or not os.access(entry, os.W_OK):
        raise SystemExit("WSGI не найден или недоступен. Изменений нет.")
    before = entry.read_bytes()
    source = before.decode("utf-8")
    if "application" not in source or "server" not in source:
        raise SystemExit("Неизвестная структура WSGI. Изменений нет.")
    changes = {}
    if MARKER not in source:
        after = (source.rstrip() + "\n\n" + BLOCK).encode()
        compile(after, str(entry), "exec")
        compile(BLOCK, "<display-hook>", "exec")
        changes[entry] = (before, after)
    public = entry.parent
    app = public / "app.js"
    index = public / "index.html"
    old = """walletNumberEl.textContent = user.is_owner
            ? OWNER_WALLET_NUMBER
            : (user.wallet_number || createWalletNumber(user.telegram_id));"""
    new = """walletNumberEl.textContent = user.wallet_number || (user.is_owner
            ? OWNER_WALLET_NUMBER
            : createWalletNumber(user.telegram_id));"""
    if app.is_file() and index.is_file():
        a = app.read_bytes()
        t = a.decode("utf-8")
        i = index.read_bytes()
        h = i.decode("utf-8")
        if old in t and "./app.js?" in h:
            import re
            updated, count = re.subn(r'(\./app\.js\?[^"]*)', r'\1&nyancustomnumber=1', h, count=1)
            if count:
                changes[app] = (a, t.replace(old, new, 1).encode())
                changes[index] = (i, updated.encode())
    if not changes:
        print("Новых изменений нет. API:", "OK" if healthy() else "не подтверждено")
        return
    backup = Path(tempfile.mkdtemp(prefix="nyan-number-display-backup-", dir=home))
    for path, (original, _) in changes.items():
        shutil.copy2(path, backup / path.name)
        if path.read_bytes() != original:
            raise SystemExit("Файл изменился извне. Изменений нет.")
    applied = []
    try:
        for path, (_, updated) in changes.items():
            atomic(path, updated)
            applied.append(path)
        print("Копия:", backup, flush=True)
        for _ in range(10):
            time.sleep(3)
            if healthy():
                print("API обновлён. Закройте и заново откройте Nyan Wallet.")
                return
        raise RuntimeError("API не подтвердил обновление")
    except BaseException:
        for path in reversed(applied):
            if path.read_bytes() == changes[path][1]:
                atomic(path, changes[path][0])
        raise SystemExit("Обновление не подтверждено. Изменённые файлы восстановлены. Проверьте перезапуск Python в панели хостинга.")

if __name__ == "__main__":
    main()
