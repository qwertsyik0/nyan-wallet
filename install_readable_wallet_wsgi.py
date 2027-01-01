#!/usr/bin/env python3
"""Install Russian transaction labels and self-purchase gift notices on WSGI."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import urllib.request

BASE = "https://raw.githubusercontent.com/qwertsyik0/nyan-wallet/944665e27010a9df28f594eff504f54773448d4f/"
PATCH_SHA = "6f23bfb97c51acff46818b810b6b175e47943cff3c6bd1836266b8747f3fa3eb"

def sha(data):
    return hashlib.sha256(data).hexdigest()

def download(name, expected):
    with urllib.request.urlopen(BASE + name, timeout=45) as response:
        data = response.read(2_000_001)
    if sha(data) != expected:
        raise RuntimeError("Не совпала контрольная сумма: " + name)
    return data

def patch_server(s, hunks, name):
    for old, new in hunks:
        if new and new in s:
            continue
        if not old or s.count(old) != 1:
            raise RuntimeError("Локальная версия отличается: " + name)
        s = s.replace(old, new, 1)
    return s

def patch_js(s, name, block):
    s = s.replace(" · ", " ").replace("Nyan Daily", "Нян Дейли")
    if name == "app.js":
        start = "function transactionDisplay(" if "function transactionDisplay(" in s else "function createTransactionRow("
        if s.count(start) != 1 or s.count("function renderTransactions(") != 1:
            raise RuntimeError("Неизвестный формат истории операций")
        a, b = s.index(start), s.index("function renderTransactions(")
        if b <= a:
            raise RuntimeError("Неверный порядок функций истории")
        s = s[:a] + block + s[b:]
        s = s.replace("нянкоинов владелец", "нянкоинов")
    if name == "daily_tasks.js":
        old = '${esc(task.task_type)} ${esc(task.action_type || "без действия")}'
        new = '${esc(({automatic:"Автоматическое",manual:"Ручное",link:"По ссылке"})[task.task_type] || "Задание")} ${esc(({open_catalog:"Открыть каталог",open_earn:"Открыть заработок",open_profile:"Открыть профиль",promo_redeem:"Активировать промокод",referral_completed:"Пригласить друга",custom_event:"Событие"})[task.action_type] || "Без действия")}'
        s = s.replace(old, new)
    if name == "wallet-plus.js":
        s = s.replace("tx.description||tx.operation_type",
            "tx.display_title||(tx.operation_type==='daily_v3_reward'?'Нян Дейли':tx.description||'Операция')")
    return s

def patch_html(s, names):
    pattern = r"""(?P<base>\bsrc=["'](?:\./)?(?P<name>[^"'?]+))(?P<query>\?[^"']*)?(?P<quote>["'])"""
    def replace(m):
        if m["name"] not in names:
            return m[0]
        query = m["query"] or ""
        if "nyantext=" in query:
            query = re.sub(r"([?&])nyantext=[^&]*", r"\g<1>nyantext=1", query)
        else:
            query += ("&" if query else "?") + "nyantext=1"
        return m["base"] + query + m["quote"]
    return re.sub(pattern, replace, s)

def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".wallet-text-", dir=path.parent)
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

def main():
    home = Path.home()
    stage = home / "nyan-wallet-private/site-preparation"
    public = home / "domains/nyanwallet.ru/public_html"
    wsgi = public / "nyan_api.wsgi"
    if not wsgi.is_file() or not os.access(wsgi, os.W_OK):
        raise RuntimeError("Не найден доступный WSGI")
    if not all((root / "index.html").is_file() for root in (stage, public)):
        raise RuntimeError("Не найдены обе копии сайта")
    manifest = json.loads(download("wallet_readable_patch.json", PATCH_SHA))
    display = download("server/transaction_display.py", manifest["display_sha"])
    module = download("server/nyan_collectibles.py", manifest["module_sha"])
    changes = {stage / "server/transaction_display.py": display}
    existing = stage / "server/transaction_display.py"
    if existing.exists() and existing.read_bytes() != display:
        raise RuntimeError("Локальный модуль отображения уже изменён")
    gift = stage / "server/nyan_collectibles.py"
    if not gift.is_file() or sha(gift.read_bytes()) not in manifest["module_old"] + [manifest["module_new"]]:
        raise RuntimeError("Неизвестная версия модуля подарков. Изменений нет.")
    changes[gift] = module
    for name, hunks in manifest["server_hunks"].items():
        path = stage / name
        if not path.is_file():
            raise RuntimeError("Не найден серверный файл: " + name)
        changes[path] = patch_server(path.read_text(encoding="utf-8"), hunks, name).encode()
    names = set(manifest["js_files"])
    for root in (stage, public):
        for name in names:
            path = root / name
            if path.is_file():
                changes[path] = patch_js(path.read_text(encoding="utf-8"), name, manifest["app_block"]).encode()
        for path in root.glob("*.html"):
            changes[path] = patch_html(path.read_text(encoding="utf-8"), names).encode()
    # Install the festive presentation even if the earlier WSGI update was skipped.
    gift_assets = {
        "nyan-collectibles.js": ("86e158780f14c8a86cfc44ab829a4203af10ff1c66cea04d524f04664555dbc0", []),
        "nyan-collectibles.css": ("89798cd0bfdb85d16451c03edd156f85dc6966fd1889982478646802999f0428", ["59718b588018c3a962406070b3200520f46102a7f2d5b59bdbb3bb6c7bfda2e6"]),
        "assets/collectibles/nyan-bear-festive.mp4": ("10fbb9075e914a093140a4b988f5d0f2a06bfe0626a7e6770c08efd414021e69", []),
    }
    for name, (digest, allowed) in gift_assets.items():
        data = download(name, digest)
        for root in (stage, public):
            path = root / name
            if path.exists() and sha(path.read_bytes()) != digest:
                if name == "nyan-collectibles.js":
                    raw = path.read_bytes()
                    blob = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
                    if blob not in ("dec80f6dba8f2ad7c58e42e4c5ff94a997469d88", "935958d58c3058a0890e841b9d75efbdbc66464e", "63b87999c1d7bb63e5e93610a92350c1e2d34f00"):
                        raise RuntimeError("Неизвестная версия: " + str(path))
                elif sha(path.read_bytes()) not in allowed:
                    raise RuntimeError("Неизвестная версия: " + str(path))
            changes[path] = data
    for path, data in changes.items():
        if path.suffix == ".py":
            compile(data, str(path), "exec")
    changes = {p:d for p,d in changes.items() if not p.exists() or p.read_bytes() != d}
    if not changes:
        print("Обновление уже установлено.")
        return
    backup = Path(tempfile.mkdtemp(prefix="wallet-text-backup-", dir=home))
    originals = {}
    for path in changes:
        originals[path] = path.read_bytes() if path.exists() else None
        if originals[path] is not None:
            dest = backup / path.relative_to(home)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dest)
    written = []
    try:
        for path, data in changes.items():
            current = path.read_bytes() if path.exists() else None
            if current != originals[path]:
                raise RuntimeError("Файл изменился во время установки: " + str(path))
            atomic(path, data)
            written.append(path)
        os.utime(wsgi, None)
    except BaseException:
        for path in reversed(written):
            if originals[path] is None:
                path.unlink(missing_ok=True)
            else:
                atomic(path, originals[path])
        raise
    print("Готово. Русские подписи и уведомление о покупке обновлены.")
    print("Резервная копия:", backup)
    print("Закройте и заново откройте Nyan Wallet.")

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit("Ошибка: " + str(exc))
