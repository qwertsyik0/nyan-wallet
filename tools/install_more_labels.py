#!/usr/bin/env python3
import os
import re
import shutil
import time
from pathlib import Path

home = Path.home()
private = home / "nyan-wallet-private"
roots = [private / "site-preparation", home / "domains/nyanwallet.ru/public_html"]

def update_js(s):
    s = re.sub(r'<span class="nyan-home-more-icon" aria-hidden="true">.*?</span>', '', s)
    pattern = r'(?m)^(\s*\["(?:earn|spend|transfer|receive|profile|notifications|giveaways|purchases|appeals)", )"[^"]*", '
    s = re.sub(pattern, r'\1', s)
    s = s.replace('["receive", "QR / Получить",', '["receive", "Получить QR",')
    s = s.replace('[key, icon, label, target]', '[key, label, target]')
    s = s.replace('[, , , target]', '[, , target]')
    return s

def update_html(s):
    def version(m):
        url = re.sub(r'([?&])nyanmore=[^&"]*', '', m.group(2))
        return m.group(1) + url + ('&' if '?' in url else '?') + 'nyanmore=2"'
    return re.sub(r'(<script\b[^>]*\bsrc=")([^"]*home_v2\.js(?:\?[^"]*)?)"', version, s)

def main():
    if not all((root / "home_v2.js").is_file() for root in roots):
        raise SystemExit("Не найдены файлы главного меню. Изменений нет.")
    changes = {}
    for root in roots:
        for p in [root / "home_v2.js", *root.glob("*.html")]:
            old = p.read_text(encoding="utf-8")
            new = update_js(old) if p.suffix == ".js" else update_html(old)
            if old != new:
                changes[p] = new
    if not changes:
        print("Уже установлено.")
        return
    backup = private / ("more-menu-backup-" + time.strftime("%Y%m%d-%H%M%S"))
    backup.mkdir(mode=0o700, exist_ok=False)
    saved = []
    try:
        for p in changes:
            dest = backup / p.relative_to(home)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dest)
            saved.append((p, dest))
        for p, content in changes.items():
            tmp = p.with_name(p.name + ".more-tmp")
            tmp.write_text(content, encoding="utf-8")
            shutil.copymode(p, tmp)
            os.replace(tmp, p)
    except Exception:
        for p, dest in saved:
            shutil.copy2(dest, p)
        raise
    print("ГОТОВО. Значки меню удалены. Копия:", backup)

if __name__ == "__main__":
    main()
