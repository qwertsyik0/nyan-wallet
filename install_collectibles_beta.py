#!/usr/bin/env python3
"""Install the private collectibles beta without replacing local wallet files."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.request

BASE = "https://raw.githubusercontent.com/qwertsyik0/nyan-wallet/main/"
FILES = {
    "server/nyan_collectibles.py": "ba67c0d517649739ae5776806f7f2e775afeadf94f5aecad78d782042f1521e9",
    "nyan-collectibles.js": "e304a3f1ce8e6812074d4d19c14a8e852f86de89e95a366dfc1a5fb62ba8a850",
    "nyan-collectibles.css": "59718b588018c3a962406070b3200520f46102a7f2d5b59bdbb3bb6c7bfda2e6",
    "assets/collectibles/nyan-bear.gif": "1c366ce9bc8b6101ef732544fefed03f057843e3c5000138cd4bdc1184deace2",
}
MARKER = "# NYAN_COLLECTIBLES_BETA_V1"
REGISTRATION = """
# NYAN_COLLECTIBLES_BETA_V1
from .nyan_collectibles import register_collectibles as _register_collectibles
if os.getenv("NYAN_RESTORE_SCHEMA_ONLY") == "1":
    backend_app.Base.metadata.create_all(backend_app.engine)
else:
    _register_collectibles(backend_app.app)
"""
SCRIPT = '<script defer src="./nyan-collectibles.js?v=beta1"></script>'

def patch_registry(s):
    if MARKER in s:
        if REGISTRATION.strip() not in s:
            raise RuntimeError("Обнаружена другая версия регистрации подарков")
        return s
    if "from . import backend_app as backend_app" not in s or "import os" not in s:
        raise RuntimeError("Неизвестная структура server/__init__.py")
    return s.rstrip() + "\n\n" + REGISTRATION

def patch_index(s):
    if SCRIPT in s:
        return s
    if "nyan-collectibles.js" in s or "</body>" not in s:
        raise RuntimeError("Неизвестная версия index.html")
    return s.replace("</body>", SCRIPT + "\n</body>", 1)

def find_service(root):
    try:
        result = subprocess.run(["systemctl", "--user", "list-units", "--type=service",
            "--state=running", "--no-legend", "--plain"], capture_output=True, text=True, timeout=8)
        found = []
        for line in result.stdout.splitlines():
            unit = line.split()[0] if line.split() else ""
            if not unit.endswith(".service"):
                continue
            props = subprocess.run(["systemctl", "--user", "show", unit,
                "-p", "WorkingDirectory", "-p", "ExecStart"], capture_output=True, text=True, timeout=5).stdout
            if ("WorkingDirectory=" + str(root) + "\n") in props and any(x in props for x in ("uvicorn", "gunicorn")):
                found.append(unit)
        return found[0] if len(found) == 1 else None
    except (OSError, subprocess.SubprocessError):
        return None

def main():
    home = Path.home()
    private = home / "nyan-wallet-private"
    roots = [p for p in (private / "site-preparation",
             home / "domains/nyanwallet.ru/public_html") if (p / "index.html").is_file()]
    backends = [p for p in (home / "nyan-wallet", private)
                if (p / "server/backend_app.py").is_file() and (p / "server/__init__.py").is_file()]
    if not roots:
        raise RuntimeError("Не найдена папка сайта")
    blobs = {}
    for name, expected in FILES.items():
        with urllib.request.urlopen(BASE + name, timeout=45) as response:
            data = response.read(2_000_001)
        if len(data) > 2_000_000 or hashlib.sha256(data).hexdigest() != expected:
            raise RuntimeError("Не совпала контрольная сумма: " + name)
        blobs[name] = data
    compile(blobs["server/nyan_collectibles.py"], "nyan_collectibles.py", "exec")
    changes = {}
    for root in roots:
        index = root / "index.html"
        changes[index] = patch_index(index.read_text(encoding="utf-8")).encode()
        for name, data in blobs.items():
            if not name.startswith("server/"):
                changes[root / name] = data
    for root in backends:
        registry = root / "server/__init__.py"
        updated = patch_registry(registry.read_text(encoding="utf-8"))
        compile(updated, str(registry), "exec")
        changes[registry] = updated.encode()
        module = root / "server/nyan_collectibles.py"
        if module.exists() and module.read_bytes() != blobs["server/nyan_collectibles.py"]:
            raise RuntimeError("Модуль уже изменён локально: " + str(module))
        changes[module] = blobs["server/nyan_collectibles.py"]
    changes = {p: d for p, d in changes.items() if not p.exists() or p.read_bytes() != d}
    if not changes:
        print("Файлы уже установлены.")
        return
    private.mkdir(parents=True, exist_ok=True)
    backup = Path(tempfile.mkdtemp(prefix="collectibles-beta-backup-", dir=private))
    saved = {}
    for path in changes:
        saved[path] = path.read_bytes() if path.exists() else None
        if saved[path] is not None:
            dest = backup / path.relative_to(home)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dest)
    written = []
    try:
        for path, data in changes.items():
            if (path.read_bytes() if path.exists() else None) != saved[path]:
                raise RuntimeError("Файл изменился во время установки: " + str(path))
            path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=".collectibles-", dir=path.parent)
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(data)
                if path.exists():
                    shutil.copymode(path, tmp)
                else:
                    os.chmod(tmp, 0o644)
                os.replace(tmp, path)
                written.append(path)
            finally:
                if os.path.exists(tmp):
                    os.unlink(tmp)
    except BaseException:
        for path in reversed(written):
            if saved[path] is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(saved[path])
        raise
    print("Файлы установлены. Резервная копия:", backup)
    if not backends:
        print("API не найден в домашней папке. Разверните обновлённый server из GitHub на сервере API.")
    for root in backends:
        if not any(p.is_relative_to(root / "server") for p in written):
            continue
        service = find_service(root)
        if service:
            subprocess.run(["systemctl", "--user", "restart", service], check=True)
            print("Перезапущен API:", service)
        else:
            print("Перезапустите API из", root, "через ваш менеджер запуска.")
    print("Закройте и снова откройте Nyan Wallet в Telegram.")

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit("Ошибка установки: " + str(exc))
