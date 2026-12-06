#!/usr/bin/env python3
"""Explicit owner-approved prize batch. No random redraw or repeated credits."""
import os
import sys
import json
import subprocess
import time
import urllib.parse
import urllib.request
import urllib.error
from pathlib import Path
from datetime import datetime, timezone
from dotenv import dotenv_values
from sqlalchemy import (create_engine, MetaData, Table, Column, Integer,
    BigInteger, String, Text, DateTime, select, text, func, inspect)

OWNER=6289461565
# request: (payer, price, reward)
PLAN={
147:(8658763745,800,{"kind":"lapcoins","amount":1000}),
148:(5124338391,800,{"kind":"fixed_price","country":"Япония","price":149,"code":"#JPN4V8"}),
149:(8964128059,800,{"kind":"lapcoins","amount":750}),
150:(8991142553,800,{"kind":"certificate","rub":50,"code":"#CERT7K"}),
151:(8847231356,800,{"kind":"discount","percent":30,"code":"#D30M2P"}),
152:(7235315034,450,{"kind":"lapcoins","amount":300}),
153:(6008122279,800,{"kind":"lapcoins","amount":500}),
154:(6008122279,800,{"kind":"fixed_price","country":"Китай","price":200,"code":"#CN9R5X"}),
155:(6008122279,800,{"kind":"cashback","multiplier":3,"code":"#CB3K7Q"}),
156:(6008122279,800,{"kind":"bundle","percent":20,"amount":400,"code":"#D20T6W"}),
157:(6008122279,800,{"kind":"fixed_price","country":"США","price":67,"code":"#US6N4V"}),
158:(6008122279,800,{"kind":"cashback","multiplier":2,"code":"#CB2M8R"}),
}
TERMS="Промокод одноразовый, закреплён за получателем. Предъяви продавцу до оплаты. Скидки, спеццены, кэшбэк по этому промокоду и другие акции не суммируются."

def now(): return datetime.now(timezone.utc)
def service(key):
    return subprocess.check_output(["systemctl","show","nyan-wallet","-p",key,"--value"],text=True).strip()

def connect():
    if os.geteuid()!=0 or service("ActiveState")!="active":
        raise RuntimeError("Нужен root и активный Nyan Wallet")
    project=Path(service("WorkingDirectory"))
    if project.resolve()!=Path("/opt/nyan-wallet").resolve():
        raise RuntimeError("Не тот сервис кошелька")
    pid=int(service("MainPID"))
    if pid<=1:raise RuntimeError("Нет активного процесса")
    env=dict(x.decode().split("=",1) for x in Path(f"/proc/{pid}/environ").read_bytes().split(b"\0") if b"=" in x)
    cfg=dotenv_values(project/".env")
    url=env.get("DATABASE_URL") or cfg.get("DATABASE_URL")
    token=env.get("BOT_TOKEN") or cfg.get("BOT_TOKEN")
    owner=env.get("OWNER_TELEGRAM_ID") or cfg.get("OWNER_TELEGRAM_ID")
    if owner and int(owner)!=OWNER:raise RuntimeError("ID владельца не совпадает")
    if not url or not token:raise RuntimeError("Не найдены настройки активного Wallet")
    if url.startswith(("postgres://","postgresql://")):
        url="postgresql+psycopg://"+url.split("://",1)[1]
    if not url.startswith("postgresql+"):raise RuntimeError("Нужен PostgreSQL")
    return create_engine(url,pool_pre_ping=True),token

def tables(engine):
    m=MetaData()
    t={name:Table(name,m,autoload_with=engine,resolve_fks=False) for name in
       ("users","spend_requests","transactions","wallet_notifications","spend_request_meta","admin_audit","promo_codes")}
    if inspect(engine).has_table("prize_gifts"):
        t["prize_gifts"]=Table("prize_gifts",m,autoload_with=engine,resolve_fks=False)
    t["awards"]=Table("nyan_gift_prize_awards",m,
        Column("request_id",Integer,primary_key=True),Column("telegram_id",BigInteger,nullable=False),
        Column("kind",String(32),nullable=False),Column("code",String(7),unique=True),
        Column("payload",Text,nullable=False),Column("description",Text,nullable=False),
        Column("created_at",DateTime(timezone=True),nullable=False),Column("redeemed_at",DateTime(timezone=True)),
        Column("first_state",String(16),nullable=False),Column("second_state",String(16),nullable=False),
        Column("first_message_id",BigInteger),Column("second_message_id",BigInteger))
    t["copies"]=Table("nyan_gift_owner_copies",m,
        Column("request_id",Integer,primary_key=True),Column("state",String(16),nullable=False),
        Column("message_id",BigInteger),Column("body",Text,nullable=False))
    return t

