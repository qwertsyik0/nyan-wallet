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
FILES = {
    "earn-hub.js": "d5209da246155394b1e998c5894a0c5e4f64d71042a8d9e216bbd7d08ab1d525",
    "earn-hub.css": "4107bf4bb1d4317114722a03d4f8f54343884278dc29982581c064ef0ed51548",
}
DAILY_TAIL = """  document.addEventListener("click", e => {
    if (e.target.closest('#earn-button, [data-home-target="earn-button"]')) {
      e.preventDefault(); e.stopImmediatePropagation(); open();
    }
  }, true);
  window.addEventListener("popstate", () => { if (view) close(true); });
})();"""
NEW_TAIL = """  window.addEventListener("nyan:daily-open", e => { void open(e.detail?.section); });
  document.addEventListener("click", e => {
    if (e.target instanceof Element && e.target.closest('.nyan-home-today-card[data-home-target="earn-button"]')) {
      e.preventDefault(); e.stopImmediatePropagation(); void open();
    }
  }, true);
  window.addEventListener("popstate", () => { if (view && !history.state?.nyanDaily) close(true); });
  window.Telegram?.WebApp?.BackButton?.onClick?.(() => {
    if (view && !document.querySelector(".neh-view") && history.state?.nyanDaily) history.back();
  });
})();"""

def patch_daily(s):
    if DAILY_TAIL not in s:
        if NEW_TAIL in s:
            return s
        raise RuntimeError("Неизвестная версия daily-v3.js. Изменений нет.")
    s = s.replace(DAILY_TAIL, NEW_TAIL, 1)
    if "  async function open() {" not in s:
        raise RuntimeError("Не найден запуск заданий.")
    s = s.replace("  async function open() {", "  async function open(section) {", 1)
    old = "    await refresh(); if (view) timer = setInterval(tick, 1000);"
    new = """    await refresh();
    if (view) {
      timer = setInterval(tick, 1000);
      if (section === "streak") view.querySelector(".nd-streak")?.scrollIntoView({block:"start"});
      if (section === "secret") view.querySelector(".nd-secret")?.scrollIntoView({block:"center"});
    }"""
    if old not in s:
        raise RuntimeError("Не найдено завершение загрузки заданий.")
    s = s.replace(old, new, 1)
    s = s.replace('    history.pushState({nyanDaily:true}, "", location.href);',
                  '    history.pushState({nyanDaily:true}, "", location.href);\n    window.Telegram?.WebApp?.BackButton?.show?.();', 1)
    s = s.replace('    previousFocus?.focus();',
                  '    if (!document.querySelector(".neh-view")) window.Telegram?.WebApp?.BackButton?.hide?.();\n    previousFocus?.focus();', 1)
    return s

def patch_index(s):
    s = re.sub(r'<link\b[^>]*href="\./earn-hub\.css[^"]*"[^>]*>\s*', '', s)
    s = re.sub(r'<script\b[^>]*src="\./earn-hub\.js[^"]*"[^>]*></script>\s*', '', s)
    s = re.sub(r'\./daily-v3\.js(?:\?[^" ]*)?', './daily-v3.js?v=3', s)
    if "</head>" not in s or "</body>" not in s:
        raise RuntimeError("Не найден шаблон кошелька.")
    s = s.replace("</head>", '<link rel="stylesheet" href="./earn-hub.css?v=1">\n</head>', 1)
    return s.replace("</body>", '<script defer src="./earn-hub.js?v=1"></script>\n</body>', 1)

def main():
    for root in ROOTS:
        if not (root / "index.html").is_file() or not (root / "daily-v3.js").is_file():
            raise SystemExit("Сначала установи Nyan Daily. Не найдена папка: " + str(root))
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
        p = root / "daily-v3.js"
        changes[p] = patch_daily(p.read_text(encoding="utf-8")).encode()
        p = root / "index.html"
        changes[p] = patch_index(p.read_text(encoding="utf-8")).encode()
        for name, data in blobs.items():
            changes[root / name] = data
    changes = {p:v for p,v in changes.items() if not p.exists() or p.read_bytes() != v}
    if not changes:
        print("Страница уже установлена.")
        return
    backup = PRIVATE / ("earn-hub-backup-" + time.strftime("%Y%m%d-%H%M%S") + "-" + str(os.getpid()))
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
            tmp = p.with_name(p.name + ".earn-tmp")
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
    print("ГОТОВО. Страница «Заработать» установлена. Копия:", backup)
    print("Закрой и снова открой Telegram Mini App.")

if __name__ == "__main__":
    main()
