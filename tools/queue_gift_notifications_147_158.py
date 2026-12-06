#!/usr/bin/env python3
"""Queue only undelivered Telegram notices for the committed gift batch."""
import importlib.util
from pathlib import Path
from sqlalchemy import MetaData, Table, select, text
from sqlalchemy.dialects.postgresql import insert

p=Path("/root/issue_gifts_new.py")
spec=importlib.util.spec_from_file_location("issue_gifts",p)
batch=importlib.util.module_from_spec(spec);spec.loader.exec_module(batch)
engine,_=batch.connect()
pid=int(batch.service("MainPID"))
env=dict(x.split(b"=",1) for x in Path(f"/proc/{pid}/environ").read_bytes().split(b"\0") if b"=" in x)
if len(env.get(b"NYAN_TELEGRAM_RELAY_SECRET",b"").strip())<32:
    raise SystemExit("STOP: relay secret is not configured in running Wallet")
t=batch.tables(engine); a,cp,r=t["awards"],t["copies"],t["spend_requests"]
out=Table("telegram_relay_outbox",MetaData(),autoload_with=engine,resolve_fks=False)
count=0
with engine.begin() as c:
    c.execute(text("SELECT pg_advisory_xact_lock(692235142)"))
    for rid in sorted(batch.PLAN):
        row=c.execute(select(a).where(a.c.request_id==rid).with_for_update()).mappings().one()
        copy=c.execute(select(cp).where(cp.c.request_id==rid).with_for_update()).mappings().one()
        status=c.execute(select(r.c.status).where(r.c.id==rid).with_for_update()).scalar_one()
        if row["payload"] and batch.json.loads(row["payload"])!=batch.PLAN[rid][2]:
            raise RuntimeError(f"#{rid} prize differs from approved plan")
        if status!="fulfilled":
            raise RuntimeError(f"#{rid} not fulfilled; no notices queued")
        for label,table,record,col,uid,body in (
            ("status",a,row,"first_state",row["telegram_id"],f"Заявка #{rid} выполнена. Твой приз в следующем сообщении."),
            ("prize",a,row,"second_state",row["telegram_id"],f"Награда по заявке #{rid}\n{row['description']}"),
            ("owner",cp,copy,"state",batch.OWNER,copy["body"]),
        ):
            state=record[col]
            if state=="sent":continue
            if state not in ("pending","queued"):
                print(f"#{rid} {label}: {state}; проверить вручную, не повторяю")
                continue
            key=f"gift147158:{rid}:{label}"
            if state=="queued":
                prior=c.execute(select(out.c.state).where(out.c.source_key==key)).scalar_one_or_none()
                print(f"#{rid} {label}: relay={prior}")
                continue
            result=c.execute(insert(out).values(source_key=key,chat_id=uid,body=body,state="pending",attempts=0,created_at=batch.now()).on_conflict_do_nothing(index_elements=["source_key"]))
            c.execute(table.update().where(table.c.request_id==rid).values({col:"queued"}))
            count+=result.rowcount
print(f"NOTIFICATIONS_QUEUED: {count}; balances unchanged")