def describe(p):
    k=p["kind"]
    if k=="lapcoins":return f"Твой приз: {p['amount']} лапкоинов. Они уже начислены на баланс Nyan Wallet."
    if k=="fixed_price": body=f"Твой приз: ФИЗ — {p['country']} за {p['price']} ₽."
    elif k=="certificate":body=f"Твой приз: сертификат на {p['rub']} ₽ для оплаты покупки в Nyan Shop."
    elif k=="discount":body=f"Твой приз: скидка {p['percent']}% на одну покупку в Nyan Shop."
    elif k=="cashback":body=f"Твой приз: {'двойной' if p['multiplier']==2 else 'тройной'} кэшбэк лапкоинами на одну следующую покупку в Nyan Shop."
    elif k=="cashback_bundle":body=f"Твой приз: двойной кэшбэк лапкоинами на одну следующую покупку и {p['amount']} лапкоинов. Лапкоины уже начислены."
    elif k=="bundle":body=f"Твой приз: скидка {p['percent']}% на покупку в Nyan Shop и {p['amount']} лапкоинов. Лапкоины уже начислены."
    else:raise RuntimeError("Неизвестный приз")
    return body+f"\nПромокод: {p['code']}\n{TERMS}"

def notify(c,t,uid,kind,title,body,ts):
    c.execute(t["wallet_notifications"].insert().values(telegram_id=uid,kind=kind,title=title,body=body,is_read=False,created_at=ts))

def issue(engine,t):
    r,u,a,cp=t["spend_requests"],t["users"],t["awards"],t["copies"]
    with engine.begin() as c:
        c.execute(text("SELECT pg_advisory_xact_lock(692235142)"))
        a.create(c,checkfirst=True)
        cp.create(c,checkfirst=True)
        rows=c.execute(select(r).where(r.c.id.in_(PLAN)).order_by(r.c.id).with_for_update()).mappings().all()
        if {x["id"] for x in rows}!=set(PLAN):
            raise RuntimeError("Найдены не все заявки 147–158")
        gifts={}
        if "prize_gifts" in t:
            g=t["prize_gifts"]
            gifts={x["request_id"]:x for x in c.execute(select(g).where(g.c.request_id.in_(PLAN))).mappings()}
        ids={x["telegram_id"] for x in rows}|{x["recipient_id"] for x in gifts.values()}|{OWNER}
        users={x["telegram_id"]:x for x in c.execute(select(u).where(u.c.telegram_id.in_(ids)).order_by(u.c.telegram_id).with_for_update()).mappings()}
        if not ids<=set(users):raise RuntimeError("Не все кошельки найдены")
        # Validate every row and all codes before credits.
        todo=[]
        for x in rows:
            rid=x["id"]; payer,cost,p=PLAN[rid]; g=gifts.get(rid)
            if x["telegram_id"]!=payer or x["cost"]!=cost or ("Улучшенный подарок" if cost==800 else "Случайный подарок") not in x["reward_title"]:
                raise RuntimeError(f"#{rid}: заявка не совпадает с планом")
            if g and g["sender_id"]!=payer:raise RuntimeError(f"#{rid}: неверный отправитель")
            recipient=g["recipient_id"] if g else payer
            prior=c.execute(select(a).where(a.c.request_id==rid)).mappings().first()
            copy=c.execute(select(cp).where(cp.c.request_id==rid)).mappings().first()
            if prior:
                if x["status"]!="fulfilled" or prior["telegram_id"]!=recipient or json.loads(prior["payload"])!=p or not copy:
                    raise RuntimeError(f"#{rid}: ранее выдан другой приз; пакет остановлен")
                print(f"#{rid}: уже выдана, повторного начисления нет")
                continue
            if copy or x["status"]!="pending":raise RuntimeError(f"#{rid}: статус не pending")
            code=p.get("code")
            if code:
                if len(code)>7:raise RuntimeError("Длина кода")
                bare=code.lstrip("#").upper()
                for table in (a,t["promo_codes"]):
                    if c.execute(select(table.c.code).where(func.upper(func.ltrim(table.c.code,"#"))==bare)).first():
                        raise RuntimeError(f"#{rid}: код {code} уже существует")
            todo.append((rid,payer,recipient,p))
        for rid,payer,uid,p in todo:
            ts=now();desc=describe(p);amount=p.get("amount",0)
            if amount:
                c.execute(u.update().where(u.c.telegram_id==uid).values(balance=u.c.balance+amount))
                c.execute(t["transactions"].insert().values(telegram_id=uid,amount=amount,operation_type="gift_prize",description=f"Приз по заявке #{rid}: {amount} лапкоинов",created_at=ts))
            c.execute(a.insert().values(request_id=rid,telegram_id=uid,kind=p["kind"],code=p.get("code"),payload=json.dumps(p,ensure_ascii=False),description=desc,created_at=ts,first_state="pending",second_state="pending"))
            c.execute(r.update().where(r.c.id==rid).values(status="fulfilled",processed_at=ts))
            meta=t["spend_request_meta"]
            old=c.execute(select(meta).where(meta.c.request_id==rid)).mappings().first()
            comment=((old["owner_comment"]+"\n") if old and old["owner_comment"] else "")+desc
            if old:c.execute(meta.update().where(meta.c.request_id==rid).values(owner_comment=comment,updated_at=ts))
            else:c.execute(meta.insert().values(request_id=rid,owner_comment=comment,updated_at=ts))
            notify(c,t,uid,"reward_status","Заявка выполнена",f"Заявка #{rid} выполнена.",ts)
            notify(c,t,uid,"gift_prize","Твой приз",desc,ts)
            if payer!=uid:notify(c,t,payer,"reward_status","Подарок выдан",f"Подарок #{rid} для ID {uid} выдан.",ts)
            who=("@"+users[uid]["username"]) if users[uid]["username"] else "без username"
            body=f"Копия выдачи #{rid}\nПолучатель: {who} | ID {uid}\n"+(f"Отправитель: ID {payer}\n" if payer!=uid else "")+desc
            c.execute(cp.insert().values(request_id=rid,state="pending",body=body))
            notify(c,t,OWNER,"gift_prize","Копия выдачи",body,ts)
            c.execute(t["admin_audit"].insert().values(action="gift_prize_fulfilled",target_telegram_id=uid,details=json.dumps({"request_id":rid,"prize":p,"payer":payer},ensure_ascii=False),created_at=ts))
            print(f"#{rid}: {desc}")
    print("PRIZES_COMMITTED")

