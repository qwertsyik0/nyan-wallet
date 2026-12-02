#!/usr/bin/env python3
"""Read-only, World-only export from the existing Wallet VPS to staging."""
import getpass
import os
import sys
import json
import subprocess
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from urllib.parse import urlsplit
from dotenv import dotenv_values
import psycopg
from psycopg import sql

ROOT=Path("/opt/nyan-wallet")
TARGET="https://nyan-world-season1-20261202.onrender.com"
TABLES=("nw_settings","nw_seasons","nw_countries","nw_requests","nw_request_history",
    "nw_ledger","nw_audit","nw_notices","nw_assets","nw_asset_periods","nw_news_views",
    "nw_hub_records","nw_treaty_confirmations","nw_request_messages","nw_player_presence",
    "nw_meeting_reminders","nw_news_posts")
OPTIONAL={"nw_assets","nw_asset_periods","nw_news_views","nw_hub_records","nw_treaty_confirmations",
    "nw_request_messages","nw_player_presence","nw_meeting_reminders","nw_news_posts"}

def main():
    if not ROOT.is_dir():raise RuntimeError("Run on the source Wallet VPS")
    pid=subprocess.check_output(["systemctl","show","nyan-wallet","-p","MainPID","--value"],text=True).strip()
    runtime={}
    if pid not in ("","0"):
        runtime=dict(x.decode().split("=",1) for x in Path("/proc",pid,"environ").read_bytes().split(b"\0") if b"=" in x)
    cfg={**dotenv_values(ROOT/".env"),**runtime}
    url=cfg["DATABASE_URL"].replace("postgresql+psycopg://","postgresql://").replace("postgres://","postgresql://",1)
    if (urlsplit(url).hostname or "").startswith("dpg-"):raise RuntimeError("Source must not be the Render database")
    offline="--offline" in sys.argv
    if not offline:
        with urlopen(TARGET+"/api/health",timeout=120) as res: health=json.load(res)
        if not health.get("ok") or health.get("service")!="NYAN WORLD" or health.get("active") or health.get("wallet_loaded") is not False:
            raise RuntimeError("Render must be a standalone inactive World service")
        print("Render ready; new bot validated:",health.get("bot_ready",False))
        if not health.get("bot_ready"):raise RuntimeError("New bot token has not been validated; no import")
        key=getpass.getpass("NYAN_WORLD_IMPORT_KEY from Render (hidden): ").strip()
        if len(key)<32:raise RuntimeError("Import key missing")
    payload={}
    with psycopg.connect(url,connect_timeout=15) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        names={r[0] for r in db.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' AND left(tablename,3)='nw_'")}
        unknown=names-set(TABLES)
        if unknown:raise RuntimeError("Unmapped World tables: "+", ".join(sorted(unknown)))
        for name in TABLES:
            if name not in names:
                if name not in OPTIONAL:raise RuntimeError("Required table missing: "+name)
                payload[name]=[]
                print(name+": missing; empty")
                continue
            payload[name]=db.execute(sql.SQL("SELECT COALESCE(json_agg(t),'[]'::json) FROM public.{} t").format(sql.Identifier(name))).fetchone()[0]
            print(name+": "+str(len(payload[name])))
        ids={int(r["player_id"]) for r in payload["nw_countries"] if r.get("player_id")}
        ids.update(int(r["author_id"]) for r in payload["nw_requests"] if r.get("author_id"))
        ids.update(int(r["author_id"]) for r in payload["nw_hub_records"] if r.get("author_id"))
        ids.update(int(r["author_id"]) for r in payload["nw_request_messages"] if r.get("author_id"))
        if cfg.get("OWNER_TELEGRAM_ID"):ids.add(int(cfg["OWNER_TELEGRAM_ID"]))
        payload["world_profiles"]=db.execute("""SELECT COALESCE(json_agg(t),'[]'::json) FROM
            (SELECT telegram_id,username,first_name,last_name,last_seen_at FROM public.users WHERE telegram_id=ANY(%s)) t""",(sorted(ids),)).fetchone()[0]
    if len(payload["nw_settings"])!=1 or not payload["nw_seasons"] or not payload["nw_countries"]:
        raise RuntimeError("Source World data incomplete")
    raw=json.dumps(payload,ensure_ascii=False,separators=(",",":")).encode()
    if len(raw)>25*1024*1024:raise RuntimeError("World export exceeds limit")
    if offline:
        os.umask(0o077)
        dest=Path("/root/nyan-world-export.json")
        fd=os.open(dest,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,"wb") as out:out.write(raw)
        print("World export saved:",dest)
        print("Use SFTP to transfer the file securely. Delete after verified import.")
        return
    req=Request(TARGET+"/internal/world/import",data=raw,headers={"X-World-Import-Key":key,"Content-Type":"application/json"})
    try:
        with urlopen(req,timeout=180) as res: result=json.load(res)
    except HTTPError as e:raise RuntimeError("Render import rejected; HTTP "+str(e.code)) from None
    if not result.get("ok"):raise RuntimeError("Import not confirmed")
    for name in TABLES:
        if result["counts"].get(name)!=len(payload[name]):raise RuntimeError("Count mismatch: "+name)
    with urlopen(TARGET+"/api/health",timeout=120) as res: final=json.load(res)
    if final.get("source")!="fresh_world_export" or final.get("active"):raise RuntimeError("Unexpected target status")
    print("WORLD IMPORT VERIFIED")
    print(json.dumps(final,ensure_ascii=False))
    print("Source unchanged; Wallet balances and transactions were not exported.")
    print("World remains inactive pending cutover.")
if __name__=="__main__":
    try:main()
    except RuntimeError as e:raise SystemExit(str(e))
    except Exception as e:raise SystemExit("Stopped: "+type(e).__name__+". Source unchanged.")
