#!/usr/bin/env python3
"""Connect custom wallet numbers to the live transfer resolver."""
import os
from pathlib import Path
import shutil
import tempfile
import time
import urllib.error
import urllib.request

MARKER = "# NYAN_CUSTOM_TRANSFER_WSGI_V1"
BLOCK = """
# NYAN_CUSTOM_TRANSFER_WSGI_V1
import re as _nct_re
from fastapi import HTTPException as _nct_HTTPException
from sqlalchemy import text as _nct_sql
from server import transfers as _nct_transfers
from server.backend_app import app as _nct_app

if not hasattr(_nct_transfers, "_nyan_original_resolver"):
    _nct_transfers._nyan_original_resolver = _nct_transfers.resolve_recipient_id

def _nct_resolve(session, raw_target):
    compact = _nct_re.sub(r"[\\s-]+", "", raw_target.strip().upper())
    if _nct_re.fullmatch(r"[0-9]{12}", compact):
        compact = "NYAN" + compact
    if _nct_re.fullmatch(r"NYAN[0-9]{12}", compact):
        custom = session.execute(_nct_sql(
            "SELECT telegram_id FROM wallet_custom_numbers WHERE number = :number"
        ), {"number": compact[4:]}).scalar_one_or_none()
        if custom is not None:
            alias = session.execute(_nct_sql(
                "SELECT telegram_id FROM wallet_aliases WHERE alias = :alias"
            ), {"alias": compact}).scalar_one_or_none()
            if alias is not None and int(alias) != int(custom):
                raise _nct_HTTPException(status_code=409, detail="Номер совпадает с другим кошельком. Используйте Telegram ID получателя.")
            return int(custom)
    return _nct_transfers._nyan_original_resolver(session, raw_target)

_nct_transfers.resolve_recipient_id = _nct_resolve
if not any(getattr(r, "path", "") == "/api/custom-transfer-version" for r in _nct_app.routes):
    @_nct_app.get("/api/custom-transfer-version", include_in_schema=False)
    def _nct_version():
        return {"version": "custom-transfer-v1"}
"""

def write(path, data):
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".nyan-transfer-")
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
        import json
        req = urllib.request.Request(
            "https://nyanwallet.ru/nyan_api.wsgi/api/custom-transfer-version",
            headers={"Cache-Control": "no-cache"})
        with urllib.request.urlopen(req, timeout=10) as response:
            return json.load(response).get("version") == "custom-transfer-v1"
    except (OSError, ValueError):
        return False

def main():
    home = Path.home()
    entry = home / "domains/nyanwallet.ru/public_html/nyan_api.wsgi"
    if not entry.is_file() or not os.access(entry, os.W_OK):
        raise SystemExit("WSGI не найден или недоступен для записи. Изменений нет.")
    before = entry.read_bytes()
    source = before.decode("utf-8")
    if MARKER in source:
        print("Исправление уже установлено. Проверка:", "OK" if healthy() else "не подтверждена")
        return
    if "application" not in source or "server" not in source:
        raise SystemExit("Неизвестная структура WSGI. Изменений нет.")
    after = (source.rstrip() + "\n\n" + BLOCK).encode("utf-8")
    compile(after, str(entry), "exec")
    # Compile the embedded code too, before modifying the live entry.
    compile(BLOCK, "<transfer-hook>", "exec")
    backup = Path(tempfile.mkdtemp(prefix="nyan-transfer-backup-", dir=home))
    shutil.copy2(entry, backup / entry.name)
    if entry.read_bytes() != before:
        raise SystemExit("WSGI изменился во время проверки. Изменений нет.")
    write(entry, after)
    print("Копия WSGI:", backup, flush=True)
    for _ in range(10):
        time.sleep(3)
        if healthy():
            print("Исправление подключено. Откройте кошелёк заново.")
            return
    if entry.read_bytes() == after:
        write(entry, before)
        print("Подключение не подтверждено. Исходный WSGI восстановлен.")
    else:
        print("WSGI изменился извне. Автовосстановление пропущено.")
    raise SystemExit("Пришлите вывод для проверки перезапуска Python-приложения.")

if __name__ == "__main__":
    main()
