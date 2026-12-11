"""Standalone NYAN WORLD. Never import Wallet startup or expose Wallet routes."""
import asyncio
import hashlib
import hmac
import json
import os
import time
import types
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response, JSONResponse
from sqlalchemy import (create_engine, MetaData, Table, Column, BigInteger, Integer,
                        String, Text, DateTime, select, text, literal)
import psycopg
from psycopg import sql

ROOT=Path(__file__).resolve().parents[1]
SCHEMA="nyan_world"
URL=os.environ["DATABASE_URL"].replace("postgresql+psycopg://","postgresql://",1)
if urlsplit(URL).hostname != os.environ.get("NYAN_TARGET_DB_HOST") or not urlsplit(URL).hostname.startswith("dpg-"):
    raise RuntimeError("Wrong Render database")
ACTIVE=os.getenv("NYAN_WORLD_ACTIVE")=="1"
TOKEN=os.getenv("NYAN_WORLD_BOT_TOKEN","")
OWNER=int(os.environ["OWNER_TELEGRAM_ID"])
PUBLIC="https://nyan-world-season1-20261202.onrender.com"
engine=create_engine(URL.replace("postgresql://","postgresql+psycopg://",1),
    connect_args={"options":"-csearch_path=nyan_world"},pool_pre_ping=True,pool_size=2,max_overflow=2)
