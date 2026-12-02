#!/usr/bin/env python3
"""Install closed beta on the old Wallet only; rollback on failed health."""
import ast
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from urllib.request import urlopen
from urllib.error import HTTPError

ROOT=Path("/opt/nyan-wallet")
BASE="https://raw.githubusercontent.com/qwertsyik0/nyan-wallet/"
REV="15e350fec41b1e5d3568f8c0ae7bc55462669df3"
SERVICE="nyan-wallet"
API="http://127.0.0.1:8000"
FILES=["server/last_day.py","last-day.html","last-day-entry.js"]
HOOK="\n\n# LAST_DAY_V1\nfrom .last_day import register_last_day, m as last_day_metadata\nif os.getenv('NYAN_RESTORE_SCHEMA_ONLY') == '1':\n    last_day_metadata.create_all(backend_app.engine)\nelse:\n    register_last_day(backend_app.app)\n"

def run(*args):
    return subprocess.check_output(args,text=True,timeout=60).strip()

def put(path,data):
    if data is None:
        path.unlink(missing_ok=True)
        return
    fd,tmp=tempfile.mkstemp(prefix=".last-day-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.chmod(tmp,path.stat().st_mode & 0o777 if path.exists() else 0o644)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def verify():
    for _ in range(25):
        try:
            if run("systemctl","is-active",SERVICE)!="active":raise RuntimeError("inactive")
            with urlopen(API+"/api/health",timeout=4) as r:
                if r.status!=200:raise RuntimeError("health")
            with urlopen(API+"/openapi.json",timeout=4) as r:paths=json.load(r)["paths"]
            if not {"/api/last-day/status","/api/last-day/answer","/api/last-day/join","/api/last-day/control","/api/prize-gifts/state"}<=paths.keys():raise RuntimeError("routes")
            if any(p.startswith(("/api/world/","/api/world-intro")) for p in paths):raise RuntimeError("old World is active")
            try:
                urlopen(API+"/api/last-day/status",timeout=4)
            except HTTPError as e:
                if e.code==401:return
                raise
            raise RuntimeError("anonymous access was accepted")
        except Exception:
            time.sleep(2)
    raise RuntimeError("Wallet or beta API verification failed")

def main():
    if os.geteuid()!=0 or not (ROOT/"server/__init__.py").is_file():raise RuntimeError("Run as root on old Wallet VPS")
    if run("systemctl","is-active",SERVICE)!="active":raise RuntimeError("Wallet inactive")
    os.umask(0o077)
    new={}
    for name in FILES:
        with urlopen(BASE+REV+"/"+name,timeout=30) as r:data=r.read(150001)
        if len(data)>150000:raise RuntimeError("Unexpected file size")
        new[ROOT/name]=data
    ast.parse(new[ROOT/"server/last_day.py"])
    init=ROOT/"server/__init__.py"
    source=init.read_text()
    if "register_last_day(backend_app.app)" not in source:source=source.rstrip()+HOOK
    if re.search(r"register_world(?:_hub|_news|_intro)?\(backend_app\.app\)",source):raise RuntimeError("Old World must remain retired")
    ast.parse(source)
    new[init]=source.encode()
    index=ROOT/"index.html"
    html=index.read_text()
    if "last-day-entry.js" not in html:
        if "</body>" not in html:raise RuntimeError("Unexpected index")
        html=html.replace("</body>",'<script src="./last-day-entry.js?v=20261202-beta2"></script>\n</body>',1)
    html=re.sub(r"last-day-entry\.js\?v=[^\x22]+","last-day-entry.js?v=20261202-beta2",html)
    new[index]=html.encode()
    old={p:p.read_bytes() if p.exists() else None for p in new}
    backup=Path("/root/nyan_wallet_backups")/("last-day-beta-"+time.strftime("%Y%m%d-%H%M%S")+"-"+str(os.getpid()))
    backup.mkdir(parents=True)
    for p,data in old.items():
        if data is not None:
            dest=backup/p.relative_to(ROOT)
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes(data)
    try:
        for p,data in new.items():put(p,data)
        run("systemctl","restart",SERVICE)
        verify()
    except BaseException:
        for p,data in old.items():put(p,data)
        run("systemctl","restart",SERVICE)
        print("ROLLBACK",backup)
        raise
    print("LAST_DAY_BETA_V2_INSTALLED")
    print("Wallet health OK; anonymous access denied; old World remains retired")
    print("Beta remains closed until owner presses Start")
    print("Backup:",backup)
    print("No balances changed; no broadcast sent")

if __name__=="__main__":
    try:main()
    except Exception as e:raise SystemExit("Stopped: "+str(e))
