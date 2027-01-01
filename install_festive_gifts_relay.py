#!/usr/bin/env python3
"""Install the gift animation handler on the existing SprintHost relay."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.request

BASE = "https://raw.githubusercontent.com/qwertsyik0/nyan-wallet/main/"
FILES = {
    "nyan_gift_delivery.py": "8df97ae6882ee9513f7a888e04629a24d616eefb6605c0126b113c1cac50b240",
    "repair_nyan_relay.py": "003f270bb1806d682ae05d1d5d71ecbe80f7730d90e53255314a2d61dced8cf6",
}
ANCHOR = "def send_one(bot_token: str, chat_id: int, text: str) -> int | None:\n"
MARKER = "    # NYAN_FESTIVE_GIFT_V1\n"
HOOK = MARKER + """    if text.startswith("NYAN_TG_GIFT_V1:"):
        from nyan_gift_delivery import send_gift
        return send_gift(bot_token, chat_id, text, RelayError)
"""

def main():
    home = Path.home()
    worker = next((p.resolve() for p in (home / "nyan_telegram_relay_worker.py",
        home / "nyan-wallet/tools/nyan_telegram_relay_worker.py") if p.is_file()), None)
    if not worker or not (home / "new_bot/.env").is_file():
        raise SystemExit("Не найден отправщик или .env. Изменений нет.")
    source = worker.read_text(encoding="utf-8")
    if source.count(ANCHOR) != 1:
        raise SystemExit("Неизвестная версия отправщика. Изменений нет.")
    if MARKER not in source:
        source = source.replace(ANCHOR, ANCHOR + HOOK, 1)
    elif ANCHOR + HOOK not in source:
        raise SystemExit("Найдена другая версия обработчика. Изменений нет.")
    compile(source, str(worker), "exec")
    blobs = {}
    for name, expected in FILES.items():
        with urllib.request.urlopen(BASE + name, timeout=45) as response:
            data = response.read(500000)
        if hashlib.sha256(data).hexdigest() != expected:
            raise SystemExit("Не совпала контрольная сумма: " + name)
        compile(data, name, "exec")
        blobs[name] = data
    helper = worker.parent / "nyan_gift_delivery.py"
    if helper.exists() and helper.read_bytes() != blobs[helper.name]:
        raise SystemExit("Локальный обработчик отличается. Изменений нет.")
    backup = Path(tempfile.mkdtemp(prefix="festive-relay-backup-", dir=home))
    shutil.copy2(worker, backup / worker.name)
    if helper.exists():
        shutil.copy2(helper, backup / helper.name)
    helper.write_bytes(blobs[helper.name])
    helper.chmod(0o644)
    fd, tmp = tempfile.mkstemp(dir=worker.parent, prefix=".relay-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(source)
        shutil.copymode(worker, tmp)
        os.replace(tmp, worker)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    print("Обработчик установлен. Копия:", backup, flush=True)
    with tempfile.TemporaryDirectory() as tmpdir:
        repair = Path(tmpdir) / "repair.py"
        repair.write_bytes(blobs["repair_nyan_relay.py"])
        subprocess.run([sys.executable, str(repair)], check=True)

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit("Ошибка: " + str(exc))
