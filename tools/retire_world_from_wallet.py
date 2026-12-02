#!/usr/bin/env python3
"""Retire NYAN WORLD from the old Wallet only; no database deletion."""
import ast
import datetime
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import time
from urllib.request import urlopen

ROOT = Path("/opt/nyan-wallet")
SERVICE = "nyan-wallet"
API = "http://127.0.0.1:8000"
WORLD = re.compile(r"register_world(?:_hub|_news|_intro)?\(backend_app\.app\)")
SURVEY = re.compile(r"nyan-world-survey\.html|world_survey")
PAGE = """<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Nyan Wallet</title><meta http-equiv="refresh" content="0;url=./index.html"><p><a href="./index.html">Вернуться в Nyan Wallet</a></p></html>
"""

def run(*args, timeout=60):
    return subprocess.check_output(args, text=True, timeout=timeout).strip()

def patch_index(source):
    start = re.search(r'(?m)^[ \t]*if\s*\(startParam\s*===\s*["\x27]world_survey["\x27]\)', source)
    # The three retired deep links precede the unrelated Lavka link.
    if start:
        end = re.search(r'(?m)^[ \t]*if\s*\(\[["\x27]nyan_lavka["\x27]', source[start.start():])
        if not end:
            raise RuntimeError("Unknown index deep-link layout")
        source = source[:start.start()] + source[start.start()+end.start():]
    source = re.sub(r'<script\b[^>]*\bsrc=["\x27][^"\x27]*nyan-world-(?:entry|invite)\.js[^"\x27]*["\x27][^>]*>\s*</script>\s*', "", source, flags=re.I)
    source = re.sub(r'<script\b[^>]*>(?:(?!</script>).)*nyan-world-survey\.html(?:(?!</script>).)*</script>\s*', "", source, flags=re.S|re.I)
    if re.search(r'nyan-world(?:[-.])|world_survey|world_news|nyan_world', source, re.I):
        raise RuntimeError("Unrecognized World entry in index; nothing written")
    return source

def patch_init(source):
    tree = ast.parse(source)
    lines = source.splitlines(keepends=True)
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            fn = node.value.func
            if isinstance(fn, ast.Name) and fn.id in {"register_world", "register_world_hub", "register_world_news", "register_world_intro"}:
                if node.lineno != node.end_lineno:
                    raise RuntimeError("Unexpected multiline registration")
                line = lines[node.lineno-1]
                prefix = line[:len(line)-len(line.lstrip())]
                lines[node.lineno-1] = prefix + "pass  # NYAN WORLD moved to its independent service\n"
    result = "".join(lines)
    ast.parse(result)
    if WORLD.search(result):
        raise RuntimeError("World API registration still present")
    return result

def write(path, data):
    mode = stat.S_IMODE(path.stat().st_mode)
    fd, tmp = tempfile.mkstemp(prefix=".retire-world-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def verify():
    for _ in range(25):
        try:
            if run("systemctl", "is-active", SERVICE) != "active":
                raise RuntimeError("Service inactive")
            with urlopen(API+"/api/health",timeout=4) as res:
                if res.status != 200: raise RuntimeError("Health failure")
            with urlopen(API+"/openapi.json",timeout=4) as res:
                paths=json.load(res)["paths"]
            if any(p == "/api/world" or p.startswith(("/api/world/","/api/world-intro")) for p in paths):
                raise RuntimeError("Old World routes remain")
            if "/api/prize-gifts/state" not in paths:
                raise RuntimeError("Prize gifts missing")
            return
        except Exception:
            time.sleep(2)
    raise RuntimeError("Wallet health or routes did not pass verification")

def main():
    if os.geteuid()!=0 or not (ROOT/"server/__init__.py").is_file():
        raise RuntimeError("Run as root on the old Wallet VPS")
    if run("systemctl","is-active",SERVICE)!="active":
        raise RuntimeError("Wallet is not active")
    # Refuse to touch the Render runtime even if the script is run elsewhere.
    if not (ROOT/"index.html").is_file():raise RuntimeError("Wallet index missing")
    os.umask(0o077)
    lock=Path("/root/.nyan-wallet-retire-world.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
    init=ROOT/"server/__init__.py"
    index=ROOT/"index.html"
    new={init:patch_init(init.read_text()).encode(),index:patch_index(index.read_text()).encode()}
    if b"register_prize_gifts(backend_app.app)" not in new[init]:
        raise RuntimeError("Prize gifts registration missing; refusing")
    for path in ROOT.glob("nyan-world*.html"):
        if path.is_file():new[path]=PAGE.encode()
    # JS entry points may be cached by an old index. Neutralize the legacy
    # scripts as well, but preserve world-hub-entry.js (prize gifts).
    for name in ("nyan-world-entry.js","nyan-world-invite.js","nyan-world-survey.js","nyan-world-news.js","nyan-world-news-editor.js","nyan-world.js","nyan-world-info.js","nyan-world-rules.js","world-hub.js"):
        path=ROOT/name
        if path.is_file():new[path]=b"/* Retired from Nyan Wallet. */\n"
    changed={p:data for p,data in new.items() if p.read_bytes()!=data}
    if not changed:
        verify();print("WORLD_ALREADY_RETIRED");return
    backup=Path("/root/nyan_wallet_backups")/("world-retire-"+datetime.datetime.now().strftime("%Y%m%d-%H%M%S")+"-"+str(os.getpid()))
    backup.mkdir(parents=True,mode=0o700)
    for path in changed:
        dest=backup/path.relative_to(ROOT)
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(path,dest)
    try:
        for path,data in changed.items():write(path,data)
        run("systemctl","restart",SERVICE)
        verify()
    except BaseException:
        for path in changed:write(path,(backup/path.relative_to(ROOT)).read_bytes())
        run("systemctl","restart",SERVICE)
        print("ROLLBACK",backup)
        raise
    print("WORLD_RETIRED_FROM_WALLET")
    print("Files changed:",len(changed))
    print("Old World routes absent; Wallet health and prize gifts verified")
    print("Backup:",backup)
    print("No game tables, transactions or balances modified by this script.")

if __name__=="__main__":
    try:main()
    except Exception as e:raise SystemExit("Stopped: "+str(e))
