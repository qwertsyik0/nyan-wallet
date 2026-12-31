#!/usr/bin/env python3
import json
import os
import re
import shutil
import time
from pathlib import Path
from dotenv import dotenv_values
from sqlalchemy import create_engine, text

home = Path.home()
private = home / "nyan-wallet-private"
app = private / "site-preparation"
web = home / "domains/nyanwallet.ru/public_html"

def html(s):
    s = re.sub(r'(?m)^[ \t]*<link\b[^>\n]*href="\./vip(?:-plus)?\.css[^"]*"[^>]*>[ \t]*\n?', '', s)
    return re.sub(r'(?m)^[ \t]*<script\b[^>\n]*src="\./vip(?:-plus)?\.js[^"]*"[^>]*></script>[ \t]*\n?', '', s)

def init(s):
    return re.sub(r'(?m)^    register_vip(?:_plus)?\(backend_app\.app\)[ \t]*$', '    pass  # VIP retired', s)

def extended(s):
    marker = '            is_vip = is_vip_reward(reward.title)'
    if marker + '\n            if is_vip:' in s:
        pass
    elif marker in s:
        s = s.replace(marker, marker + '\n            if is_vip:\n                raise HTTPException(status_code=410, detail="Nyan VIP закрыт")')
    s = s.replace('                activate_vip(session, item.id, item.telegram_id, timestamp, enforce_cap=False)',
                  '                raise HTTPException(status_code=410, detail="Nyan VIP закрыт")')
    return s

def main():
    if not (app / ".env").is_file() or not (web / "index.html").is_file():
        raise SystemExit("Папки кошелька не найдены.")
    changes = {}
    for root in (app, web):
        for p in root.glob("*.html"):
            old = p.read_text(encoding="utf-8")
            new = html(old)
            if new != old:
                changes[p] = new
    for name, fn in (("server/__init__.py", init), ("server/extended_features.py", extended)):
        p = app / name
        old = p.read_text(encoding="utf-8")
        new = fn(old)
        compile(new, str(p), "exec")
        if new != old:
            changes[p] = new
    engine = create_engine(dotenv_values(app / ".env")["DATABASE_URL"])
    backup = private / ("vip-retirement-" + time.strftime("%Y%m%d-%H%M%S"))
    backup.mkdir(mode=0o700, parents=True, exist_ok=False)
    saved = []
    try:
        with engine.begin() as conn:
            schema = conn.execute(text("SELECT current_schema()")).scalar_one()
            exists = conn.execute(text("SELECT 1 FROM information_schema.tables WHERE table_schema=:s AND table_name='reward_catalog'"), {"s":schema}).first()
            if not exists:
                raise RuntimeError("Каталог не найден")
            rows = conn.execute(text("SELECT id, title FROM reward_catalog WHERE is_active=true FOR UPDATE")).all()
            ids = []
            for rid, title in rows:
                normalized = re.sub(r"""[«»"'’]""", "", str(title or "").casefold())
                if " ".join(normalized.split()) in {"статус vip на 30 дней", "vip на 30 дней", "подписка vip на 30 дней"}:
                    ids.append(rid)
            (backup / "active_vip_ids.json").write_text(json.dumps({"schema":schema,"ids":ids}), encoding="utf-8")
            for p in changes:
                dest = backup / p.relative_to(home)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, dest)
                saved.append((p, dest))
            for p, content in changes.items():
                tmp = p.with_name(p.name + ".vip-tmp")
                tmp.write_text(content, encoding="utf-8")
                shutil.copymode(p, tmp)
                os.replace(tmp, p)
            for rid in ids:
                conn.execute(text("UPDATE reward_catalog SET is_active=false WHERE id=:id"), {"id":rid})
        print("ГОТОВО. Nyan VIP отключён. Копия:", backup)
        print("Перезапусти Python-приложение в панели Спринтхоста.")
    except Exception:
        for p, dest in saved:
            shutil.copy2(dest, p)
        raise
    finally:
        engine.dispose()

if __name__ == "__main__":
    main()
