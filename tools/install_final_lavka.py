"""Add only the New Beginning shop to the existing root VPS, with file rollback."""
import argparse
import ast
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import Request, urlopen

REF = "e7091ee02eca6a59b66ca41a27295d3914f62bf0"
FILES = {'server/final_lavka.py': '6ca6593de83fabae7efb2d3b0e7ffee09e40b53344c38f169d6d6e23c09920a7', 'final-lavka.html': 'fa5f24b8e67de1539d09e6d6386ef0b97d24264a39a64bc4316ae4da167ab828', 'final-lavka.css': '0b6c1b23d54861488eee47fea448577d1eec009ee37aeead16e5bd3226bd2242', 'final-lavka.js': 'a3e10b512bde950bfab7bfa238dd193788eab1112d2d8d5da26e51fb87afaccb', 'final-lavka-entry.js': '81bea7aa478350e32db283ed6fb2d1d5ad1652508cf3ce3cb2ee0f10f02ad6c7', 'final-lavka-preview.json': '3a6fe60f3264bc999ae43a1b8921a00d440d07f3c030ed5257e47eac67d7a494', 'assets/nyan-future-vote/bear.png': '00eac6e92cbee87543a3229d295f4d497373e412e4c71ae3e835e7c3502e7ba2', 'assets/nyan-future-vote/nyanik.png': '5ce27397022c6a68f357de711ea966869852b62f59ad6213473d15804eea0e7c'}
PREVIOUS_SHA256 = {'server/final_lavka.py': '6ca6593de83fabae7efb2d3b0e7ffee09e40b53344c38f169d6d6e23c09920a7', 'final-lavka.html': '7c26068499eec7ff38b2de00d5adbfab7a7cb5c0eae7683a40fd4132e9c8a201', 'final-lavka.css': '0b6c1b23d54861488eee47fea448577d1eec009ee37aeead16e5bd3226bd2242', 'final-lavka.js': '4e1b21f9dab9466da7bfd0f1c691270ce2a5d7e4b6c9567caffd5bd25cfc8ec7', 'final-lavka-entry.js': 'a7b7464196c2f3915e95440fd15beb8ff52217b281a3f2ce89093f40c989d10b', 'final-lavka-preview.json': '3a6fe60f3264bc999ae43a1b8921a00d440d07f3c030ed5257e47eac67d7a494', 'assets/nyan-future-vote/bear.png': '00eac6e92cbee87543a3229d295f4d497373e412e4c71ae3e835e7c3502e7ba2', 'assets/nyan-future-vote/nyanik.png': '5ce27397022c6a68f357de711ea966869852b62f59ad6213473d15804eea0e7c'}
SERVICE = "nyan-wallet"
MARKER = "# NYAN_FINAL_LAVKA_V1"
BLOCK = '''
# NYAN_FINAL_LAVKA_V1
from .final_lavka import register_final_lavka as _register_final_lavka
if __import__("os").environ.get("NYAN_RESTORE_SCHEMA_ONLY") != "1":
    _register_final_lavka(backend_app.app)
'''
SCRIPT = '<script src="./final-lavka-entry.js?v=3"></script>'


def command(*args,check=True):
    return subprocess.run(args,capture_output=True,text=True,check=check)


def patch_init(source):
    ast.parse(source)
    if MARKER in source:
        return source
    if "backend_app" not in source:
        raise RuntimeError("Cannot locate the existing app; files unchanged")
    result=source.rstrip()+"\n"+BLOCK
    ast.parse(result)
    return result


def patch_index(source):
    if "final-lavka-entry.js" in source:
        return source.replace("final-lavka-entry.js?v=1\"", "final-lavka-entry.js?v=3\"").replace("final-lavka-entry.js?v=2\"", "final-lavka-entry.js?v=3\"")
    if "</body>" not in source:
        raise RuntimeError("Cannot locate HTML entry point")
    return source.replace("</body>",SCRIPT+"\n</body>",1)


