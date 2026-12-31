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
APP = PRIVATE / "site-preparation"
WEB = HOME / "domains/nyanwallet.ru/public_html"

FILES = {
  "server/daily_v3.py": "b5d06a27afc53d9ccd44dfcb0e6a60c36ebe5218de7d2ef6df8459d273aa3301",
  "daily-v3.js": "0ca3583feb32fed8db733a07a8d7cff9f6b760ba4989834d8c525b230a8bdc98",
  "daily-v3.css": "cb9e4152850323974731de3ccf706c0de24c73a166de35ab970e3a14594d6187",
  "assets/daily-v3/daily.svg": "9d41369a95b414e0d16ec6b04bc316706aed225c6374fa5757dbdc936d95e7b4",
  "assets/daily-v3/1.png": "7551a4c1646a2c4373aa459538d0cb20d19b3e2884377d8dd3d9d1ca06c2b214",
  "assets/daily-v3/2.png": "ee9198b4e987e202133f439705142be54527b12c5f51ca873a28a8b7f69b9fa8",
  "assets/daily-v3/3.png": "739235e0cb044f5c8f708511752d656969d56b631c03f2f758c3e46c0aa58e67",
  "assets/daily-v3/4.png": "5293066375754c01913fe6910a2a951a580d183f8193b47ea1515267287ce551",
  "assets/daily-v3/5.png": "ad9dbddc382e79ef4454fdd2efbcecae50ee0c52bb8caba4eebe33322d71cdf2",
  "assets/daily-v3/6.png": "69a72685bb08ffa2bfc15504449024cf3efd4b740d280494a759f904a6bfb6cb"
}

def patch_init(s):
    anchor = "from .daily_tasks import register_daily_tasks"
    if "from .daily_v3 import register_daily_v3" not in s:
        if anchor not in s:
            raise RuntimeError("Не найден импорт старых заданий")
        s = s.replace(anchor, anchor + "\nfrom .daily_v3 import register_daily_v3", 1)
    old = "    register_daily_tasks(backend_app.app)"
    new = "    register_daily_v3(backend_app.app)"
    if old not in s and new not in s:
        raise RuntimeError("Не найдена регистрация заданий")
    s = s.replace(old, new)
    for call in ("register_daily_tasks_defaults_v2()", "register_daily_task_hooks()"):
        s = re.sub(r"(?m)^    " + re.escape(call) + r"[ \t]*$", "    pass  # Daily v3", s)
    return s

def patch_index(s):
    s = re.sub(r'<script\b[^>]*src="\./daily_tasks(?:_hardening)?\.js[^"]*"[^>]*></script>\s*', '', s)
    s = re.sub(r'<link\b[^>]*href="\./daily_tasks\.css[^"]*"[^>]*>\s*', '', s)
    s = re.sub(r'<link\b[^>]*href="\./daily-v3\.css[^"]*"[^>]*>\s*', '', s)
    s = re.sub(r'<script\b[^>]*src="\./daily-v3\.js[^"]*"[^>]*></script>\s*', '', s)
    if "</head>" not in s or "</body>" not in s:
        raise RuntimeError("Не найден шаблон кошелька")
    s = s.replace("</head>", '<link rel="stylesheet" href="./daily-v3.css?v=1">\n</head>', 1)
    return s.replace("</body>", '<script defer src="./daily-v3.js?v=1"></script>\n</body>', 1)

def main():
    if not (APP / "server/__init__.py").is_file() or not (WEB / "index.html").is_file():
        raise SystemExit("Папки кошелька не найдены.")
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
    changes = {APP / "server/daily_v3.py": blobs["server/daily_v3.py"]}
    p = APP / "server/__init__.py"
    init = patch_init(p.read_text(encoding="utf-8"))
    compile(init, str(p), "exec")
    compile(blobs["server/daily_v3.py"], "daily_v3.py", "exec")
    changes[p] = init.encode()
    for root in (APP, WEB):
        for name, data in blobs.items():
            if not name.startswith("server/"):
                changes[root / name] = data
        p = root / "index.html"
        changes[p] = patch_index(p.read_text(encoding="utf-8")).encode()
    changes = {p:v for p,v in changes.items() if not p.exists() or p.read_bytes()!=v}
    if not changes:
        print("Nyan Daily уже установлен.")
        return
    backup = PRIVATE / ("daily-v3-backup-" + time.strftime("%Y%m%d-%H%M%S"))
    backup.mkdir(mode=0o700, parents=True, exist_ok=False)
    saved = []
    try:
        for p in changes:
            dest = None
            if p.exists():
                dest = backup / p.relative_to(HOME)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p,dest)
            saved.append((p,dest))
        for p,data in changes.items():
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_name(p.name + ".daily-tmp")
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
    print("ГОТОВО. Копия:", backup)
    print("Запусти Python-приложение. Таблица наград создастся при запуске.")

if __name__ == "__main__":
    main()
