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

def hide_front(s):
    def replace(m):
        tag = m.group()
        if 'data-hidden-nyid' in tag:
            return tag
        return tag[:-1] + ' hidden style="display:none!important" data-hidden-nyid="1">'
    return re.sub(r'<button\b[^>]*\bid="nyid-front-open"[^>]*>', replace, s)

def disable_seed(s):
    return re.sub(r'(?m)^    seed_rewards\(\)[ \t]*$', '    # Initial catalog seeding disabled.', s)

def main():
    if not (app / ".env").is_file() or not (web / "index.html").is_file():
        raise SystemExit("Не найдены настройки кошелька. Изменений нет.")
    cfg = dotenv_values(app / ".env")
    engine = create_engine(cfg["DATABASE_URL"])
    backup = private / ("catalog-retirement-" + time.strftime("%Y%m%d-%H%M%S"))
    changes = {}
    for p in (app / "index.html", web / "index.html"):
        if p.exists():
            old = p.read_text(encoding="utf-8")
            new = hide_front(old)
            if new != old:
                changes[p] = new
    p = app / "server/extended_features.py"
    old = p.read_text(encoding="utf-8")
    new = disable_seed(old)
    compile(new, str(p), "exec")
    if old != new:
        changes[p] = new
    backup.mkdir(mode=0o700, parents=True, exist_ok=False)
    saved = []
    try:
        with engine.begin() as conn:
            schema = conn.execute(text("SELECT current_schema()")).scalar_one()
            exists = conn.execute(text("SELECT 1 FROM information_schema.tables WHERE table_schema = :schema AND table_name = 'reward_catalog'"), {"schema":schema}).first()
            if not exists or schema in (None, "pg_catalog", "information_schema"):
                raise RuntimeError("Каталог не найден в рабочей схеме")
            ids = list(conn.execute(text("SELECT id FROM reward_catalog WHERE is_active = true FOR UPDATE")).scalars())
            (backup / "active_ids.json").write_text(json.dumps({"schema":schema,"ids":ids}), encoding="utf-8")
            for p in changes:
                dest = backup / p.relative_to(home)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, dest)
                saved.append((p, dest))
            for p, content in changes.items():
                tmp = p.with_name(p.name + ".catalog-tmp")
                tmp.write_text(content, encoding="utf-8")
                shutil.copymode(p, tmp)
                os.replace(tmp, p)
            conn.execute(text("UPDATE reward_catalog SET is_active = false WHERE is_active = true"))
        print("ГОТОВО. Снято с продажи:", len(ids))
        print("Копия:", backup)
        print("Перезапусти Python-приложение в панели хостинга.")
    except Exception:
        for p, dest in saved:
            shutil.copy2(dest, p)
        raise
    finally:
        engine.dispose()

if __name__ == "__main__":
    main()
