#!/usr/bin/env python3
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

HOME = Path.home()
PRIVATE = HOME / "nyan-wallet-private"
ROOTS = [PRIVATE / "site-preparation", HOME / "domains/nyanwallet.ru/public_html"]
FILES = {'nyan-projects.js': 'f891d7b2721c49d2fc94ecb286b4c93902fa814a63424ccbaf06553b01e8002f', 'nyan-projects.css': '07df7ca31b421eefa994cb79f8cd6b44b3d5efe77d1e674f7ef10a0936b8b3b2', 'assets/nyan-projects/games.webp': '0fff032c4d3111fc127198658c8aa59f48c6b173615bf40d58f3effcb18bb0cf', 'assets/nyan-projects/hub.webp': '6407993d94bffc08d3b2d01081cb04163a92b2352da976a4a20d0e447989abee', 'assets/nyan-projects/quest.webp': 'a1236637f9cbb961c04b8d8b1f6f2b62cafa241ad53283a3bdaf765e0b749ed9', 'assets/nyan-projects/raid.webp': '5914b612a0a62773d590e719ad6190d5c093c58d315d7e83460dd2e63dff46e8', 'assets/nyan-projects/shop.webp': '8b3cc0574f4aefd4a41d970d88c85f83e8ff3ad9f04a6205f011f4f6dd7b96e4', 'assets/nyan-projects/wallet.webp': '47114bed0661ddf2e197093961bd858ed4ca43ed394b2b0926c1f4ebde52d02a', 'assets/nyan-projects/world.webp': '986897502dd4315dd5056058956c234aabf173603ad07276af3e15fe207d450e'}

def patch_index(s):
    s = re.sub(r'<link\b[^>]*href="\./nyan-projects\.css[^"]*"[^>]*>\s*', '', s)
    s = re.sub(r'<script\b[^>]*src="\./nyan-projects\.js[^"]*"[^>]*></script>\s*', '', s)
    if "</head>" not in s or "</body>" not in s:
        raise RuntimeError("Не найден шаблон кошелька.")
    s = s.replace("</head>", '<link rel="stylesheet" href="./nyan-projects.css?v=1">\n</head>', 1)
    return s.replace("</body>", '<script defer src="./nyan-projects.js?v=1"></script>\n</body>', 1)

def main():
    for root in ROOTS:
        if not (root / "index.html").is_file():
            raise SystemExit("Не найден кошелёк: " + str(root))
    blobs = {}
    with tempfile.TemporaryDirectory() as d:
        for i, (name, expected) in enumerate(FILES.items()):
            p = Path(d) / str(i)
            url = "https://raw.githubusercontent.com/qwertsyik0/nyan-wallet/main/" + name
            subprocess.run(["curl","-fsSL","--retry","2",url,"-o",str(p)], check=True)
            data = p.read_bytes()
            if hashlib.sha256(data).hexdigest() != expected:
                raise RuntimeError("Контрольная сумма не совпала: " + name)
            blobs[name] = data
    changes = {}
    for root in ROOTS:
        p = root / "index.html"
        changes[p] = patch_index(p.read_text(encoding="utf-8")).encode()
        for name, data in blobs.items():
            changes[root / name] = data
    changes = {p:v for p,v in changes.items() if not p.exists() or p.read_bytes() != v}
    if not changes:
        print("Каталог уже установлен.")
        return
    backup = PRIVATE / ("projects-backup-" + time.strftime("%Y%m%d-%H%M%S") + "-" + str(os.getpid()))
    backup.mkdir(mode=0o700, parents=True, exist_ok=False)
    saved = []
    try:
        for p in changes:
            dest = None
            if p.exists():
                dest = backup / p.relative_to(HOME)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, dest)
            saved.append((p, dest))
        for p, data in changes.items():
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_name(p.name + ".projects-tmp")
            tmp.write_bytes(data)
            if p.exists():
                shutil.copymode(p, tmp)
            os.replace(tmp, p)
    except Exception:
        for p, dest in saved:
            if dest:
                shutil.copy2(dest, p)
            elif p.exists():
                p.unlink()
        raise
    print("ГОТОВО. Каталог проектов установлен. Копия:", backup)
    print("Закрой и снова открой кошелёк в Telegram.")

if __name__ == "__main__":
    main()