def send(token,uid,body):
    req=urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage",data=urllib.parse.urlencode({"chat_id":uid,"text":body}).encode())
    try:
        with urllib.request.urlopen(req,timeout=20) as res:result=json.load(res)
        return ("sent",result["result"]["message_id"]) if result.get("ok") else ("pending",None)
    except urllib.error.HTTPError as e:
        return ("pending" if e.code in (400,401,403,404,429) else "uncertain",None)
    except Exception:return "uncertain",None

def deliver(engine,t,token):
    # Never send Wallet notifications from another bot.
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/getMe",timeout=15) as res:
            identity=json.load(res)
        if not identity.get("ok") or identity.get("result",{}).get("username","").lower()!="nyancash_bot":
            raise RuntimeError("Неверный бот")
    except Exception:
        print("PRIZES_COMMITTED; Telegram: бот не подтверждён, уведомления сохранены в кошельке.",file=sys.stderr)
        return 2
    failures=[]
    for rid in sorted(PLAN):
        for label,table,statecol,msgcol in (("статус",t["awards"],"first_state","first_message_id"),("приз",t["awards"],"second_state","second_message_id"),("копия владельцу",t["copies"],"state","message_id")):
            with engine.begin() as c:
                row=c.execute(select(table).where(table.c.request_id==rid).with_for_update()).mappings().one()
                if row[statecol]=="sent":continue
                if row[statecol]!="pending":
                    failures.append(f"#{rid} {label}: {row[statecol]} — проверить вручную");continue
                c.execute(table.update().where(table.c.request_id==rid).values({statecol:"sending"}))
                uid=OWNER if label=="копия владельцу" else row["telegram_id"]
                body=row["body"] if uid==OWNER and label=="копия владельцу" else (f"Заявка #{rid} выполнена. Твой приз в следующем сообщении." if label=="статус" else f"Награда по заявке #{rid}\n{row['description']}")
            state,mid=send(token,uid,body)
            with engine.begin() as c:c.execute(table.update().where(table.c.request_id==rid).values({statecol:state,msgcol:mid}))
            print(f"#{rid} {label}: {state}")
            if state!="sent":failures.append(f"#{rid} {label}: {state}")
            time.sleep(1.1)
    if failures:
        print("Выдача завершена; Telegram-доставка не полностью подтверждена:\n"+"\n".join(failures))
        return 2
    print("GIFTS_147_158_ISSUED_AND_COPIES_SENT")
    return 0

def redeem(engine,t,code):
    a=t["awards"]
    with engine.begin() as c:
        row=c.execute(select(a).where(a.c.code==code.upper()).with_for_update()).mappings().first()
        if not row:raise RuntimeError("Код не найден")
        if row["redeemed_at"]:raise RuntimeError("Код уже использован")
        c.execute(a.update().where(a.c.request_id==row["request_id"]).values(redeemed_at=now()))
        print(f"Погашен {row['code']}, владелец ID {row['telegram_id']}\n{row['description']}")

if __name__=="__main__":
    try:
        if sys.argv[1:]!=["--apply"] and not (len(sys.argv)==3 and sys.argv[1]=="--redeem"):
            raise RuntimeError("Укажи --apply или --redeem '#КОД'")
        engine,token=connect()
        t=tables(engine)
        if sys.argv[1]=="--redeem":
            redeem(engine,t,sys.argv[2])
        else:
            issue(engine,t)
            sys.exit(deliver(engine,t,token))
    except RuntimeError as e:
        print("STOP:",str(e),file=sys.stderr);sys.exit(1)
    except Exception as e:
        print("STOP:",type(e).__name__,"— проверь состояние заявок; повторный запуск защищён от повторных начислений",file=sys.stderr);sys.exit(1)
