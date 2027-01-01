#!/usr/bin/env python3
"""Install festive collectible UI and API on SprintHost WSGI."""
import hashlib
import os
from pathlib import Path
import re
import shutil
import tempfile
import urllib.request

BASE = "https://raw.githubusercontent.com/qwertsyik0/nyan-wallet/main/"
FILES = {
    "server/nyan_collectibles.py": "427bd26889db037a30b4ad1f7bd6b924b1f26bc36eacf560127830116281670e",
    "nyan-collectibles.js": "d95091067dff5af31a84654b591900e6096b6becf5e06553f9f75cb7fa0b6ae5",
    "nyan-collectibles.css": "89798cd0bfdb85d16451c03edd156f85dc6966fd1889982478646802999f0428",
    "assets/collectibles/nyan-bear-festive.mp4": "10fbb9075e914a093140a4b988f5d0f2a06bfe0626a7e6770c08efd414021e69",
}
def sha(data):
    return hashlib.sha256(data).hexdigest()

def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".gift-", dir=path.parent)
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
    module = stage / "server/nyan_collectibles.py"
    if not wsgi.is_file() or not os.access(wsgi, os.W_OK) or not module.is_file():
        raise SystemExit("WSGI или модуль подарков не найден. Изменений нет.")
    if sha(module.read_bytes()) not in (
        "ba67c0d517649739ae5776806f7f2e775afeadf94f5aecad78d782042f1521e9",
        "616535ae286a0199e0e9d1952fef49dff54b109a3a7d1915d386ec16d2f2b5eb",
        FILES["server/nyan_collectibles.py"]):
        raise SystemExit("Модуль локально изменён. Установка остановлена.")
    blobs = {}
    for name, digest in FILES.items():
        with urllib.request.urlopen(BASE + name, timeout=45) as response:
            data = response.read(3_000_001)
        if sha(data) != digest:
            raise SystemExit("Не совпала контрольная сумма: " + name)
        blobs[name] = data
    compile(blobs["server/nyan_collectibles.py"], str(module), "exec")
    changes = {module: blobs["server/nyan_collectibles.py"]}
    for root in (stage, public):
        index = root / "index.html"
        s = index.read_text(encoding="utf-8")
        s, n = re.subn(r"nyan-collectibles\.js\?v=beta[123]", "nyan-collectibles.js?v=beta3", s)
        if n != 1:
            raise SystemExit("Не найдено однозначное подключение подарков: " + str(index))
        changes[index] = s.encode()
        for name, data in blobs.items():
            if not name.startswith("server/"):
                changes[root / name] = data
    changes = {p:d for p,d in changes.items() if not p.exists() or p.read_bytes() != d}
    backup = Path(tempfile.mkdtemp(prefix="festive-gifts-backup-", dir=home))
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
            write(path, data)
            written.append(path)
        os.utime(wsgi, None)
    except BaseException:
        for path in reversed(written):
            if originals[path] is None:
                path.unlink(missing_ok=True)
            else:
                write(path, originals[path])
        raise
    print("Праздничные подарки установлены, WSGI обновлён. Копия:", backup)
    print("Заново откройте кошелёк в Telegram.")

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit("Ошибка: " + str(exc))
