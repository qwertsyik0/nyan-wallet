#!/usr/bin/env python3
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from dotenv import dotenv_values
from sqlalchemy import create_engine, text

HOME = Path.home()
PRIVATE = HOME / "nyan-wallet-private"
APP = PRIVATE / "site-preparation"
WEB = HOME / "domains/nyanwallet.ru/public_html"
MODULE = "from sqlalchemy import text\n\nLEVELS = (\n    (\"Искра\", 0), (\"Новичок\", 100), (\"Постоянник\", 300),\n    (\"Исследователь\", 700), (\"Знаток\", 1500), (\"Хранитель\", 3000),\n    (\"Мастер\", 7000), (\"Легенда\", 15000), (\"Миф Няна\", 30000),\n)\n\ndef seasonal_level(session, telegram_id):\n    if not session.execute(text(\"SELECT to_regclass('nyan_level_season')\")).scalar_one():\n        return None\n    earned = session.execute(text(\"\"\"\n        SELECT coalesce(sum(t.amount), 0)\n        FROM transactions t CROSS JOIN nyan_level_season s\n        WHERE s.id = 1 AND t.telegram_id = :uid AND t.created_at >= s.started_at\n          AND t.amount > 0\n          AND t.operation_type NOT IN ('reward_refund', 'giveaway_refund', 'giveaway_manual_refund')\n    \"\"\"), {\"uid\": telegram_id}).scalar_one()\n    earned = int(earned)\n    index = max(i for i, (_, threshold) in enumerate(LEVELS) if earned >= threshold)\n    name, threshold = LEVELS[index]\n    following = LEVELS[index+1] if index+1 < len(LEVELS) else None\n    return {\n        \"name\": name, \"number\": index+1, \"season_earned\": earned,\n        \"lifetime_earned\": earned,\n        \"progress\": min(100, round((earned-threshold)*100/(following[1]-threshold))) if following else 100,\n        \"next_name\": following[0] if following else None,\n        \"remaining\": max(0, following[1]-earned) if following else 0,\n    }\n"
RENDER = "function renderLevel(level) {\n    const number = Math.max(1, Math.min(9, Number(level.number) || 1));\n    const earned = Number(level.season_earned ?? level.lifetime_earned) || 0;\n    const progress = Math.max(0, Math.min(100, Number(level.progress) || 0));\n    const html = `<div class=\"adv-level\"><div class=\"adv-level-top\"><div><div class=\"adv-level-name\">${advEsc(level.name)}</div><div class=\"adv-sub\">Заработано в сезоне: ${earned.toLocaleString(\"ru-RU\")}</div></div><img src=\"./assets/levels/${number}.png\" alt=\"\" width=\"44\" height=\"44\" style=\"object-fit:contain;flex:none\"></div><div class=\"adv-level-progress\"><span style=\"width:${progress}%\"></span></div><div class=\"adv-level-meta\">${level.next_name ? `До уровня «${advEsc(level.next_name)}» осталось ${Number(level.remaining)}` : \"Максимальный уровень\"}</div></div>`;\n    const card = document.getElementById(\"adv-level-card\");\n    if (card) card.outerHTML = `<section id=\"adv-level-card\">${html}</section>`;\n    const p = document.getElementById(\"adv-profile-level\");\n    if (p) p.innerHTML = html;\n}\n\n"
HASHES = {"1":"d3a0dc329f04c62226cf364706034cdd0d8d8abbd832d1e58137c1d39ed39495","2":"6e70ad0c9b8cd6d76db2c89b79bad2a3a82b085e8b507e9987f13d4eeb6b49d8","3":"b8f7842a887867809f13bcef556d111ab543f021103b7a75102e3219b89f6f13","4":"82da611a8cc9e546db88b99621ed074d7cd238335f655b5ab6adea6b21517fa3","5":"5c001a99aa01f1bb79d765d9378e254a2f2631a1534d3b18032d9258185d0bd5","6":"ea2194c2414c7a96a7fa4d49ec6e1ce2f627ba03176cf8bf78de0b58147bb804","7":"2a88efca76b3ec4650ed7ec5196bd6938403b938b277e4550d26f5a4e7fa9607","8":"519357bcbc5ffe5b64ac88b1af9857f5c20873291bdc8def2800e13aac57d058","9":"623f95a22d2fe2cfe091e75475834b3235f5b20900c66e35ebd5c4a6de71564d"}

