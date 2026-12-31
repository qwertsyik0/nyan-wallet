#!/usr/bin/env python3
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

home = Path.home()
private = home / "nyan-wallet-private"
roots = [private / "site-preparation", home / "domains/nyanwallet.ru/public_html"]
URL = "https://raw.githubusercontent.com/qwertsyik0/nyan-wallet/main/assets/nyan-achievements-icon.png"
HASH = "9b069f2a639e45b2595ab3fb16b9b14558899e9d65b05b2d117febfa05203e03"
ART = '<img src="./assets/nyan-achievements-icon.png" alt="" aria-hidden="true" width="38" height="38" style="display:block;object-fit:contain">'

def update(s):
    old = '<span class="ach-entry-icon">' + chr(36) + '{achIcon("medal")}</span>'
    return s.replace(old, '<span class="ach-entry-icon">' + ART + '</span>')

def main():
    if not all((root / "achievements.js").is_file() for root in roots):
        raise SystemExit("Файлы кошелька не найдены.")
    with tempfile.TemporaryDirectory() as d:
        img = Path(d) / "icon.png"
        subprocess.run(["curl", "-fsSL", "--retry", "2", URL, "-o", str(img)], check=True)
        data = img.read_bytes()
    if hashlib.sha256(data).hexdigest() != HASH:
        raise RuntimeError("Контрольная сумма не совпала. Изменений нет.")
    changes = {}
    for root in roots:
        changes[root / "assets/nyan-achievements-icon.png"] = data
        p = root / "achievements.js"
        changes[p] = update(p.read_text(encoding="utf-8")).encode()
        for p in root.glob("*.html"):
            old = p.read_text(encoding="utf-8")
            new = re.sub(r'(achievements\.js\?[^"]*)', lambda m: re.sub(r'&nyanachart=[^&]*', '', m[1]) + '&nyanachart=1', old)
            if new != old:
                changes[p] = new.encode()
    changes = {p:v for p,v in changes.items() if not p.exists() or p.read_bytes()!=v}
    if not changes:
        print("Иконка уже установлена.")
        return
    backup = private / ("ach-icon-backup-" + time.strftime("%Y%m%d-%H%M%S"))
    backup.mkdir(mode=0o700, parents=True, exist_ok=False)
    saved = []
    try:
        for p in changes:
            dest = None
            if p.exists():
                dest = backup / p.relative_to(home)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p,dest)
            saved.append((p,dest))
        for p,data in changes.items():
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_name(p.name + ".ach-tmp")
            tmp.write_bytes(data)
            if p.exists():
                shutil.copymode(p,tmp)
            os.replace(tmp,p)
    except Exception:
        for p,dest in saved:
            if dest:
                shutil.copy2(dest,p)
            elif p.exists():
                p.unlink()
        raise
    print("ГОТОВО. Медаль установлена. Копия:", backup)

if __name__ == "__main__":
    main()
