#!/usr/bin/env python3
"""Update only collectible files on SprintHost WSGI and static sites."""
import hashlib
import os
from pathlib import Path
import shutil
import tempfile
import time
import urllib.request

BASE = "https://raw.githubusercontent.com/qwertsyik0/nyan-wallet/main/"
FILES = {
    "server/nyan_collectibles.py": "616535ae286a0199e0e9d1952fef49dff54b109a3a7d1915d386ec16d2f2b5eb",
    "nyan-collectibles.js": "9a61ae1b1bae32e8c3b66f3889e5617a4bfa8acfff1c556a7a5a67cfaa741560",
}
OLD = {
    "server/nyan_collectibles.py": "ba67c0d517649739ae5776806f7f2e775afeadf94f5aecad78d782042f1521e9",
}
def sha(data):
    return hashlib.sha256(data).hexdigest()

def git_blob(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()

def write(path, data):
    fd, tmp = tempfile.mkstemp(prefix=".wallet-fix-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        shutil.copymode(path, tmp)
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
        raise SystemExit("Не найдены установленные API подарков и WSGI. Изменений нет.")
    blobs = {}
    for name, digest in FILES.items():
        with urllib.request.urlopen(BASE + name, timeout=45) as response:
            data = response.read(500000)
        if sha(data) != digest:
            raise SystemExit("Не совпала контрольная сумма: " + name)
        blobs[name] = data
    compile(blobs["server/nyan_collectibles.py"], str(module), "exec")
    if sha(module.read_bytes()) not in (OLD["server/nyan_collectibles.py"], FILES["server/nyan_collectibles.py"]):
        raise SystemExit("Локальный модуль изменён. Автоматическая замена остановлена.")
    changes = {module: blobs["server/nyan_collectibles.py"]}
    for root in (stage, public):
        index = root / "index.html"
        js = root / "nyan-collectibles.js"
        if not index.is_file() or not js.is_file():
            raise SystemExit("Не найдены файлы установленного раздела: " + str(root))
        local_js = js.read_bytes()
        if sha(local_js) != FILES["nyan-collectibles.js"] and git_blob(local_js) != "dec80f6dba8f2ad7c58e42e4c5ff94a997469d88":
            raise SystemExit("Локальный JS отличается. Изменений нет: " + str(js))
        s = index.read_text(encoding="utf-8")
        if "nyan-collectibles.js?v=beta1" not in s and "nyan-collectibles.js?v=beta2" not in s:
            raise SystemExit("Неизвестная версия подключения: " + str(index))
        changes[index] = s.replace("nyan-collectibles.js?v=beta1", "nyan-collectibles.js?v=beta2").encode()
        changes[js] = blobs["nyan-collectibles.js"]
    changes = {p:d for p,d in changes.items() if p.read_bytes() != d}
    backup = Path(tempfile.mkdtemp(prefix="wallet-fixes-backup-", dir=home))
    originals = {}
    for i, path in enumerate(changes):
        originals[path] = path.read_bytes()
        shutil.copy2(path, backup / (str(i) + "-" + path.name))
    written = []
    try:
        for path, data in changes.items():
            if path.read_bytes() != originals[path]:
                raise RuntimeError("Файл изменился во время установки")
            write(path, data)
            written.append(path)
        os.utime(wsgi, None)
    except BaseException:
        for path in reversed(written):
            write(path, originals[path])
        raise
    print("Обновлены покупка и уведомления о передаче. WSGI перезагружен.")
    print("Резервная копия:", backup)
    print("Закройте и снова откройте кошелёк в Telegram.")

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit("Ошибка: " + str(exc))
