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
ASSET_URL = "https://raw.githubusercontent.com/qwertsyik0/nyan-wallet/main/assets/nyan-id-icon.png"
SHA256 = "1c354873cdfe4fa22948e1d2e72cd2d1ee791eebfc31ab3646a8998f1597b663"
ART = '<img class="nyid-id-art" src="./assets/nyan-id-icon.png" alt="" aria-hidden="true">'
CSS = """
/* Nyan ID artwork */
.nyid-id-art { display:block; width:100%; height:100%; object-fit:contain; }
.nyid-entry-icon, .nyid-front-symbol, .nyid-brand-mark { overflow:hidden; }
.nyid-entry-icon:has(.nyid-id-art), .nyid-front-symbol:has(.nyid-id-art), .nyid-brand-mark:has(.nyid-id-art) {
  padding:0; background:transparent; border-color:transparent; box-shadow:none;
}
"""

def update(s, name):
    if name == "index.html":
        s = re.sub(r'(<span class="nyid-front-symbol"[^>]*>).*?(</span>)', lambda m:m[1]+ART+m[2], s)
    if name == "nyan_id.js":
        s = s.replace('<span class="nyid-entry-icon" aria-hidden="true">◇</span>', '<span class="nyid-entry-icon" aria-hidden="true">'+ART+'</span>')
        s = s.replace('<span class="nyid-brand-mark" aria-hidden="true">🐾</span>', '<span class="nyid-brand-mark" aria-hidden="true">'+ART+'</span>')
    if name == "nyan_id.css" and "/* Nyan ID artwork */" not in s:
        s += CSS
    return s

def main():
    if not all((root / "index.html").is_file() for root in roots):
        raise SystemExit("Папки кошелька не найдены.")
    with tempfile.TemporaryDirectory() as d:
        img = Path(d) / "icon.png"
        subprocess.run(["curl", "-fsSL", "--retry", "2", ASSET_URL, "-o", str(img)], check=True)
        data = img.read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise RuntimeError("Контрольная сумма картинки не совпала. Изменений нет.")
    changes = {}
    for root in roots:
        changes[root / "assets/nyan-id-icon.png"] = data
        for name in ("index.html", "nyan_id.js", "nyan_id.css"):
            p = root / name
            if p.exists():
                old = p.read_text(encoding="utf-8")
                new = update(old, name)
                if old != new:
                    changes[p] = new.encode()
        for p in root.glob("*.html"):
            old = changes.get(p, p.read_bytes()).decode("utf-8")
            new = re.sub(r'(nyan_id\.(?:js|css)\?[^"]*)', lambda m: re.sub(r'&nyanidart=[^&]*', '', m[1]) + '&nyanidart=1', old)
            if new != old:
                changes[p] = new.encode()
    changes = {p:v for p,v in changes.items() if not p.exists() or p.read_bytes()!=v}
    if not changes:
        print("Иконка уже установлена.")
        return
    backup = private / ("nyan-id-art-backup-" + time.strftime("%Y%m%d-%H%M%S"))
    backup.mkdir(mode=0o700, parents=True, exist_ok=False)
    saved = []
    try:
        for p in changes:
            dest = None
            if p.exists():
                dest = backup / p.relative_to(home)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, dest)
            saved.append((p,dest))
        for p, data in changes.items():
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_name(p.name + ".art-tmp")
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
    print("ГОТОВО. Иконка установлена. Копия:", backup)

if __name__ == "__main__":
    main()
