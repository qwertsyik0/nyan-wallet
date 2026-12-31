#!/usr/bin/env python3
"""Install only the Neon Violet boot UI, preserving local wallet configuration."""
import datetime
import os
from pathlib import Path
import re
import shutil
import tempfile
import urllib.request

BASE = "https://raw.githubusercontent.com/qwertsyik0/nyan-wallet/main/"
ROOT = Path.home() / "domains/nyanwallet.ru/public_html"
BACKUP_ROOT = Path.home() / "nyan-wallet-private"
FILES = (
    "nyan-loading.css",
    "assets/boot/neon-violet.html",
    "assets/boot/nyan-bear.png",
    "assets/boot/nyan-coin.png",
)

def download(name):
    with urllib.request.urlopen(BASE + name, timeout=30) as response:
        return response.read()

def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = (path.stat().st_mode & 0o777) if path.exists() else 0o644
    fd, temp = tempfile.mkstemp(prefix=".boot-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        os.chmod(temp, mode)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)

def main():
    index = ROOT / "index.html"
    if not index.is_file():
        raise SystemExit("Не найден index.html кошелька")
    old = index.read_text(encoding="utf-8")
    main_pattern = r'<main\b[^>]*\bid="loading-view"[^>]*>.*?</main>'
    style_pattern = r'(<link\b[^>]*\bhref=")\./nyan-loading\.css(?:\?[^"]*)?(")'
    if len(re.findall(main_pattern, old, re.S)) != 1 or len(re.findall(style_pattern, old)) != 1:
        raise SystemExit("Разметка загрузки отличается. Файлы не изменены.")
    files = {name: download(name) for name in FILES}
    template = files["assets/boot/neon-violet.html"].decode("utf-8").strip()
    if not template.startswith("<main ") or 'id="loading-view"' not in template:
        raise SystemExit("Некорректный шаблон")
    if b"Neon Violet" not in files["nyan-loading.css"]:
        raise SystemExit("Некорректный CSS")
    for name in FILES[2:]:
        if not files[name].startswith(b"\x89PNG\r\n\x1a\n"):
            raise SystemExit("Некорректный PNG")
    new = re.sub(main_pattern, lambda _: template, old, count=1, flags=re.S)
    new = re.sub(style_pattern, r'\g<1>./nyan-loading.css?v=20261231-neon-violet1\2', new, count=1)
    def remove_old_video_script(match):
        script = match.group()
        return "" if "nyan-boot-video" in script and 'getElementById("loading-view")' in script else script
    new = re.sub(r'<script\b[^>]*>(?:(?!</script>).)*</script>', remove_old_video_script, new, flags=re.S)
    BACKUP_ROOT.mkdir(parents=True, exist_ok=True)
    backup = Path(tempfile.mkdtemp(prefix="boot-backup-", dir=BACKUP_ROOT))
    for name in ("index.html", *FILES):
        source = ROOT / name
        if source.exists():
            dest = backup / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, dest)
    for name, data in files.items():
        atomic_write(ROOT / name, data)
    atomic_write(index, new.encode("utf-8"))
    print("Neon Violet установлен. Резервная копия:", backup)

if __name__ == "__main__":
    main()
