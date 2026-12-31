#!/usr/bin/env python3
"""Install the solid owner entry in the deployed Nyan Wallet pages."""
import os
import re
import shutil
import tempfile
import time
from pathlib import Path

HOME = Path.home()
PRIVATE = HOME / "nyan-wallet-private"
ROOTS = [PRIVATE / "site-preparation", HOME / "domains/nyanwallet.ru/public_html"]
STYLE = """<style id="nyan-owner-entry-solid">
html body #nyan-home-owner#nyan-home-owner {
  background: #922954 !important;
  color: #fff !important;
  border: 1px solid #922954 !important;
  box-shadow: none !important;
  -webkit-backdrop-filter: none !important;
  backdrop-filter: none !important;
  filter: none !important;
  text-shadow: none !important;
  animation: none !important;
  transition: none !important;
  will-change: auto !important;
}
html body #nyan-home-owner#nyan-home-owner::before,
html body #nyan-home-owner#nyan-home-owner::after,
html body #nyan-home-owner#nyan-home-owner .nyan-home-more-label {
  background: none !important;
  color: inherit !important;
  box-shadow: none !important;
  -webkit-backdrop-filter: none !important;
  backdrop-filter: none !important;
  filter: none !important;
  animation: none !important;
}
html body #nyan-home-owner#nyan-home-owner:focus-visible {
  outline: 2px solid #a52e62 !important;
  outline-offset: 3px !important;
}
</style>"""

def patch(text):
    if "</head>" not in text:
        raise ValueError("Не найден конец head в index.html")
    text = re.sub(r'<style\b[^>]*\bid="nyan-owner-entry-solid"[^>]*>[\s\S]*?</style>\s*', '', text)
    return text.replace("</head>", STYLE + "\n</head>", 1)

def main():
    files = [root / "index.html" for root in ROOTS if (root / "index.html").is_file()]
    if not files:
        raise SystemExit("Не найден index.html в папках кошелька. Ничего не изменено.")
    changes = {}
    for p in files:
        old = p.read_bytes()
        new = patch(old.decode("utf-8")).encode("utf-8")
        if old != new:
            changes[p] = (old, new)
    if not changes:
        print("Кнопка уже исправлена.")
        return
    PRIVATE.mkdir(parents=True, exist_ok=True)
    backup = Path(tempfile.mkdtemp(prefix="owner-entry-backup-", dir=PRIVATE))
    for p in changes:
        dest = backup / p.relative_to(HOME)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dest)
    written = []
    try:
        for p, (_, new) in changes.items():
            tmp = p.with_name(p.name + ".owner-entry-tmp")
            tmp.write_bytes(new)
            shutil.copymode(p, tmp)
            os.replace(tmp, p)
            written.append(p)
    except Exception:
        for p in written:
            shutil.copy2(backup / p.relative_to(HOME), p)
        raise
    print("ГОТОВО. Изменена только кнопка «Ещё → Управление».")
    print("Резервная копия:", backup)
    print("Закрой и снова открой мини-приложение.")

if __name__ == "__main__":
    main()
