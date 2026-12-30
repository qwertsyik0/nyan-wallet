#!/usr/bin/env python3
"""Retire wallet game sections from the live deployment. No database changes."""
import os
import re
import shutil
import time
from pathlib import Path

HOME = Path.home()
PRIVATE = HOME / "nyan-wallet-private"
APP = PRIVATE / "site-preparation"
WEB = HOME / "domains/nyanwallet.ru/public_html"
STAMP = time.strftime("%Y%m%d-%H%M%S")
BACKUP = PRIVATE / ("retired-games-backup-" + STAMP)
PAGES = ("fortune", "lottery", "interactive-builder", "interactive-ideas")
MARK = "nyanretired=20261231"

def transform(name, s):
    if name == "server/__init__.py":
        for feature in ("fortune", "lottery", "interactive_ideas", "interactive_builder"):
            s = re.sub(r"(?m)^[ \t]*register_" + feature + r"\(backend_app\.app\)[ \t]*$", "    pass  # retired " + feature, s)
    if name == "home_v2.js":
        s = re.sub(r'(?m)^\s*\["(?:lottery|fortune|studio)",[^\n]*nyan-(?:lottery|fortune|studio)-link[^\n]*\],\n', '', s)
        s = re.sub(r'(?m)^[ \t]*if \(target === "nyan-(?:studio|lottery|fortune)-link"\) \{\n[ \t]*window\.location\.assign\([^\n]*\);\n[ \t]*return;\n[ \t]*\}\n', '', s)
        s = s.replace('["nyan-studio-link", "nyan-lottery-link", "nyan-fortune-link"].includes(target) ? false : hide', 'hide')
    if name == "index.html":
        s = re.sub(r'(?m)^[ \t]*if \(\[(?:"studio"|"lottery"|"fortune")[^\n]*\.includes\(startParam\)\) \{\n[\s\S]*?^[ \t]*\}\n(?=\s*(?:if \(|$))', lambda m: "" if 'window.location.replace' not in m.group() else m.group(), s)
        # These blocks contain nested loops, so match through the final return.
        s = re.sub(r'(?m)^[ \t]*if \(\[(?:"studio"|"lottery"|"fortune")[^\n]*\.includes\(startParam\)\) \{[\s\S]*?^[ \t]*return;\n[ \t]*\}\n', '', s)
    if name == "finance-analytics.html":
        s = re.sub(r'<a\b[^>]*href="\./interactive-builder\.html"[^>]*>.*?</a>', '<a class="studio-home" href="./index.html">Главная</a>', s)
    if name.endswith(".html"):
        def version(m):
            url = re.sub(r'([?&])nyanretired=[^&]*', '', m.group(2))
            return m.group(1) + url + ("&" if "?" in url else "?") + MARK + '"'
        s = re.sub(r'(<script\b[^>]*\bsrc=")([^"]+\.js(?:\?[^"]*)?)"', version, s)
    return s

def main():
    if not (APP / "server/__init__.py").is_file() or not (WEB / "index.html").is_file():
        raise SystemExit("Не найдены папки работающего кошелька. Изменений нет.")
    changes = {}
    removals = []
    for root in (APP, WEB):
        names = ["home_v2.js", "index.html", "finance-analytics.html"]
        if root == APP:
            names.append("server/__init__.py")
        # Refresh all script URLs so Telegram loads updated JavaScript.
        names.extend(p.name for p in root.glob("*.html") if p.stem not in PAGES)
        for name in set(names):
            p = root / name
            if not p.is_file():
                continue
            old = p.read_text(encoding="utf-8")
            new = transform(name, old)
            if new != old:
                if name.endswith(".py"):
                    compile(new, str(p), "exec")
                changes[p] = new
        for stem in PAGES:
            for ext in (".html", ".js", ".css"):
                p = root / (stem + ext)
                if p.is_file():
                    removals.append(p)
    if not changes and not removals:
        print("Уже установлено. Перезапусти Python-приложение в панели хостинга.")
        return
    BACKUP.mkdir(mode=0o700, parents=True, exist_ok=False)
    saved = []
    try:
        for p in list(changes) + removals:
            dest = BACKUP / p.relative_to(HOME)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dest)
            saved.append((p, dest))
        for p, content in changes.items():
            tmp = p.with_name(p.name + ".retire-tmp")
            tmp.write_text(content, encoding="utf-8")
            shutil.copymode(p, tmp)
            os.replace(tmp, p)
        for p in removals:
            p.unlink()
    except Exception:
        for p, dest in saved:
            shutil.copy2(dest, p)
        raise
    print("ГОТОВО. Разделы отключены. Резервная копия:", BACKUP)
    print("Перезапусти Python-приложение в панели хостинга и открой кошелёк заново.")

if __name__ == "__main__":
    main()
