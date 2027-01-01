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

def discover():
    found = {}
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            if proc.stat().st_uid != os.getuid():
                continue
            args = (proc / "cmdline").read_bytes().lower()
            if not any(x in args for x in (b"uvicorn", b"gunicorn", b"hypercorn")):
                continue
            cwd = (proc / "cwd").resolve(strict=True)
            for root in (cwd, *list(cwd.parents)[:3]):
                if ((root / "server/backend_app.py").is_file()
                    and (root / "server/__init__.py").is_file()):
                    found.setdefault(root, []).append(int(proc.name))
                    break
        except (OSError, PermissionError):
            continue
    return found

def service_for(root):
    for scope in (["--user"], []):
        try:
            result = subprocess.run(["systemctl", *scope, "list-units", "--type=service",
                "--state=running", "--no-legend", "--plain"], capture_output=True,
                text=True, timeout=8)
            matches = []
            for line in result.stdout.splitlines():
                unit = line.split()[0] if line.split() else ""
                if not unit.endswith(".service"):
                    continue
                props = subprocess.run(["systemctl", *scope, "show", unit,
                    "-p", "WorkingDirectory", "-p", "ExecStart"], capture_output=True,
                    text=True, timeout=5).stdout
                if ("WorkingDirectory=" + str(root) + "\n") in props and any(
                    x in props for x in ("uvicorn", "gunicorn", "hypercorn")):
                    matches.append((scope, unit))
            if len(matches) == 1:
                return matches[0]
        except (OSError, subprocess.SubprocessError):
            pass
    return None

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
    found = discover()
    if len(found) != 1:
        print("Не удалось однозначно определить запущенный API под вашим пользователем.")
        for root, pids in found.items():
            print("Найдено:", root, "PID:", pids)
        print("Изменения не внесены. Пришлите этот вывод.")
        raise SystemExit(1)
    root, pids = next(iter(found.items()))
    if not root.is_relative_to(Path.home()):
        raise SystemExit("API находится вне домашней папки. Изменения не внесены: " + str(root))
    print("API:", root, "PID:", pids)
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
    service = service_for(root)
    if not service:
        print("Автоперезапуск не найден. Перезапустите API вашим обычным способом.")
        print("Рабочая папка:", root, "PID:", pids)
        print("Пришлите вывод, если не знаете команду запуска.")
        return
    scope, unit = service
    result = subprocess.run(["systemctl", *scope, "--no-ask-password", "restart", unit])
    if result.returncode:
        raise SystemExit("Не удалось перезапустить " + unit + ". Копия: " + str(backup))
    for _ in range(8):
        time.sleep(2)
        if check():
            print("Готово. API подарков отвечает. Откройте кошелёк заново.")
            return
    print("Сервис перезапущен, но публичный маршрут пока не подтверждён.")
    print("Проверьте журнал:", "journalctl", "--user" if scope else "--system", "-u", unit, "-n 40")

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit("Ошибка: " + str(exc))
