#!/usr/bin/env python3
from pathlib import Path
import shutil
import time

app = Path.home() / "nyan-wallet-private/site-preparation"
p = app / "server/level_seasons.py"
s = p.read_text(encoding="utf-8")
marker = "    name, threshold = LEVELS[index]"
addition = """    from . import backend_app as core
    if core.is_owner(telegram_id):
        index = len(LEVELS) - 1
"""
if marker not in s:
    raise SystemExit("Сначала установи новую шкалу уровней.")
if addition in s:
    raise SystemExit("Уровень владельца уже назначен.")
new = s.replace(marker, addition + marker, 1)
compile(new, str(p), "exec")
backup = p.with_name(p.name + ".backup-" + time.strftime("%Y%m%d-%H%M%S"))
shutil.copy2(p, backup)
p.write_text(new, encoding="utf-8")
print("ГОТОВО. Владельцу назначен «Миф Няна». Перезапусти Python-приложение.")