def atomic(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,temp=tempfile.mkstemp(prefix=".final-lavka-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as stream:
            stream.write(data);stream.flush();os.fsync(stream.fileno())
        os.chmod(temp,path.stat().st_mode & 0o777 if path.exists() else 0o644)
        os.replace(temp,path)
    finally:
        Path(temp).unlink(missing_ok=True)


def download(path,checksum):
    url="https://raw.githubusercontent.com/qwertsyik0/nyan-wallet/"+REF+"/"+path
    with urlopen(Request(url,headers={"User-Agent":"Nyan-Final-Lavka/1"}),timeout=30) as response:
        data=response.read(3_000_001)
    if len(data)>3_000_000 or hashlib.sha256(data).hexdigest()!=checksum:
        raise RuntimeError("Release checksum mismatch: "+path)
    if path.endswith(".py"):
        ast.parse(data.decode("utf-8"),filename=path)
    return data


def healthy():
    deadline=time.monotonic()+70
    while time.monotonic()<deadline:
        try:
            with urlopen("http://127.0.0.1:8000/api/health",timeout=3) as r:health=json.load(r)
            with urlopen("http://127.0.0.1:8000/api/final-lavka/catalog",timeout=3) as r:data=json.load(r)
            with urlopen("http://127.0.0.1:8000/openapi.json",timeout=3) as r:routes=json.load(r)["paths"]
            expected=("/api/final-lavka/me","/api/final-lavka/buy","/api/final-lavka/owner/redeem")
            if health.get("ok") and len(data.get("items",[]))==22 and all(p in routes for p in expected):
                return
        except (OSError,ValueError,KeyError):
            pass
        time.sleep(2)
    raise RuntimeError("API health check failed")


def install(root,payloads,apply):
    initializer=root/"server/__init__.py";index=root/"index.html"
    if initializer.is_symlink() or index.is_symlink():
        raise RuntimeError("Refusing symlinked application files")
    changes={initializer:patch_init(initializer.read_text()).encode(),index:patch_index(index.read_text()).encode()}
    for name,data in payloads.items():
        target=root/name
        if target.is_symlink():
            raise RuntimeError("Refusing symlinked release path")
        if name.startswith("assets/") and target.exists():
            continue
        if target.exists() and target.read_bytes()!=data and hashlib.sha256(target.read_bytes()).hexdigest()!=PREVIOUS_SHA256.get(name):
            raise RuntimeError("A shop file was edited locally; refusing overwrite: "+name)
        changes[target]=data
    before={path:path.read_bytes() if path.exists() else None for path in changes}
    changes={path:data for path,data in changes.items() if before[path]!=data}
    print("Project:",root,"files:",len(changes))
    if not apply:
        print("Check passed. No files or balances changed.")
        return
    backup=root/".final-lavka-backups"/(time.strftime("%Y%m%d-%H%M%S")+"-"+str(os.getpid()))
    backup.mkdir(mode=0o700,parents=True)
    for path in changes:
        if before[path] is not None:
            saved=backup/path.relative_to(root);saved.parent.mkdir(parents=True,exist_ok=True);saved.write_bytes(before[path]);saved.chmod(0o600)
    (backup/"manifest.json").write_text(json.dumps({str(p.relative_to(root)):before[p] is not None for p in changes}))
    try:
        for path,data in changes.items():atomic(path,data)
        if changes:command("systemctl","restart",SERVICE)
        healthy()
    except BaseException:
        for path in changes:
            if before[path] is None:path.unlink(missing_ok=True)
            else:atomic(path,before[path])
        command("systemctl","restart",SERVICE,check=False)
        raise RuntimeError("Install failed; previous application files restored") from None
    print("Installed. Backup:",backup)
    print("Open in Telegram: https://t.me/nyancash_bot?startapp=final_lavka")
    print("Owner: review prices and rare stock, then open the shop in Management.")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True);mode.add_argument("--check",action="store_true");mode.add_argument("--apply",action="store_true")
    args=parser.parse_args()
    if not FILES or REF=="RELEASE_REF":raise RuntimeError("Unpublished installer")
    if args.apply and os.geteuid()!=0:raise RuntimeError("Run on root VPS")
    root=Path(command("systemctl","show",SERVICE,"-p","WorkingDirectory","--value").stdout.strip())
    if not root.is_absolute() or not (root/"server/backend_app.py").is_file():raise RuntimeError("Wallet service project not found")
    if command("systemctl","is-active",SERVICE,check=False).stdout.strip()!="active":raise RuntimeError("Wallet service is not active; nothing changed")
    payloads={name:download(name,digest) for name,digest in FILES.items()}
    install(root,payloads,args.apply)


if __name__=="__main__":
    try:main()
    except Exception as error:raise SystemExit("Installation stopped: "+str(error)) from None