def patch_backend(s):
    if "from .level_seasons import seasonal_level" not in s:
        if "def level_data(" not in s:
            raise RuntimeError("Не найден обработчик уровней.")
        s = s.replace("def level_data(", "from .level_seasons import seasonal_level\n\ndef level_data(", 1)
    old = '"level": level_data(int(earned), cfg),'
    new = '"level": seasonal_level(session, tg["id"]) or level_data(int(earned), cfg),'
    if old not in s and new not in s:
        raise RuntimeError("Не найден вызов расчёта уровня.")
    return s.replace(old, new)

def patch_js(s):
    start = s.find("function renderLevel(level) {")
    end = s.find("async function applyReferral(", start)
    if start < 0 or end < 0:
        raise RuntimeError("Не найден блок отображения уровня.")
    return s[:start] + RENDER + s[end:]

def main():
    if not (APP / ".env").is_file() or not (WEB / "index.html").is_file():
        raise SystemExit("Папки кошелька не найдены.")
    assets = {}
    with tempfile.TemporaryDirectory() as d:
        for i, expected in HASHES.items():
            p = Path(d) / (i + ".png")
            url = "https://raw.githubusercontent.com/qwertsyik0/nyan-wallet/main/assets/levels/" + i + ".png"
            subprocess.run(["curl", "-fsSL", "--retry", "2", url, "-o", str(p)], check=True)
            data = p.read_bytes()
            if hashlib.sha256(data).hexdigest() != expected:
                raise RuntimeError("Ошибка контрольной суммы значка " + i)
            assets[i] = data
    changes = {APP / "server/level_seasons.py": MODULE.encode()}
    p = APP / "server/advanced_features.py"
    backend = patch_backend(p.read_text(encoding="utf-8"))
    compile(backend, str(p), "exec")
    compile(MODULE, "level_seasons.py", "exec")
    changes[p] = backend.encode()
    for root in (APP, WEB):
        p = root / "advanced_features.js"
        changes[p] = patch_js(p.read_text(encoding="utf-8")).encode()
        for i, data in assets.items():
            changes[root / "assets/levels" / (i + ".png")] = data
        for p in root.glob("*.html"):
            old = p.read_text(encoding="utf-8")
            new = re.sub(r'(advanced_features\.js\?[^"]*)', lambda m: re.sub(r'&nyanlevels=[^&]*', '', m[1]) + '&nyanlevels=1', old)
            if new != old:
                changes[p] = new.encode()
    changes = {p:v for p,v in changes.items() if not p.exists() or p.read_bytes()!=v}
    engine = create_engine(dotenv_values(APP / ".env")["DATABASE_URL"])
    backup = PRIVATE / ("levels-backup-" + time.strftime("%Y%m%d-%H%M%S"))
    backup.mkdir(mode=0o700, parents=True, exist_ok=False)
    saved = []
    try:
        with engine.begin() as c:
            if c.execute(text("SELECT current_schema()")).scalar_one() != "nyan_schema_test":
                raise RuntimeError("Неожиданная схема. Установка отменена.")
            c.execute(text("SELECT pg_advisory_xact_lock(735104922)"))
            c.execute(text("CREATE TABLE IF NOT EXISTS nyan_level_season (id integer PRIMARY KEY CHECK(id=1), started_at timestamptz NOT NULL DEFAULT now())"))
            for p in changes:
                dest = None
                if p.exists():
                    dest = backup / p.relative_to(HOME)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p,dest)
                saved.append((p,dest))
            for p, data in changes.items():
                p.parent.mkdir(parents=True, exist_ok=True)
                tmp = p.with_name(p.name + ".level-tmp")
                tmp.write_bytes(data)
                if p.exists():
                    shutil.copymode(p,tmp)
                os.replace(tmp,p)
            c.execute(text("INSERT INTO nyan_level_season(id) VALUES (1) ON CONFLICT(id) DO NOTHING"))
            started = c.execute(text("SELECT started_at FROM nyan_level_season WHERE id=1")).scalar_one()
        print("ГОТОВО. Начало шкалы:", started)
        print("Копия:", backup)
        print("Запусти Python-приложение в панели Спринтхоста.")
    except Exception:
        for p,dest in saved:
            if dest:
                shutil.copy2(dest,p)
            elif p.exists():
                p.unlink()
        raise
    finally:
        engine.dispose()

if __name__ == "__main__":
    main()
