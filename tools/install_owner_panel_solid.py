#!/usr/bin/env python3
"""Restore the glass home entry and flatten buttons in owner management."""
import os
import re
import shutil
import tempfile
from pathlib import Path

HOME = Path.home()
PRIVATE = HOME / "nyan-wallet-private"
ROOTS = [PRIVATE / "site-preparation", HOME / "domains/nyanwallet.ru/public_html"]
OLD = "/* Only the owner entry in the More menu is a solid, lightweight button. */\nhtml body #nyan-home-v2 #nyan-home-owner {\n  background: #922954 !important;\n  color: #fff !important;\n  border: 1px solid #922954 !important;\n  box-shadow: none !important;\n  -webkit-backdrop-filter: none !important;\n  backdrop-filter: none !important;\n  filter: none !important;\n  text-shadow: none !important;\n  animation: none !important;\n  transition: none !important;\n  will-change: auto !important;\n}\nhtml body #nyan-home-owner::before,\nhtml body #nyan-home-owner::after,\nhtml body #nyan-home-owner .nyan-home-more-label {\n  background: none !important;\n  box-shadow: none !important;\n  -webkit-backdrop-filter: none !important;\n  backdrop-filter: none !important;\n  filter: none !important;\n  animation: none !important;\n}\nhtml body #nyan-home-owner:focus-visible {\n  outline: 2px solid #a52e62 !important;\n  outline-offset: 3px !important;\n}\n"
CSS = "/* Solid buttons inside the owner management panel only. */\nhtml body #owner-view#owner-view :is(button, input[type=\"button\"], input[type=\"submit\"], [role=\"button\"]) {\n  background: #fff3f8 !important;\n  color: #702447 !important;\n  border: 1px solid #dfbbc9 !important;\n  box-shadow: none !important;\n  -webkit-backdrop-filter: none !important;\n  backdrop-filter: none !important;\n  filter: none !important;\n  text-shadow: none !important;\n  animation: none !important;\n  transition: none !important;\n  transform: none !important;\n  will-change: auto !important;\n}\nhtml body #owner-view#owner-view :is(button, [role=\"button\"]) :is(span, svg),\nhtml body #owner-view#owner-view :is(button, [role=\"button\"])::before,\nhtml body #owner-view#owner-view :is(button, [role=\"button\"])::after {\n  -webkit-backdrop-filter: none !important;\n  backdrop-filter: none !important;\n  filter: none !important;\n  box-shadow: none !important;\n  animation: none !important;\n}\nhtml body #owner-view#owner-view :is(button, [role=\"button\"])::before,\nhtml body #owner-view#owner-view :is(button, [role=\"button\"])::after {\n  background: none !important;\n}\nhtml body #owner-view#owner-view :is(.owner-grant-button, #owner-promo-create, #owner-grant) {\n  background: #922954 !important;\n  color: #fff !important;\n  border-color: #922954 !important;\n}\nhtml body #owner-view#owner-view .owner-debit-button {\n  background: #f5dce5 !important;\n  color: #782344 !important;\n  border-color: #d7a8ba !important;\n}\nhtml body #owner-view#owner-view :is(button, [role=\"button\"]):focus-visible {\n  outline: 2px solid #a52e62 !important;\n  outline-offset: 3px !important;\n}\n"

def patch_css(text):
    if OLD in text:
        text = text.replace(OLD, "", 1)
    elif "Only the owner entry in the More menu is a solid, lightweight button." in text:
        raise ValueError("Старая правка CSS отличается от ожидаемой. Файлы не изменены.")
    if CSS in text:
        return text
    return text.rstrip() + "\n\n" + CSS

def patch_index(text):
    if "</head>" not in text:
        raise ValueError("Не найден конец head")
    text = re.sub(r'<style\b[^>]*\bid="nyan-owner-entry-solid"[^>]*>[\s\S]*?</style>\s*', '', text)
    pattern = r'\./nyan-glass\.css(?:\?[^"\s>]*)?'
    text, count = re.subn(pattern, './nyan-glass.css?v=20261231-owner-panel3', text)
    if not count:
        text = text.replace("</head>", '<link rel="stylesheet" href="./nyan-glass.css?v=20261231-owner-panel3">\n</head>', 1)
    return text

def main():
    roots = [r for r in ROOTS if (r / "index.html").is_file()]
    if not roots:
        raise SystemExit("Кошелёк не найден. Ничего не изменено.")
    changes = {}
    for root in roots:
        for name, patch in [("index.html", patch_index), ("nyan-glass.css", patch_css)]:
            p = root / name
            old = p.read_bytes() if p.exists() else None
            if old is None and name == "nyan-glass.css":
                raise SystemExit("Не найден CSS: " + str(p) + ". Ничего не изменено.")
            new = patch(old.decode("utf-8")).encode("utf-8")
            if old != new:
                changes[p] = (old, new)
    if not changes:
        print("Уже установлено.")
        return
    PRIVATE.mkdir(parents=True, exist_ok=True)
    backup = Path(tempfile.mkdtemp(prefix="owner-panel-backup-", dir=PRIVATE))
    for p in changes:
        dest = backup / p.relative_to(HOME)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dest)
    written = []
    try:
        for p, (_, new) in changes.items():
            tmp = p.with_name(p.name + ".owner-panel-tmp")
            tmp.write_bytes(new)
            shutil.copymode(p, tmp)
            os.replace(tmp, p)
            written.append(p)
    except Exception:
        for p in written:
            shutil.copy2(backup / p.relative_to(HOME), p)
        raise
    print("ГОТОВО. Вход «Управление» снова стеклянный. Кнопки внутри панели обычные.")
    print("Резервная копия:", backup)
    print("Закрой и снова открой мини-приложение.")

if __name__ == "__main__":
    main()