def now():return datetime.now(timezone.utc)
def telegram(method, data):
    if not TOKEN: raise RuntimeError("World bot token is missing")
    req=urllib.request.Request("https://api.telegram.org/bot"+TOKEN+"/"+method,
        data=json.dumps(data).encode(),headers={"Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(req,timeout=12) as res: result=json.load(res)
    except Exception: raise RuntimeError("Telegram API request failed") from None
    if not result.get("ok"):raise RuntimeError("Telegram rejected request")
    return result["result"]
BOT_READY=False
if TOKEN:
    try: BOT_READY=telegram("getMe",{}).get("username","").lower()=="nyanworld_bot"
    except RuntimeError: pass
if ACTIVE:
    if not BOT_READY or len(os.getenv("NYAN_WORLD_WEBHOOK_SECRET",""))<32:raise RuntimeError("World bot configuration incomplete or invalid")
meta=MetaData()
users=Table("world_profiles",meta,Column("telegram_id",BigInteger,primary_key=True,autoincrement=False),
    Column("username",String(64)),Column("first_name",String(255)),Column("last_name",String(255)),Column("last_seen_at",DateTime(timezone=True)))
outbox=Table("telegram_relay_outbox",meta,Column("id",Integer,primary_key=True),
    Column("source_key",String(128),unique=True,nullable=False),Column("chat_id",BigInteger,nullable=False),
    Column("body",Text,nullable=False),Column("state",String(16),nullable=False),
    Column("attempts",Integer,nullable=False),Column("created_at",DateTime(timezone=True),nullable=False))
class User:
    __table__=users
    telegram_id=users.c.telegram_id
def verify(raw):
    if not ACTIVE:raise HTTPException(503,"Перенос NYAN WORLD ещё не завершён")
    try:
        pairs=parse_qsl(raw,strict_parsing=True)
        data=dict(pairs)
        if len(data)!=len(pairs):raise ValueError()
        received=data.pop("hash")
        check="\n".join(k+"="+v for k,v in sorted(data.items()))
        secret=hmac.new(b"WebAppData",TOKEN.encode(),hashlib.sha256).digest()
        expected=hmac.new(secret,check.encode(),hashlib.sha256).hexdigest()
        if not hmac.compare_digest(received,expected) or not -60<=time.time()-int(data["auth_date"])<=86400:raise ValueError()
        user=json.loads(data["user"]);uid=int(user["id"])
        if uid<=0:raise ValueError()
    except Exception:raise HTTPException(401,"Открой NYAN WORLD через @NyanWorld_bot") from None
    from sqlalchemy.dialects.postgresql import insert
    values={"telegram_id":uid,"username":str(user.get("username") or "")[:64],
        "first_name":str(user.get("first_name") or "")[:255],"last_name":str(user.get("last_name") or "")[:255],"last_seen_at":now()}
    with engine.begin() as c:c.execute(insert(users).values(**values).on_conflict_do_update(index_elements=["telegram_id"],set_={k:v for k,v in values.items() if k!="telegram_id"}))
    return user
def require_owner(user):
    if int(user["id"])!=OWNER:raise HTTPException(403,"Только организатор")
# Load exactly the World modules; bypass server/__init__.py and backend_app.
pkg=types.ModuleType("server");pkg.__path__=[str(ROOT/"server")]
core=types.ModuleType("server.backend_app")
core.User=User;core.engine=engine;core.OWNER_TELEGRAM_ID=OWNER
core.verify_init_data=verify;core.require_owner=require_owner;core.is_owner=lambda uid:int(uid)==OWNER
pkg.backend_app=core
sys.modules["server"]=pkg;sys.modules["server.backend_app"]=core
from server import nyan_world as world,world_hub as hub,world_news as news
TABLES={t.name:t for m in (world.m,hub.m,news.m) for t in m.tables.values()}
if not all(n.startswith("nw_") for n in TABLES):raise RuntimeError("Unexpected World table")
def count(conn,schema,name):
    return conn.execute(sql.SQL("SELECT count(*) FROM {}.{}").format(sql.Identifier(schema),sql.Identifier(name))).fetchone()[0]
def reseed(conn,name):
    ident=sql.Identifier(SCHEMA,name)
    seq=conn.execute("SELECT pg_get_serial_sequence(%s,'id')",(SCHEMA+"."+name,)).fetchone()[0] if "id" in TABLES[name].c else None
    if seq:
        largest=conn.execute(sql.SQL("SELECT max(id) FROM {}").format(ident)).fetchone()[0]
        if largest is not None:conn.execute("SELECT setval(%s::regclass,%s,true)",(seq,largest))
with psycopg.connect(URL,autocommit=True) as db:
    db.execute("CREATE SCHEMA IF NOT EXISTS nyan_world")
for m in (meta,world.m,hub.m,news.m):m.create_all(engine)
with psycopg.connect(URL) as db:
    db.execute("SELECT pg_advisory_xact_lock(72491203)")
    db.execute("CREATE TABLE IF NOT EXISTS nyan_world.migration_state (id integer primary key, source text not null, report jsonb not null)")
    prior=db.execute("SELECT report FROM nyan_world.migration_state WHERE id=1").fetchone()
    if not prior:
        if not db.execute("SELECT to_regclass('public.nyan_render_migration')").fetchone()[0]:raise RuntimeError("Verified source snapshot missing")
        if not db.execute("SELECT 1 FROM public.nyan_render_migration WHERE id=1").fetchone():raise RuntimeError("Verified source marker missing")
        report={}
        for name,t in TABLES.items():
            if count(db,SCHEMA,name):raise RuntimeError("World destination is not empty")
            if db.execute("SELECT to_regclass(%s)",("public."+name,)).fetchone()[0]:
                cols=sql.SQL(",").join(sql.Identifier(c.name) for c in t.columns)
                db.execute(sql.SQL("INSERT INTO {}.{} ({}) SELECT {} FROM public.{}").format(sql.Identifier(SCHEMA),sql.Identifier(name),cols,cols,sql.Identifier(name)))
                if count(db,SCHEMA,name)!=count(db,"public",name):raise RuntimeError("World count mismatch")
            elif name in ("nw_settings","nw_seasons","nw_countries","nw_requests","nw_ledger","nw_audit"):raise RuntimeError("Required World table missing")
            reseed(db,name);report[name]=count(db,SCHEMA,name)
        db.execute("""INSERT INTO nyan_world.world_profiles (telegram_id,username,first_name,last_name,last_seen_at)
            SELECT telegram_id,username,first_name,last_name,last_seen_at FROM public.users
            WHERE telegram_id IN (SELECT player_id FROM nyan_world.nw_countries UNION SELECT author_id FROM nyan_world.nw_requests)""")
        db.execute("INSERT INTO nyan_world.migration_state VALUES(1,'verified_snapshot',%s::jsonb)",(json.dumps(report),))
app=FastAPI(title="NYAN WORLD",docs_url=None,redoc_url=None,openapi_url=None)
app.include_router(world.router);app.include_router(hub.router);app.include_router(news.router)
from server import world_bank, world_alliances
from fastapi import Header
@app.get("/api/world/alliances")
def alliance_state(x_telegram_init_data:str=Header(default="",alias="X-Telegram-Init-Data")):
    user=world.auth(x_telegram_init_data)
    with engine.connect() as c:
        sid=c.execute(select(world.settings.c.active_season_id).where(world.settings.c.id==1)).scalar_one()
        return world_alliances.state(c,user,sid)

@app.get("/api/world/bank")
def bank_state(x_telegram_init_data:str=Header(default="",alias="X-Telegram-Init-Data")):
    user=world.auth(x_telegram_init_data)
    with engine.connect() as c:
        sid=c.execute(select(world.settings.c.active_season_id).where(world.settings.c.id==1)).scalar_one()
        return world_bank.state(c,user,sid)

@app.get("/api/health")
def health():
    with psycopg.connect(URL) as db:
        source,report=db.execute("SELECT source,report FROM nyan_world.migration_state WHERE id=1").fetchone()
    return {"ok":True,"service":"NYAN WORLD","active":ACTIVE,"bot_ready":BOT_READY,"wallet_loaded":False,"source":source,
            "countries":report.get("nw_countries"),"requests":report.get("nw_requests"),"world_tables":len(report)}
@app.get("/internal/world/import-ui")
def import_ui():
    if ACTIVE:raise HTTPException(404)
    return Response("""<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>NYAN WORLD | Импорт</title><style>body{font:16px system-ui;background:#fff2f8;color:#702549;max-width:480px;margin:32px auto;padding:16px}main{background:white;padding:24px;border-radius:20px}input,button{box-sizing:border-box;width:100%;margin:12px 0;padding:12px;border:1px solid #e8c5d6;border-radius:12px}button{background:#922954;color:white}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style><main><h1>Импорт NYAN WORLD</h1><p>Закрытый перенос игровых данных. Не используйте файлы базы кошелька.</p><form id="form"><label>Ключ импорта<input id="key" type="password" autocomplete="off" required></label><label>Файл экспорта<input id="file" type="file" accept=".json,application/json" required></label><button id="submit">Импортировать</button></form><pre id="result"></pre></main><script>document.getElementById('form').onsubmit=async e=>{e.preventDefault();const b=document.getElementById('submit'),r=document.getElementById('result'),k=document.getElementById('key');b.disabled=true;try{const health=await fetch('/api/health',{cache:'no-store'}).then(x=>x.json());if(health.active||!health.bot_ready)throw Error('Сервис не готов или токен бота не подтверждён');r.textContent='Импорт...';const f=document.getElementById('file').files[0];const res=await fetch('/internal/world/import',{method:'POST',headers:{'X-World-Import-Key':k.value,'Content-Type':'application/json'},body:f});const data=await res.json();if(!res.ok||!data.ok)throw Error('HTTP '+res.status+' '+(data.detail||'Ошибка'));r.textContent=JSON.stringify(data,null,2);k.value='';}catch(err){r.textContent=err.message}finally{b.disabled=false}}</script></html>""",media_type="text/html",headers={"Cache-Control":"no-store","Referrer-Policy":"no-referrer","X-Content-Type-Options":"nosniff","Content-Security-Policy":"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; form-action 'none'; frame-ancestors 'none'"})

@app.post("/internal/world/import")
async def import_world(request:Request):
    key=os.getenv("NYAN_WORLD_IMPORT_KEY","")
    if ACTIVE or len(key)<32 or not hmac.compare_digest(request.headers.get("X-World-Import-Key",""),key):raise HTTPException(403,"Forbidden")
    raw=bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw)>25*1024*1024:raise HTTPException(413,"Too large")
    try:
        payload=json.loads(raw)
        if set(payload)!=set(TABLES)|{"world_profiles"} or not all(isinstance(v,list) for v in payload.values()):raise ValueError()
        if len(payload["nw_settings"])!=1 or not payload["nw_countries"] or not payload["nw_seasons"]:raise ValueError()
        with psycopg.connect(URL) as db:
            db.execute("SELECT pg_advisory_xact_lock(72491203)")
            for name in payload:
                ident=sql.Identifier(SCHEMA,name)
                db.execute(sql.SQL("TRUNCATE {} RESTART IDENTITY").format(ident))
                db.execute(sql.SQL("INSERT INTO {} SELECT * FROM json_populate_recordset(NULL::{}, %s::json)").format(ident,ident),(json.dumps(payload[name]),))
                if count(db,SCHEMA,name)!=len(payload[name]):raise ValueError()
                if name in TABLES:reseed(db,name)
            report={name:count(db,SCHEMA,name) for name in TABLES}
            db.execute("UPDATE nyan_world.migration_state SET source='fresh_world_export',report=%s::jsonb WHERE id=1",(json.dumps(report),))
    except Exception:raise HTTPException(400,"World import rejected; no changes committed") from None
    return {"ok":True,"counts":report}
@app.post("/telegram/webhook")
async def webhook(request:Request):
    secret=os.getenv("NYAN_WORLD_WEBHOOK_SECRET","")
    if not ACTIVE or not secret or not hmac.compare_digest(secret,request.headers.get("X-Telegram-Bot-Api-Secret-Token","")):raise HTTPException(403)
    data=await request.json();message=data.get("message",{});chat=message.get("chat",{})
    if chat.get("type")=="private" and str(message.get("text","")).startswith("/start"):
        uid=int(chat["id"])
        from sqlalchemy.dialects.postgresql import insert
        profile=message.get("from",{})
        values={"telegram_id":uid,"username":str(profile.get("username") or "")[:64],"first_name":str(profile.get("first_name") or "")[:255],"last_name":str(profile.get("last_name") or "")[:255],"last_seen_at":now()}
        with engine.begin() as c:c.execute(insert(users).values(**values).on_conflict_do_update(index_elements=["telegram_id"],set_={k:v for k,v in values.items() if k!="telegram_id"}))
        await asyncio.to_thread(telegram,"sendMessage",{"chat_id":uid,"text":"NYAN WORLD\nОткрой кабинет своего государства.","reply_markup":{"inline_keyboard":[[{"text":"Открыть NYAN WORLD","web_app":{"url":PUBLIC}}]]}})
        with engine.begin() as c:c.execute(outbox.update().where(outbox.c.chat_id==uid,outbox.c.state=="failed").values(state="pending",attempts=0))
    return {"ok":True}
def send_one():
    with engine.begin() as c:
        item=c.execute(select(outbox).where(outbox.c.state=="pending").order_by(outbox.c.id).limit(1).with_for_update(skip_locked=True)).mappings().first()
        if not item:return False
        item=dict(item);c.execute(outbox.update().where(outbox.c.id==item["id"]).values(state="sending",attempts=item["attempts"]+1))
    if item["source_key"].startswith("world-final-20261211:player:") and now()>=datetime(2026,12,11,18,0,tzinfo=timezone.utc):
        with engine.begin() as c:c.execute(outbox.update().where(outbox.c.id==item["id"]).values(state="expired"))
        return True
    body=item["body"];data={"chat_id":item["chat_id"],"text":body}
    try:
        if body.startswith("NYAN_TG_RICH_V1:"):
            rich=json.loads(body.split(":",1)[1]);data.update(text=rich["text"],parse_mode="HTML",
                reply_markup={"inline_keyboard":[rich["buttons"]]})
        if ("Расчётный период 30.11.2026 — 03.12.2026" in body or "Расчётный период 03.12.2026 — 04.12.2026" in body or "Расчётный период 07.12.2026 — 11.12.2026" in body) and "ФИНАНСОВЫЙ ОТЧЁТ" in body:
            from html import escape
            data["text"]="\n".join("<b>"+escape(line)+"</b>" if line.startswith("Совет советника:") else escape(line) for line in body.split("\n"))
            data["parse_mode"]="HTML"
        result=telegram("sendMessage",data);state="sent"
    except Exception:state="failed"
    with engine.begin() as c:c.execute(outbox.update().where(outbox.c.id==item["id"]).values(state=state))
    if item["source_key"].startswith("world-final-20261211:"):
        print("WORLD_FINAL_EMBASSY "+json.dumps({"key":item["source_key"],"state":state},ensure_ascii=False),flush=True)
    if ("Расчётный период 30.11.2026 — 03.12.2026" in body or "Расчётный период 03.12.2026 — 04.12.2026" in body or "Расчётный период 07.12.2026 — 11.12.2026" in body) and "ФИНАНСОВЫЙ ОТЧЁТ" in body:
        country=next((line[8:] for line in body.splitlines() if line.startswith("Страна: ")),"?")
        print("WORLD_PERIOD_DELIVERY "+json.dumps({"id":item["id"],"country":country,"recipient":"owner" if item["chat_id"]==OWNER else "player","state":state},ensure_ascii=False),flush=True)
    if body.startswith("NYAN WORLD") and "ГОСУДАРСТВЕННЫЙ ГРАНТ | NYAN WORLD" in body or body.startswith("ГОСУДАРСТВЕННЫЙ ГРАНТ | NYAN WORLD"):
        from sqlalchemy import func
        with engine.connect() as c:
            counts=dict(c.execute(select(outbox.c.state,func.count()).where(outbox.c.body.contains("ГОСУДАРСТВЕННЫЙ ГРАНТ | NYAN WORLD")).group_by(outbox.c.state)).all())
        print("WORLD_GRANT_DELIVERY "+json.dumps({"states":counts,"recipient":"owner" if item["chat_id"]==OWNER else "player","state":state},ensure_ascii=False),flush=True)
    if item["source_key"]=="world-channel:shop-promo-20261206":
        message_id=result.get("message_id") if state=="sent" else None
        print("WORLD_SHOP_PROMO "+json.dumps({"state":state,"message_id":message_id,"url":f"https://t.me/NyanShoping/{message_id}" if message_id else None},ensure_ascii=False),flush=True)
    if item["source_key"].startswith("world-broadcast:inactivity-20261206:"):
        from sqlalchemy import func
        prefix="world-broadcast:inactivity-20261206:"
        with engine.connect() as c:
            counts=dict(c.execute(select(outbox.c.state,func.count()).where(outbox.c.source_key.startswith(prefix)).group_by(outbox.c.state)).all())
            complete=c.execute(select(outbox.c.chat_id).where(outbox.c.source_key.startswith(prefix),outbox.c.state=="sent").group_by(outbox.c.chat_id).having(func.count()==2)).all()
        print("WORLD_INACTIVITY_BROADCAST "+json.dumps({"states":counts,"both_delivered":len(complete)},ensure_ascii=False),flush=True)
    if item["source_key"].startswith("world-broadcast:delegation-20261208:"):
        from sqlalchemy import func
        with engine.connect() as c:
            counts=dict(c.execute(select(outbox.c.state,func.count()).where(
                outbox.c.source_key.startswith("world-broadcast:delegation-20261208:")).group_by(outbox.c.state)).all())
        print("WORLD_DELEGATION_DELIVERY "+json.dumps({"states":counts},ensure_ascii=False),flush=True)
    if item["source_key"].startswith("world-broadcast:advisor-guide-20261209:"):
        from sqlalchemy import func
        with engine.connect() as c:
            counts=dict(c.execute(select(outbox.c.state,func.count()).where(
                outbox.c.source_key.startswith("world-broadcast:advisor-guide-20261209:")).group_by(outbox.c.state)).all())
        print("WORLD_ADVISOR_GUIDE_DELIVERY "+json.dumps({"states":counts},ensure_ascii=False),flush=True)
    if item["source_key"].startswith("world-broadcast:embassy-warning-20261209:"):
        from sqlalchemy import func
        prefix="world-broadcast:embassy-warning-20261209:"
        counts={}
        with engine.connect() as c:
            for audience in ("warning","rest"):
                counts[audience]=dict(c.execute(select(outbox.c.state,func.count()).where(
                    outbox.c.source_key.startswith(prefix+audience+":")).group_by(outbox.c.state)).all())
        print("WORLD_EMBASSY_WARNING_DELIVERY "+json.dumps(counts,ensure_ascii=False),flush=True)
    if item["source_key"].startswith("world-broadcast:bank-launch-20261203:"):
        from sqlalchemy import func
        with engine.connect() as c:
            counts=dict(c.execute(select(outbox.c.state,func.count()).where(outbox.c.source_key.startswith("world-broadcast:bank-launch-20261203:")).group_by(outbox.c.state)).all())
        print("WORLD_BANK_BROADCAST "+json.dumps({"states":counts},ensure_ascii=False),flush=True)
    if "Расчётный период 03.12.2026 — 04.12.2026" in body and "ФИНАНСОВЫЙ ОТЧЁТ" in body:
        from sqlalchemy import func
        with engine.connect() as c:
            counts=dict(c.execute(select(outbox.c.state,func.count()).where(outbox.c.body.contains("Расчётный период 03.12.2026 — 04.12.2026"),outbox.c.body.contains("ФИНАНСОВЫЙ ОТЧЁТ")).group_by(outbox.c.state)).all())
        print("WORLD_DAILY_DELIVERY "+json.dumps({"states":counts},ensure_ascii=False),flush=True)
    if "ПОЛОЖИТЕЛЬНОЕ СОБЫТИЕ | NYAN WORLD" in body and "Событие выбрано случайным образом." in body:
        print("WORLD_EVENT_DELIVERY "+json.dumps({"recipient":"owner" if item["chat_id"]==OWNER else "player","state":state},ensure_ascii=False),flush=True)
    if "Экономический заслон" in body:
        print("WORLD_SANCTIONS_DELIVERY "+json.dumps({"recipient":"owner" if item["chat_id"]==OWNER else "player","state":state},ensure_ascii=False),flush=True)
    return True
def pending_review_summary():
    settings=world.settings
    countries=world.countries
    req=world.requests
    loans=world_bank.loans
    season=(select(settings.c.active_season_id).where(settings.c.id==1).scalar_subquery())
    submitted_requests=select(
        literal("request").label("source"),
        req.c.id,req.c.revision,req.c.kind,countries.c.name.label("country")
    ).select_from(req.join(countries,req.c.country_id==countries.c.id)).where(
        req.c.season_id==season,req.c.status=="submitted")
    submitted_loans=select(
        literal("loan").label("source"),loans.c.id,literal(0).label("revision"),
        literal("loan").label("kind"),countries.c.name.label("country")
    ).select_from(loans.join(countries,loans.c.country_id==countries.c.id)).where(
        loans.c.season_id==season,loans.c.status=="submitted")
    entries=submitted_requests.union_all(submitted_loans).subquery()
    with engine.connect() as c:
        return [dict(row) for row in c.execute(select(entries).order_by(entries.c.source,entries.c.id)).mappings()]

async def review_queue_log():
    previous=None
    while True:
        try:
            rows=await asyncio.to_thread(pending_review_summary)
            if rows!=previous:
                print("WORLD_REVIEW_QUEUE "+json.dumps({"submitted":rows},ensure_ascii=False),flush=True)
                previous=rows
        except Exception as exc:
            print("WORLD_REVIEW_QUEUE_ERROR "+type(exc).__name__,flush=True)
        await asyncio.sleep(20)

async def worker():
    while True:
        try:
            if not await asyncio.to_thread(send_one):await asyncio.sleep(4)
            else:await asyncio.sleep(.2)
        except Exception:await asyncio.sleep(10)
@app.on_event("startup")
async def startup():
    if ACTIVE:
        await asyncio.to_thread(world_bank.initialize,engine)
        await asyncio.to_thread(world_alliances.initialize,engine)
        from deployment import world_admin
        await asyncio.to_thread(world_admin.run)
        await asyncio.to_thread(telegram,"setWebhook",{"url":PUBLIC+"/telegram/webhook","secret_token":os.environ["NYAN_WORLD_WEBHOOK_SECRET"],"allowed_updates":["message"]})
        await asyncio.to_thread(telegram,"setChatMenuButton",{"menu_button":{"type":"web_app","text":"NYAN WORLD","web_app":{"url":PUBLIC}}})
        app.state.worker=asyncio.create_task(worker());app.state.reminders=asyncio.create_task(hub.reminders())
        app.state.review_queue=asyncio.create_task(review_queue_log())
@app.on_event("shutdown")
async def shutdown():
    for name in ("worker","reminders","review_queue"):
        task=getattr(app.state,name,None)
        if task:task.cancel()
ORIGINS=("https://nyan-wallet-qwert.duckdns.org","https://nyan-wallet-bridge.qwertsyik.workers.dev","https://nyan-wallet-api.onrender.com")
@app.get("/")
def home():
    return static("nyan-world.html")

@app.get("/{path:path}")
def static(path:str):
    if path in ("","index.html"):path="nyan-world.html"
    rel=Path(path)
    if any(p.startswith(".") for p in rel.parts) or rel.is_absolute():raise HTTPException(404)
    if len(rel.parts)==1 and (path.startswith("nyan-world") or path in ("world-hub.js","world-hub.css","wallet-tools.css")) and rel.suffix in (".html",".js",".css"):
        file=ROOT/rel
        if not file.is_file():raise HTTPException(404)
        if rel.suffix in (".html",".js"):
            body=file.read_text()
            for origin in ORIGINS:body=body.replace(origin,"")
            body=body.replace("через Nyan Wallet","через @NyanWorld_bot").replace("через кошелёк","через @NyanWorld_bot").replace(">Кошелёк<",">NYAN WORLD<")
            return Response(body,media_type="text/html" if rel.suffix==".html" else "application/javascript",headers={"Cache-Control":"no-store"})
        return FileResponse(file)
    if rel.parts and rel.parts[0]=="assets" and rel.suffix.lower() in (".webp",".png",".jpg",".jpeg",".svg",".gif",".woff2",".woff",".ttf"):
        file=(ROOT/rel).resolve()
        if (ROOT/"assets").resolve() in file.parents and file.is_file():return FileResponse(file)
    raise HTTPException(404)
