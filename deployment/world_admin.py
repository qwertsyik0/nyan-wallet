"""Render control-plane-only World administration. No public admin HTTP route."""
import hashlib
import json
import os
from uuid import UUID, uuid5
from sqlalchemy import select
from fastapi import HTTPException
from server import nyan_world as w, world_news as news, backend_app as core

def log(value):
    print("WORLD_ADMIN "+w.pack(value),flush=True)

def country_public(co):
    return {k:co[k] for k in ("id","name","budget","income","expense","debt","frozen")} | {"indicators":json.loads(co["indicators"])}

def snapshot(c,sid):
    cs=[dict(x) for x in c.execute(select(w.countries).where(w.countries.c.season_id==sid).order_by(w.countries.c.id)).mappings()]
    for co in cs:log({"country":country_public(co)})
    for r in c.execute(select(w.requests).where(w.requests.c.season_id==sid,w.requests.c.status.in_(["submitted","needs_revision","approved","in_progress"])).order_by(w.requests.c.id)).mappings():
        log({"request":{k:r[k] for k in ("id","country_id","title","body","kind","status","revision","comment","effects")}})
    from server import world_bank as bank
    for r in c.execute(select(bank.loans).where(bank.loans.c.season_id==sid,bank.loans.c.status.in_(("submitted","active","overdue")))).mappings():
        log({"bank_loan":{k:r[k] for k in ("id","country_id","product","principal","outstanding","rate","term","paid","missed","status","purpose","comment")}})
    fund=c.execute(select(bank.funds).where(bank.funds.c.id==sid)).mappings().first()
    log({"bank_reserve":fund["cash"] if fund else None})
    for a in c.execute(select(w.audit).where(w.audit.c.kind.in_(("cycle","cycle_batch"))).order_by(w.audit.c.id.desc()).limit(110)).mappings():
        d=json.loads(a["payload"])
        log({"cycle_audit":{"id":a["id"],"kind":a["kind"],"created_at":str(a["created_at"]),"data":{k:d[k] for k in ("country_id","reason","period_date","from","to","days","season_id") if k in d}}})
    for a in c.execute(select(w.assets).where(w.assets.c.season_id==sid)).mappings():
        log({"asset":{k:a[k] for k in ("id","country_id","title","status","remaining","income","expense","condition")}})
    log({"snapshot_complete":True,"season_id":sid})

def validate_fields(d,allowed):
    if not isinstance(d,dict) or set(d)-set(allowed):
        w.fail("Некорректные поля административной команды")

def delta_indicators(co,deltas):
    existing=json.loads(co["indicators"])
    result={}
    for requested,delta in w.indicators(deltas).items():
        matches=[k for k in existing if k.casefold()==requested.casefold()]
        if len(matches)!=1:w.fail("Показатель отсутствует или неоднозначен: "+requested)
        k=matches[0]
        result[k]=max(0,min(100,existing[k]+delta))
    return result

def audit_action(c,uid,key,kind,data):
    p=w.Action(operation_id=key,kind=kind,data=data)
    w.perform(c,{"id":uid},p)
    c.execute(w.audit.insert().values(operation_id=str(key),actor_id=uid,kind=kind,payload=w.pack(data),created_at=w.now()))


def settle_20261212_16(c,sid,uid,key):
    """One-off, guarded catch-up for five complete Moscow dates."""
    from datetime import date
    from zoneinfo import ZoneInfo
    from uuid import NAMESPACE_URL
    from server import world_bank as bank
    if sid!=1:w.fail("Ожидался первый сезон")
    days=tuple(date(2026,12,i) for i in range(12,17))
    labels=tuple(d.strftime("%d.%m.%Y") for d in days)
    prefix="Суточный расчётный период · "
    title="Расчётный период 12.12.2026 – 16.12.2026"
    expected={1:["Россия",19550,2700,1750,0],
        2:["США",15800,2500,2300,0],
        3:["Китай",9525,2300,2775,0],
        4:["Франция",5150,2450,1750,0],
        5:["Германия",25800,2050,1600,1000],
        6:["Великобритания",20750,1800,1450,0],
        7:["Турция",17750,1500,1150,0],
        8:["Северная Корея",6800,1100,950,0],
        9:["Польша",9150,1200,1250,0],
        10:["Украина",14300,1100,850,0],
        11:["Казахстан",13750,1400,1050,0],
        12:["Израиль",10700,2300,1700,0],
        13:["Нидерланды",11950,1800,1450,0],
        14:["Молдова",7950,800,650,0],
        15:["Таиланд",13900,1300,1000,0],
        16:["Иран",14900,1500,1200,0],
        17:["Эстония",12600,1000,800,0],
        18:["Финляндия",50,1350,1700,0],
        19:["Япония",6350,2400,2100,0],
        20:["Южная Корея",16700,1700,1350,0],
        21:["Монголия",8900,850,650,0],
        22:["Бельгия",16400,1350,1150,0],
        23:["Латвия",9900,950,750,0],
        24:["Италия",15950,2050,1700,0],
        25:["Сербия",10400,1000,800,0]}
    countries=[dict(r) for r in c.execute(select(w.countries).where(w.countries.c.season_id==sid)
               .order_by(w.countries.c.id).with_for_update()).mappings()]
    actual={r["id"]:[r[k] for k in ("name","budget","income","expense","debt")] for r in countries}
    if actual!=expected:w.fail("Казна, долг, ставки или состав стран изменились после сверки")
    closing=w.row(c,w.audit,895)
    prev=json.loads(closing["payload"])
    if closing["kind"]!="cycle_batch" or prev["season_id"]!=sid or prev["to"]!="2026-12-11":
        w.fail("Прошлый расчёт не подтверждён")
    kinds=("cycle","cycle_batch","period_batch","apply","review","country","asset_save","reverse","npc_sanctions_target")
    latest=c.execute(select(w.audit.c.id).where(w.audit.c.id>895,w.audit.c.kind.in_(kinds))).scalars().all()
    if set(latest)!={906,907}:w.fail("После сверки изменился журнал расчётов или решений")
    if c.execute(select(w.assets.c.id).where(w.assets.c.season_id==sid)).first():
        w.fail("Активы требуют отдельной сверки")
    old=c.execute(select(w.ledger).where(w.ledger.c.season_id==sid,w.ledger.c.reason==prefix+"11.12.2026")).mappings().all()
    if len(old)!=len(expected) or {r["country_id"] for r in old}!=set(expected):
        w.fail("Не подтверждены итоги 11 декабря")
    if c.execute(select(w.ledger.c.id).where(w.ledger.c.reversal_of.in_([r["id"] for r in old]))).first():
        w.fail("Предыдущий расчёт изменён")
    opening={r["country_id"]:r["balance_after"] for r in old}
    if c.execute(select(w.ledger.c.id).where(w.ledger.c.season_id==sid,w.ledger.c.reason.in_(tuple(prefix+d for d in labels)))).first():
        w.fail("Обнаружен уже начисленный день")
    loans=c.execute(select(bank.loans).where(bank.loans.c.season_id==sid,bank.loans.c.status.in_(bank.OPEN)).with_for_update()).mappings().all()
    if len(loans)!=1 or tuple(loans[0][k] for k in ("id","country_id","status","principal","outstanding","term","rate","paid","missed"))!=(2,5,"active",1000,1000,5,3,0,0):
        w.fail("Кредитный график изменился")
    if c.execute(select(bank.payments.c.id).where(bank.payments.c.loan_id==2)).first():w.fail("Обнаружен ранее проведённый платёж")
    issued=c.execute(select(w.ledger.c.created_at).where(w.ledger.c.country_id==5,w.ledger.c.season_id==sid,
         w.ledger.c.reason=="Международный банк: выдача кредита №2",w.ledger.c.delta==1000)).scalars().one()
    issued_day=issued.astimezone(ZoneInfo("Europe/Moscow")).date()
    if issued_day!=days[0] or w.row(c,bank.funds,sid)["cash"]!=49000:w.fail("Не подтверждены дата выдачи или резерв")
    report=[]; notices=0; blocked=[]
    fmt=lambda n:f"{n:,}".replace(","," ")
    plus=lambda n:f"{n:+,}".replace(","," ")
    for co in countries:
        cid=co["id"];before=co["budget"]; inc=co["income"];exp=co["expense"]
        delta=inc-exp
        if before+min(0,delta)*len(days)<0:
            blocked.append({"country":co["name"],"budget":before,"shortfall":-(before+delta*len(days))})
            continue
        entries=[]
        for day,label in zip(days,labels):
            op=str(uuid5(NAMESPACE_URL,f"nyan-world:daily-period:{sid}:{label}:{cid}"))
            if c.execute(select(w.audit.c.id).where(w.audit.c.operation_id==op)).first():w.fail("День уже закрыт")
            w.money(c,co,delta,prefix+label,op,uid)
            pre_bank=co["budget"]
            if cid==5 and day>issued_day:
                bank.cycle(c,co,op,uid)
            paid=pre_bank-co["budget"]
            entry={"date":label,"income":inc,"expense":exp,"delta":delta,"bank_payment":paid,"balance_after":co["budget"]}
            entries.append(entry)
            c.execute(w.audit.insert().values(operation_id=op,actor_id=uid,kind="cycle",payload=w.pack(
                {"country_id":cid,"reason":prefix+label,"period_date":label,**entry}),created_at=w.now()))
        income=inc*len(days);expense=exp*len(days);saldo=income-expense
        payment=sum(e["bank_payment"] for e in entries);net=saldo-payment
        if before+net!=co["budget"]:w.fail("Баланс не сошёлся")
        if cid==5 and ([e["bank_payment"] for e in entries]!=[0,230,224,218,212] or co["debt"]!=200):
            w.fail("График Германии не сошёлся")
        advice=(f"сократите регулярные расходы: дефицит {fmt(-delta)} gc в сутки." if delta<0 else
                "оставьте резерв на следующий взнос по кредиту." if cid==5 else
                "сохраните резерв на текущие расходы перед новыми проектами.")
        rows="\n".join(f"{e['date']}: +{fmt(e['income'])} / −{fmt(e['expense'])}, сальдо {plus(e['delta'])} gc"+
                     (f", банку −{fmt(e['bank_payment'])} gc" if e["bank_payment"] else "") for e in entries)
        msg=(f"ФИНАНСОВЫЙ ОТЧЁТ\n{title}\nСтрана: {co['name']}\n\n"
             f"доход: +{fmt(income)} gc\nрасход: −{fmt(expense)} gc\nоперационное сальдо: {plus(saldo)} gc\n"
             + (f"платежи банку: −{fmt(payment)} gc\nостаток долга: {fmt(co['debt'])} gc\n" if payment else "")
             + f"итог периода: {plus(net)} gc\n\n{rows}\n\nказна после прошлого расчёта: {fmt(opening[cid])} gc\n"
             f"прочие операции до начисления: {plus(before-opening[cid])} gc\nказна сейчас: {fmt(co['budget'])} gc\n\nсовет советника: {advice}")
        player=co["player_id"]
        w.notify(c,player or uid,msg,mirror=False);notices+=1
        if player and player!=uid:
            w.notify(c,uid,"копия отчёта организатору\n"+msg,mirror=False);notices+=1
        report.append({"country_id":cid,"country":co["name"],"before":before,"income":income,"expense":expense,
                       "payment":payment,"net":net,"after":co["budget"],"entries":entries})
    if blocked!=[{"country":"Финляндия","budget":50,"shortfall":1700}] or len(report)!=24 or w.row(c,bank.funds,sid)["cash"]!=49884:
        w.fail("Контрольные итоги не сошлись")
    batch=str(uuid5(NAMESPACE_URL,f"nyan-world:daily-period:2026-12-11:2026-12-16:{sid}"))
    c.execute(w.audit.insert().values(operation_id=batch,actor_id=uid,kind="cycle_batch",
        payload=w.pack({"season_id":sid,"from":"2026-12-11","to":"2026-12-16","days":list(labels),
                        "blocked":blocked,"report":report}),created_at=w.now()))
    return {"period":title,"countries":len(report),"notices":notices,"blocked":blocked,
            "income":sum(r["income"] for r in report),"expense":sum(r["expense"] for r in report),
            "payments":sum(r["payment"] for r in report),"net":sum(r["net"] for r in report),
            "germany":next(r["after"] for r in report if r["country_id"]==5),
            "reserve":49884}

def run_step(c,sid,uid,key,step):
    kind=step.get("kind")

    if kind=="settle_20261217_18":
        validate_fields(step,{"kind"})
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from uuid import NAMESPACE_URL
        from server import world_bank as bank
        if sid!=1 or datetime.now(ZoneInfo("Europe/Moscow")).date().isoformat()<"2026-12-19":
            w.fail("Неверный сезон или незаконченные сутки")
        labels=("17.12.2026","18.12.2026")
        prefix="Суточный расчётный период · "
        batch=str(uuid5(NAMESPACE_URL,f"nyan-world:daily-period:2026-12-16:2026-12-18:{sid}"))
        baseline=str(uuid5(NAMESPACE_URL,f"nyan-world:daily-period:2026-12-11:2026-12-16:{sid}"))
        a=c.execute(select(w.audit).where(w.audit.c.operation_id==baseline,w.audit.c.kind=="cycle_batch")).mappings().one()
        prev=json.loads(a["payload"])
        sa=c.execute(select(w.audit).where(w.audit.c.kind=="cycle_supplement",
            w.audit.c.created_at>=a["created_at"])).mappings().one()
        supp=json.loads(sa["payload"])
        if (prev["season_id"],prev["to"],supp["original_batch"],supp["country_id"],supp["after"])!=(sid,"2026-12-16",baseline,18,0):
            w.fail("Закрытие 16 декабря не подтверждено")
        kinds=("cycle","cycle_batch","cycle_supplement","period_batch","apply","review","country","asset_save","reverse","npc_sanctions_target","admin_grant","universal_grant")
        if c.execute(select(w.audit.c.id).where(w.audit.c.id>sa["id"],w.audit.c.kind.in_(kinds))).first():
            w.fail("После последнего расчёта изменился игровой журнал")
        expected={r["country_id"]:(r["after"],r["entries"][-1]["income"],r["entries"][-1]["expense"]) for r in prev["report"]}
        expected[18]=(supp["after"],supp["entries"][-1]["income"],supp["entries"][-1]["expense"])
        cs=[dict(x) for x in c.execute(select(w.countries).where(w.countries.c.season_id==sid)
            .order_by(w.countries.c.id).with_for_update()).mappings()]
        if set(expected)!=set(range(1,26)) or {r["id"]:(r["budget"],r["income"],r["expense"]) for r in cs}!=expected:
            w.fail("После 16 декабря изменились казна, ставки или состав стран")
        old=c.execute(select(w.ledger).where(w.ledger.c.season_id==sid,w.ledger.c.reason==prefix+"16.12.2026")).mappings().all()
        if len(old)!=25 or {r["country_id"] for r in old}!=set(expected) or (
                c.execute(select(w.ledger.c.id).where(w.ledger.c.reversal_of.in_([r["id"] for r in old]))).first()):
            w.fail("Суточные записи за 16 декабря не подтверждены")
        if c.execute(select(w.ledger.c.id).where(w.ledger.c.season_id==sid,w.ledger.c.reason.in_([prefix+d for d in labels]))).first():
            w.fail("Уже есть начисления за 17–18 декабря")
        if c.execute(select(w.assets.c.id).where(w.assets.c.season_id==sid)).first():
            w.fail("Активы требуют отдельной сверки")
        ls=c.execute(select(bank.loans).where(bank.loans.c.season_id==sid,bank.loans.c.status.in_(bank.OPEN)).with_for_update()).mappings().all()
        if len(ls)!=1 or tuple(ls[0][k] for k in ("id","country_id","status","principal","outstanding","term","rate","paid","missed"))!=(2,5,"active",1000,200,5,3,4,0):
            w.fail("График Германии изменился")
        if {r["id"]:r["debt"] for r in cs if r["debt"]}!={5:200} or w.row(c,bank.funds,sid)["cash"]!=49884:
            w.fail("Долги или резерв банка изменились")
        report=[];blocked=[];notices=0
        fmt=lambda n:f"{n:,}".replace(","," ")
        for co in cs:
            cid=co["id"];before=co["budget"]; inc=co["income"]; exp=co["expense"]
            delta=inc-exp
            if before+min(0,delta)*2<0:
                blocked.append({"country":co["name"],"country_id":cid,"budget":before,"shortfall":-(before+delta*2)})
                continue
            entries=[]
            for d in labels:
                op=str(uuid5(NAMESPACE_URL,f"nyan-world:daily-period:{sid}:{d}:{cid}"))
                if c.execute(select(w.audit.c.id).where(w.audit.c.operation_id==op)).first():w.fail("День уже закрыт")
                w.money(c,co,delta,prefix+d,op,uid)
                pre=co["budget"]
                if cid==5 and d==labels[0]:bank.cycle(c,co,op,uid)
                e={"country_id":cid,"period_date":d,"reason":prefix+d,"income":inc,"expense":exp,"delta":delta,
                   "bank_payment":pre-co["budget"],"balance_after":co["budget"]}
                c.execute(w.audit.insert().values(operation_id=op,actor_id=uid,kind="cycle",payload=w.pack(e),created_at=w.now()))
                entries.append(e)
            paid=sum(e["bank_payment"] for e in entries)
            net=2*delta-paid
            if before+net!=co["budget"] or (cid==5 and ([e["bank_payment"] for e in entries]!=[206,0] or co["debt"]!=0)):
                w.fail("Баланс или кредитный график не сошёлся")
            rows="\n".join(f"{e['period_date']}: доход {fmt(inc)} gc, расход {fmt(exp)} gc"
                     +(f", банку {fmt(e['bank_payment'])} gc" if e["bank_payment"] else "") for e in entries)
            msg=(f"финансовый отчёт: {co['name']}, 17–18 декабря\n\n"
                 f"{rows}\n\nитог периода: {net:+d} gc\nказна: {fmt(before)} → {fmt(co['budget'])} gc"
                 +("\nкредит №2 полностью погашен" if cid==5 else ""))
            player=co["player_id"]
            w.notify(c,player or uid,msg,mirror=False);notices+=1
            if player and player!=uid:
                w.notify(c,uid,"копия отчёта организатору\n"+msg,mirror=False);notices+=1
            report.append({"country_id":cid,"country":co["name"],"before":before,"income":2*inc,"expense":2*exp,
                           "payment":paid,"net":net,"after":co["budget"],"entries":entries})
        if blocked!=[{"country":"Финляндия","country_id":18,"budget":0,"shortfall":700}] or len(report)!=24 or w.row(c,bank.funds,sid)["cash"]!=50090:
            w.fail("Контрольные итоги не сошлись")
        c.execute(w.audit.insert().values(operation_id=batch,actor_id=uid,kind="cycle_batch",
            payload=w.pack({"season_id":sid,"from":"2026-12-16","to":"2026-12-18","days":list(labels),
                            "blocked":blocked,"report":report}),created_at=w.now()))
        return {"period":"17–18.12.2026","countries":len(report),"notices":notices,"blocked":blocked,
                "payments":sum(r["payment"] for r in report),"net":sum(r["net"] for r in report),
                "germany_after":next(r["after"] for r in report if r["country_id"]==5),"germany_debt":0,"bank_reserve":50090}

    if kind=="settle_finland_20261212_16":
        validate_fields(step,{"kind"})
        from uuid import NAMESPACE_URL
        from server import world_bank as bank
        cid=18
        if sid!=1:w.fail("Ожидался первый сезон")
        labels=tuple(f"{i}.12.2026" for i in range(12,17))
        prefix="Суточный расчётный период · "
        batch=str(uuid5(NAMESPACE_URL,f"nyan-world:daily-period:2026-12-11:2026-12-16:{sid}"))
        a=c.execute(select(w.audit).where(w.audit.c.operation_id==batch,w.audit.c.kind=="cycle_batch")).mappings().one()
        prev=json.loads(a["payload"])
        if (prev["season_id"],prev["from"],prev["to"],tuple(prev["days"]))!=(sid,"2026-12-11","2026-12-16",labels):
            w.fail("Период не совпадает с основным расчётом")
        if prev["blocked"]!=[{"country":"Финляндия","budget":50,"shortfall":1700}] or (
                {r["country_id"] for r in prev["report"]}!=set(range(1,26))-{cid}):
            w.fail("Пропуск Финляндии не подтверждён")
        co=dict(c.execute(select(w.countries).where(w.countries.c.id==cid,w.countries.c.season_id==sid)
                .with_for_update()).mappings().one())
        if tuple(co[k] for k in ("name","budget","income","expense","debt"))!=("Финляндия",50,1350,1700,0):
            w.fail("Изменились казна, ставки или долг Финляндии")
        if c.execute(select(bank.loans.c.id).where(bank.loans.c.country_id==cid,bank.loans.c.season_id==sid,
                     bank.loans.c.status.in_(bank.OPEN))).first():
            w.fail("Кредит Финляндии требует отдельной сверки")
        if c.execute(select(w.assets.c.id).where(w.assets.c.country_id==cid,w.assets.c.season_id==sid)).first():
            w.fail("Активы Финляндии требуют отдельной сверки")
        grant=str(uuid5(NAMESPACE_URL,f"nyan-world:admin-grant:2026-12-12:2026-12-16:{sid}:{cid}"))
        grant_reason="Разовая безвозвратная помощь администрации NYAN WORLD · 12–16.12.2026"
        ops=[str(uuid5(NAMESPACE_URL,f"nyan-world:daily-period:{sid}:{d}:{cid}")) for d in labels]
        if c.execute(select(w.ledger.c.id).where(w.ledger.c.season_id==sid,w.ledger.c.country_id==cid,
                     w.ledger.c.reason.in_([grant_reason]+[prefix+d for d in labels]))).first() or (
           c.execute(select(w.audit.c.id).where(w.audit.c.operation_id.in_([grant]+ops))).first()):
            w.fail("Помощь или один из дней уже проведены")
        w.money(c,co,1700,grant_reason,grant,uid)
        c.execute(w.audit.insert().values(operation_id=grant,actor_id=uid,kind="admin_grant",
                  payload=w.pack({"season_id":sid,"country_id":cid,"amount":1700,"repayable":False}),created_at=w.now()))
        entries=[]
        for d,op in zip(labels,ops):
            w.money(c,co,-350,prefix+d,op,uid)
            entry={"country_id":cid,"period_date":d,"reason":prefix+d,"income":1350,"expense":1700,
                   "delta":-350,"bank_payment":0,"balance_after":co["budget"]}
            c.execute(w.audit.insert().values(operation_id=op,actor_id=uid,kind="cycle",
                      payload=w.pack(entry),created_at=w.now()))
            entries.append(entry)
        if [e["balance_after"] for e in entries]!=[1400,1050,700,350,0]:
            w.fail("Баланс Финляндии не сошёлся")
        r={"country_id":cid,"season_id":sid,"period":"12–16.12.2026","aid":1700,"before":50,"income":6750,
           "expense":8500,"after":0,"debt":0,"entries":entries,"original_batch":batch}
        c.execute(w.audit.insert().values(operation_id=str(key),actor_id=uid,kind="cycle_supplement",
                  payload=w.pack(r),created_at=w.now()))
        msg=("финансовый отчёт: финляндия, 12–16 декабря\n\n"
             "доход: +6 750 gc\nрасход: −8 500 gc\nсальдо: −1 750 gc\n"
             "разовая безвозвратная помощь администрации: +1 700 gc\n\n"
             "все пять дней закрыты. остаток казны: 0 gc. долга нет.\n"
             "совет советника: сократите расходы или увеличьте доход. текущий дефицит: 350 gc в сутки.")
        player=co["player_id"]
        w.notify(c,player or uid,msg,mirror=False)
        if player and player!=uid:w.notify(c,uid,"копия отчёта организатору\n"+msg,mirror=False)
        return r | {"notices":2 if player and player!=uid else 1}

    if kind in {"embassy_final_20261211","embassy_final_status_20261211"}:
        validate_fields(step,{"kind"})
        from datetime import datetime,timezone
        from sqlalchemy import func
        from deployment.world_runtime import BOT_READY,users,outbox,telegram
        if not BOT_READY:w.fail("Не подтверждён бот NYAN WORLD")
        deadline=datetime(2026,12,11,18,0,tzinfo=timezone.utc)
        handles=("lwnzbdegu1wpqkdnejehbzm0","bentcigarette","hiaofa")
        prefix="world-final-20261211:"
        body="последнее предупреждение от мирового сообщества. сегодня до 21:00 мск опубликуйте свой игровой пост в посольстве или лично предупредите организатора, если вам нужен рест. сообщения бота не засчитываются. если к 21:00 не будет ни поста, ни предупреждения, ваша страна будет освобождена. срок продлеваться не будет."
        co=w.countries
        current=c.execute(select(func.lower(users.c.username),co.c.name,co.c.player_id)
            .select_from(co.join(users,co.c.player_id==users.c.telegram_id))
            .where(co.c.season_id==sid,co.c.frozen==0,co.c.player_id!=uid,
                   func.lower(users.c.username).in_(handles))).all()
        found={h:(name,player) for h,name,player in current if sum(r[0]==h for r in current)==1}
        if kind=="embassy_final_20261211":
            if datetime.now(timezone.utc)>=deadline:w.fail("Срок истёк; предупреждения не отправлены")
            missing=set(handles)-set(found)
            if missing:
                from concurrent.futures import ThreadPoolExecutor
                roster=c.execute(select(co.c.name,co.c.player_id).where(
                    co.c.season_id==sid,co.c.frozen==0,co.c.player_id>0,co.c.player_id!=uid)).all()
                known={item[1] for item in found.values()}
                def resolve(row):
                    name,player=row
                    try:p=telegram("getChat",{"chat_id":player})
                    except RuntimeError:return None
                    if p.get("type")!="private":return None
                    return (str(p.get("username","")).lower(),name,player)
                with ThreadPoolExecutor(max_workers=8) as pool:
                    for result in pool.map(resolve,[r for r in roster if r[1] not in known]):
                        if result and result[0] in missing:
                            found[result[0]]=(result[1],result[2])
                            missing.remove(result[0])
            for h,(name,player) in found.items():
                if c.execute(select(outbox.c.id).where(outbox.c.source_key==prefix+"player:"+h)).first():continue
                try:profile=telegram("getChat",{"chat_id":player})
                except RuntimeError:
                    # An exact, independently anchored roster identity can be attempted even if Bot API cannot inspect the chat.
                    if h!="lwnzbdegu1wpqkdnejehbzm0" or player!=8213410259:continue
                else:
                    if profile.get("type")!="private" or str(profile.get("username","")).lower()!=h:continue
                if datetime.now(timezone.utc)>=deadline:break
                for audience,recipient,message in (
                    ("player",player,body),("owner",uid,f"Копия предупреждения для @{h} ({name})\n\n"+body)):
                    source=prefix+audience+":"+h
                    if not c.execute(select(outbox.c.id).where(outbox.c.source_key==source)).first():
                        c.execute(outbox.insert().values(source_key=source,chat_id=recipient,body=message,
                                  state="pending",attempts=0,created_at=w.now()))
        states=dict(c.execute(select(outbox.c.source_key,outbox.c.state)
                    .where(outbox.c.source_key.startswith(prefix))).all())
        return {"recipients":[{"handle":h,"country":found[h][0] if h in found else None,
                    "warning":states.get(prefix+"player:"+h,"not_queued"),
                    "copy":states.get(prefix+"owner:"+h,"not_queued")} for h in handles]}
    if kind=="inspect_period_20261211":
        validate_fields(step,{"kind"})
        from datetime import datetime,timezone
        from server import world_bank as bank
        since=datetime(2026,12,7,16,38,tzinfo=timezone.utc)
        kinds=("cycle","cycle_batch","period_batch","apply","review","country","asset_save","reverse","npc_sanctions_target")
        for a in c.execute(select(w.audit).where(w.audit.c.created_at>=since,
                      w.audit.c.kind.in_(kinds)).order_by(w.audit.c.id)).mappings():
            d=json.loads(a["payload"])
            fields={"cycle":("country_id","period_date","income","expense","reason"),
                    "cycle_batch":("from","to","days","season_id"),"period_batch":("from","to","days","season_id"),
                    "apply":("id",),"review":("id","status","effects"),"country":("id","season_id","income","expense","debt")}
            req=None
            if a["kind"] in {"review","apply"} and d.get("id"):
                req=c.execute(select(w.requests.c.country_id,w.requests.c.season_id)
                              .where(w.requests.c.id==d["id"])).first()
            log({"new_period_audit":{"id":a["id"],"kind":a["kind"],"at":str(a["created_at"]),
                     "data":{k:d[k] for k in fields.get(a["kind"],()) if k in d},
                     "country":req[0] if req else None,"season":req[1] if req else None}})
        for r in c.execute(select(w.countries).where(w.countries.c.season_id==sid)).mappings():
            log({"new_period_country":country_public(r)})
        assets=c.execute(select(w.assets.c.id).where(w.assets.c.season_id==sid)).all()
        loans=c.execute(select(bank.loans.c.id).where(bank.loans.c.season_id==sid,bank.loans.c.status.in_(bank.OPEN))).all()
        return {"season":sid,"assets":len(assets),"open_loans":len(loans)}
    if kind=="settle_20261212_16":
        validate_fields(step,{"kind"})
        return settle_20261212_16(c,sid,uid,key)
    if kind=="settle_20261208_11":
        validate_fields(step,{"kind"})
        from deployment.world_dec11 import settle
        return settle(c,sid,uid,key)
    if kind=="alliance_smoke":
        validate_fields(step,{"kind"})
        from deployment import world_alliances_check
        return world_alliances_check.run()
    if kind=="review_snapshot":
        validate_fields(step,{"kind"})
        from server import world_bank as bank
        cs=[dict(x) for x in c.execute(select(w.countries).where(w.countries.c.season_id==sid).order_by(w.countries.c.id)).mappings()]
        for co in cs:log({"review_country":country_public(co)|{"occupied":bool(co["player_id"]),"owner_country":co["player_id"]==uid}})
        for r in c.execute(select(w.requests).where(w.requests.c.season_id==sid,w.requests.c.status.in_(("submitted","needs_revision","approved","in_progress"))).order_by(w.requests.c.id)).mappings():
            log({"review_request":{k:r[k] for k in ("id","country_id","title","body","kind","status","revision","comment","effects")}})
        for r in c.execute(select(bank.loans).where(bank.loans.c.season_id==sid,bank.loans.c.status.in_(("submitted","active","overdue")))).mappings():
            log({"review_loan":{k:r[k] for k in ("id","country_id","product","principal","outstanding","rate","term","status","purpose","comment")}})
        fund=c.execute(select(bank.funds).where(bank.funds.c.id==sid)).mappings().first()
        log({"review_complete":True,"reserve":fund["cash"] if fund else None})
        return {"inspected":True}
    if kind=="bank_review_checked":
        validate_fields(step,{"kind","id","country","principal","product","term","purpose","approve","comment"})
        from server import world_bank as bank
        l=w.row(c,bank.loans,w.integer(step.get("id"),"кредит",1))
        co=w.row(c,w.countries,l["country_id"])
        if l["season_id"]!=sid or co["name"]!=step.get("country") or l["status"]!="submitted" or any(l[k]!=step.get(k) for k in ("principal","product","term","purpose")):w.fail("Кредитная заявка изменилась",409)
        audit_action(c,uid,key,"bank_review",{k:step[k] for k in ("id","approve","comment")})
        return {"loan_id":l["id"],"status":w.row(c,bank.loans,l["id"])["status"],"country":country_public(w.row(c,w.countries,co["id"]))}
    if kind=="positive_event_two_20261204":
        validate_fields(step,{"kind"})
        eligible=[dict(r) for r in c.execute(select(w.countries).where(w.countries.c.season_id==sid,w.countries.c.player_id.is_not(None),w.countries.c.player_id!=uid,w.countries.c.frozen==0,~w.countries.c.name.in_(("Эстония","Италия","Финляндия","США"))).order_by(w.countries.c.id)).mappings()]
        if len(eligible)<2:w.fail("Недостаточно занятых стран")
        previous=c.execute(select(w.audit.c.id).where(w.audit.c.kind=="positive_event_two_20261204")).first()
        if previous:w.fail("Эта серия событий уже проведена",409)
        # Deterministic random ordering from a single command key; no replacement.
        chosen=sorted(eligible,key=lambda co:hashlib.sha256(key.bytes+str(co["id"]).encode()).digest())[:2]
        scenarios=[
            ("Рост спроса на отечественную продукцию","Предприятия получили дополнительный спрос на внутреннем рынке. Рост продаж и налоговых поступлений принёс государству внеплановый доход."),
            ("Успешное развитие малого бизнеса","Новые предприятия начали работу раньше ожидаемого срока. Рост деловой активности и дополнительных налоговых поступлений укрепил экономику.")
        ]
        results=[]
        for index,(co,(title,description)) in enumerate(zip(chosen,scenarios)):
            event_key=uuid5(key,str(co["id"]))
            bonus=700
            before=co["budget"]
            old=json.loads(co["indicators"])
            updated=delta_indicators(co,{"экономика":2})
            w.money(c,co,bonus,"Положительное событие: "+title,str(event_key),uid)
            c.execute(w.countries.update().where(w.countries.c.id==co["id"]).values(indicators=w.pack({**old,**updated})))
            metric=next(iter(updated))
            change=updated[metric]-old[metric]
            body=(f"🎉 ПОЛОЖИТЕЛЬНОЕ СОБЫТИЕ | NYAN WORLD\nСтрана: {co['name']}\n\n"
                  f"{title}\n{description}\n\n"
                  f"Бонус: +{bonus} GC\nЭкономика: +{change} п.\nКазна: {before} → {co['budget']} GC\n\n"
                  "Событие выбрано случайным образом.\nС уважением, администрация NYAN WORLD.")
            w.notify(c,co["player_id"],body,mirror=False)
            w.notify(c,uid,"Копия организатору\n"+body,mirror=False)
            result={"country":co["name"],"title":title,"bonus":bonus,"before":before,"after":co["budget"],"economy_before":old[metric],"economy_after":updated[metric]}
            c.execute(w.audit.insert().values(operation_id=str(event_key),actor_id=uid,kind="positive_event",payload=w.pack(result),created_at=w.now()))
            results.append(result)
        c.execute(w.audit.insert().values(operation_id=str(key),actor_id=uid,kind="positive_event_two_20261204",payload=w.pack({"season_id":sid,"eligible":len(eligible),"events":results}),created_at=w.now()))
        return {"eligible":len(eligible),"events":results,"total_bonus":1400,"notices":4}
    if kind=="positive_event_three_20261204":
        validate_fields(step,{"kind"})
        eligible=[dict(r) for r in c.execute(select(w.countries).where(w.countries.c.season_id==sid,w.countries.c.player_id.is_not(None),w.countries.c.player_id!=uid,w.countries.c.frozen==0,w.countries.c.name!="Эстония").order_by(w.countries.c.id)).mappings()]
        if len(eligible)<3:w.fail("Недостаточно занятых стран")
        previous=c.execute(select(w.audit.c.id).where(w.audit.c.kind=="positive_event_three_20261204")).first()
        if previous:w.fail("Эта серия событий уже проведена",409)
        # Deterministic random ordering from a single command key; no replacement.
        chosen=sorted(eligible,key=lambda co:hashlib.sha256(key.bytes+str(co["id"]).encode()).digest())[:3]
        scenarios=[
            ("Рост туристических доходов","Неожиданный рост туристического потока увеличил выручку гостиниц, транспорта и местных предприятий. Дополнительные налоговые поступления пополнили государственную казну."),
            ("Успешная модернизация предприятий","Предприятия завершили модернизацию раньше намеченного срока. Снижение производственных издержек и рост выпуска принесли дополнительную прибыль и налоговые поступления."),
            ("Успешная торговая ярмарка","Международная торговая ярмарка привлекла новых покупателей и инвесторов. Заключённые коммерческие сделки увеличили поступления в государственный бюджет.")
        ]
        results=[]
        for index,(co,(title,description)) in enumerate(zip(chosen,scenarios)):
            event_key=uuid5(key,str(co["id"]))
            bonus=700
            before=co["budget"]
            old=json.loads(co["indicators"])
            updated=delta_indicators(co,{"экономика":2})
            w.money(c,co,bonus,"Положительное событие: "+title,str(event_key),uid)
            c.execute(w.countries.update().where(w.countries.c.id==co["id"]).values(indicators=w.pack({**old,**updated})))
            metric=next(iter(updated))
            change=updated[metric]-old[metric]
            body=(f"🎉 ПОЛОЖИТЕЛЬНОЕ СОБЫТИЕ | NYAN WORLD\nСтрана: {co['name']}\n\n"
                  f"{title}\n{description}\n\n"
                  f"Бонус: +{bonus} GC\nЭкономика: +{change} п.\nКазна: {before} → {co['budget']} GC\n\n"
                  "Событие выбрано случайным образом.\nС уважением, администрация NYAN WORLD.")
            w.notify(c,co["player_id"],body,mirror=False)
            w.notify(c,uid,"Копия организатору\n"+body,mirror=False)
            result={"country":co["name"],"title":title,"bonus":bonus,"before":before,"after":co["budget"],"economy_before":old[metric],"economy_after":updated[metric]}
            c.execute(w.audit.insert().values(operation_id=str(event_key),actor_id=uid,kind="positive_event",payload=w.pack(result),created_at=w.now()))
            results.append(result)
        c.execute(w.audit.insert().values(operation_id=str(key),actor_id=uid,kind="positive_event_three_20261204",payload=w.pack({"season_id":sid,"eligible":len(eligible),"events":results}),created_at=w.now()))
        return {"eligible":len(eligible),"events":results,"total_bonus":2100,"notices":6}
    if kind=="positive_event_20261204":
        validate_fields(step,{"kind"})
        from sqlalchemy import Table, MetaData
        # Select uniformly from live, assigned, non-frozen countries, excluding the organizer's own country.
        eligible=[dict(r) for r in c.execute(select(w.countries).where(w.countries.c.season_id==sid,w.countries.c.player_id.is_not(None),w.countries.c.player_id!=uid,w.countries.c.frozen==0).order_by(w.countries.c.id)).mappings()]
        if not eligible:w.fail("Нет доступных занятых стран")
        # A persisted command UUID determines the draw; retry cannot reroll.
        co=eligible[int.from_bytes(hashlib.sha256(key.bytes+b"positive-event").digest(),"big")%len(eligible)]
        bonus=700
        before=co["budget"]
        old=json.loads(co["indicators"])
        updated=delta_indicators(co,{"экономика":2})
        w.money(c,co,bonus,"Положительное событие: дополнительная экспортная выручка",str(key),uid)
        c.execute(w.countries.update().where(w.countries.c.id==co["id"]).values(indicators=w.pack({**old,**updated})))
        change=next(iter(updated.values()))-next(old[k] for k in updated)
        body=(f"🎉 ПОЛОЖИТЕЛЬНОЕ СОБЫТИЕ | NYAN WORLD\nСтрана: {co['name']}\n\n"
              "Отечественные предприятия получили неожиданный крупный заказ от иностранных покупателей. Рост экспортной выручки обеспечил дополнительные налоговые поступления в государственный бюджет.\n\n"
              f"Бонус: +{bonus} GC\nЭкономика: +{change} п.\nКазна: {before} → {co['budget']} GC\n\n"
              "Событие выбрано случайным образом.\nС уважением, администрация NYAN WORLD.")
        w.notify(c,co["player_id"],body,mirror=False)
        w.notify(c,uid,"Копия организатору\n"+body,mirror=False)
        result={"country":co["name"],"eligible":len(eligible),"bonus":bonus,"before":before,"after":co["budget"],"economy_before":next(old[k] for k in updated),"economy_after":next(iter(updated.values()))}
        c.execute(w.audit.insert().values(operation_id=str(key),actor_id=uid,kind="positive_event",payload=w.pack(result),created_at=w.now()))
        return {"event":result}
    if kind=="daily_settle_20261205_07":
        validate_fields(step,{"kind"})
        from uuid import NAMESPACE_URL
        from deployment.world_periods import NAMES,ADVICE
        from server import world_bank as bank
        days=("05.12.2026","06.12.2026","07.12.2026")
        period="Расчётный период 04.12.2026 — 07.12.2026"
        prefix="Суточный расчётный период · "
        batch=str(uuid5(NAMESPACE_URL,f"nyan-world:daily-period:2026-12-04:2026-12-07:{sid}"))
        if sid!=1 or c.execute(select(w.audit.c.id).where(w.audit.c.operation_id==batch)).first():w.fail("Неверный сезон или повторный расчёт")
        cs=[dict(x) for x in c.execute(select(w.countries).where(w.countries.c.season_id==sid).order_by(w.countries.c.id).with_for_update()).mappings()]
        if {r["id"]:r["name"] for r in cs}!=dict(enumerate(NAMES,1)):w.fail("Состав стран изменился")
        prior=c.execute(select(w.ledger).where(w.ledger.c.season_id==sid,w.ledger.c.reason==prefix+"04.12.2026")).mappings().all()
        if len(prior)!=len(cs) or {r["country_id"] for r in prior}!={r["id"] for r in cs}:w.fail("Расчёт 4 декабря не подтверждён для всех стран")
        old={r["country_id"]:r for r in prior}
        for r in prior:
            if r["reversal_of"] is not None or c.execute(select(w.ledger.c.id).where(w.ledger.c.reversal_of==r["id"])).first():w.fail("Предыдущий расчёт исправлен")
        cutoff=max(r["created_at"] for r in prior)
        for a in c.execute(select(w.audit).where(w.audit.c.kind.in_(("cycle","cycle_batch","period_batch")),w.audit.c.created_at>=cutoff)).mappings():
            d=json.loads(a["payload"])
            if a["kind"]=="cycle" and d.get("period_date")=="04.12.2026":continue
            if a["kind"]=="cycle_batch" and d.get("days")==["04.12.2026"]:continue
            w.fail("Обнаружен другой расчёт после 4 декабря")
        if c.execute(select(w.ledger.c.id).where(w.ledger.c.season_id==sid,w.ledger.c.reason.in_([prefix+d for d in days]))).first():w.fail("Повторный расчёт")
        if c.execute(select(w.assets.c.id).where(w.assets.c.season_id==sid)).first():w.fail("Нужна отдельная историческая сверка активов")
        if c.execute(select(bank.loans.c.id).where(bank.loans.c.season_id==sid,bank.loans.c.status.in_(bank.OPEN))).first():w.fail("Нужна отдельная историческая сверка кредитов")
        # Historical day-end rates verified from the 4 Dec report and subsequent committed decisions.
        base={1:(2700,1750),2:(2400,2250),3:(2300,2775),4:(1950,1450),5:(2050,1600),6:(1800,1450),7:(1500,1150),8:(1100,950),9:(1250,1200),10:(1100,850),11:(1400,1050),12:(2150,1650),13:(1800,1450),14:(800,650),15:(1300,1000),16:(1500,1200),17:(1000,800),18:(1550,1550),19:(2050,1950),20:(1700,1350),21:(850,650),22:(1350,1150),23:(950,750),24:(2050,1700),25:(1000,800)}
        d5=base|{4:(2150,1550),9:(1200,1250),18:(1350,1650),19:(2250,2025)}
        d6=d5|{12:(2300,1700),18:(1050,2100)}
        d7=d6|{4:(2450,1750),18:(1250,1850),19:(2400,2100)}
        rates=(d5,d6,d7)
        for co in cs:
            cid=co["id"]
            if (co["income"],co["expense"])!=d7[cid]:w.fail("Изменились ставки: "+co["name"])
            balance=co["budget"]
            for table in rates:
                inc,exp=table[cid];balance+=inc-exp
                if balance<0:w.fail("Недостаточно средств: "+co["name"])
        report=[];notices=0
        fmt=lambda v:format(v,",d").replace(","," ")
        signed=lambda v:format(v,"+,d").replace(","," ")
        for co in cs:
            cid=co["id"];before=co["budget"];opening=old[cid]["balance_after"]
            entries=[];total_income=total_expense=total_payment=0
            for day,table in zip(days,rates):
                inc,exp=table[cid]
                op=str(uuid5(NAMESPACE_URL,f"nyan-world:daily-period:{sid}:{day}:{cid}"))
                if c.execute(select(w.audit.c.id).where(w.audit.c.operation_id==op)).first():w.fail("Повторный расчёт")
                ai,ae,events=w.asset_cycle(c,co,op)
                inc+=ai;exp+=ae;delta=inc-exp
                w.money(c,co,delta,prefix+day,op,uid)
                pre_bank=co["budget"];bank.cycle(c,co,op,uid);payment=pre_bank-co["budget"]
                c.execute(w.audit.insert().values(operation_id=op,actor_id=uid,kind="cycle",payload=w.pack({"country_id":cid,"reason":prefix+day,"income":inc,"expense":exp,"delta":delta,"bank_payment":payment,"period_date":day}),created_at=w.now()))
                entries.append({"date":day,"income":inc,"expense":exp,"delta":delta,"bank_payment":payment,"balance_after":co["budget"]})
                total_income+=inc;total_expense+=exp;total_payment+=payment
            saldo=total_income-total_expense;net=saldo-total_payment
            current=co["income"]-co["expense"]
            advice=ADVICE[cid-1]
            if current<0:advice=f"Сократите постоянные расходы и нарастите доход: текущий дефицит {abs(current)} GC за сутки. Сохраняйте резерв."
            elif co["budget"]<2*co["expense"]:advice="Сохраните резерв на обязательные расходы и отложите крупные инвестиции."
            if cid==18:advice="Сначала завершите восстановление электроснабжения и дорог. Текущий дефицит 600 GC за сутки; необходима экономия или международная помощь."
            if co["debt"]:advice+=" Учитывайте график банковских платежей."
            daily="\n".join(f"{e['date']}: доход +{fmt(e['income'])}, расход −{fmt(e['expense'])}, сальдо {signed(e['delta'])} GC" for e in entries)
            msg=(f"ФИНАНСОВЫЙ ОТЧЁТ\n{period}\nСтрана: {co['name']}\n\n"
                 f"Доход за 3 суток: +{fmt(total_income)} GC\nРасход за 3 суток: −{fmt(total_expense)} GC\n"
                 f"Операционное сальдо: {signed(saldo)} GC\nБанковские платежи: −{fmt(total_payment)} GC\nИтог периода: {signed(net)} GC\n\n"
                 f"По дням:\n{daily}\n\n"
                 f"Казна после прошлого расчёта: {fmt(opening)} GC\nПрочие операции до начисления: {signed(before-opening)} GC\n"
                 f"Казна до начисления: {fmt(before)} GC\nТекущая казна: {fmt(co['budget'])} GC\n"
                 f"Текущий доход/расход за сутки: {fmt(co['income'])} / {fmt(co['expense'])} GC\nГосударственный долг: {fmt(co['debt'])} GC\n\n"
                 f"Совет советника: {advice}\n\nСтавки за каждый день учтены отдельно. Разовые операции не повторялись.\n\nС уважением, администрация NYAN WORLD.")
            player=co["player_id"]
            w.notify(c,player or uid,msg,mirror=False);notices+=1
            if player and player!=uid:
                w.notify(c,uid,"Копия отчёта организатору\n"+msg,mirror=False);notices+=1
            report.append({"country_id":cid,"country":co["name"],"opening":opening,"before":before,"income":total_income,"expense":total_expense,"delta":saldo,"bank_payment":total_payment,"net":net,"after":co["budget"],"debt":co["debt"],"entries":entries,"advice":advice})
        c.execute(w.audit.insert().values(operation_id=batch,actor_id=uid,kind="cycle_batch",payload=w.pack({"season_id":sid,"from":"2026-12-04","to":"2026-12-07","days":list(days),"report":report}),created_at=w.now()))
        return {"period":period,"countries":len(report),"notices":notices,"report":[{k:v for k,v in x.items() if k not in ("entries","advice")} for x in report],"total_income":sum(x["income"] for x in report),"total_expense":sum(x["expense"] for x in report),"total_before":sum(x["before"] for x in report),"total_after":sum(x["after"] for x in report)}
    if kind=="daily_settle_20261204":
        validate_fields(step,{"kind"})
        from deployment import world_daily
        return world_daily.settle(c,sid,uid,key)
    if kind=="universal_grant_20261206":
        validate_fields(step,{"kind"})
        from server import world_bank as bank
        campaign=UUID("dfa91bfa-8968-4cb0-9cfc-1b0567bd2e7a")
        campaign_key=str(uuid5(campaign,str(sid)))
        prior=c.execute(select(w.audit.c.id).where(w.audit.c.operation_id==campaign_key)).first()
        if prior:w.fail("Грант за 06.12.2026 уже начислен в этом сезоне",409)
        eligible=[dict(r) for r in c.execute(select(w.countries).where(w.countries.c.season_id==sid,w.countries.c.player_id.is_not(None),w.countries.c.frozen==0).order_by(w.countries.c.id)).mappings()]
        if not eligible:w.fail("Нет доступных занятых стран")
        amount=3000
        reserve=c.execute(select(bank.funds.c.cash).where(bank.funds.c.id==sid)).scalar_one()
        results=[]
        for co in eligible:
            before=co["budget"]
            w.money(c,co,amount,"Государственный грант администрации NYAN WORLD | 06.12.2026",str(uuid5(campaign,str(sid)+":"+str(co["id"]))),uid)
            body=(f"ГОСУДАРСТВЕННЫЙ ГРАНТ | NYAN WORLD\n\n"
                  f"Государство: {co['name']}\n"
                  f"В рамках программы поддержки государств вам выделен безвозмездный грант в размере {amount} GC.\n\n"
                  f"Казна: {before} → {co['budget']} GC.\n\n"
                  "Используйте средства для развития государства, реализации проектов и укрепления экономики. Возврат средств не требуется.\n\n"
                  "С уважением, администрация NYAN WORLD.")
            w.notify(c,co["player_id"],body,mirror=False)
            results.append({"country":co["name"],"before":before,"after":co["budget"]})
        summary=f"ГОСУДАРСТВЕННЫЙ ГРАНТ | NYAN WORLD\nСводка организатору\n\nГосударств: {len(results)}\nОбщая сумма: {amount*len(results)} GC\n\n"+"\n".join(f"{r['country']}: {r['before']} → {r['after']} GC" for r in results)
        w.notify(c,uid,summary,mirror=False)
        out={"campaign":"universal_grant_20261206","countries":results,"count":len(results),"amount":amount,"total":amount*len(results),"bank_reserve":reserve,"notices":len(results)+1}
        c.execute(w.audit.insert().values(operation_id=campaign_key,actor_id=uid,kind="universal_grant",payload=w.pack(out),created_at=w.now()))
        return out
    if kind=="shop_world_promo_20261206":
        validate_fields(step,{"kind"})
        from deployment.world_runtime import telegram
        from sqlalchemy import Table, MetaData
        me=telegram("getMe",{})
        if me.get("username","").lower()!="nyanworld_bot":w.fail("Неверный бот")
        if not me.get("has_main_web_app"):w.fail("У @NyanWorld_bot не настроен Main Mini App в BotFather. Пост не отправлен.")
        chat=telegram("getChat",{"chat_id":"@NyanShoping"})
        if chat.get("type")!="channel" or chat.get("username","").lower()!="nyanshoping":w.fail("Не подтверждён канал Нян Шопа")
        member=telegram("getChatMember",{"chat_id":chat["id"],"user_id":me["id"]})
        if member.get("status")!="creator" and not (member.get("status")=="administrator" and member.get("can_post_messages")):w.fail("Бот не имеет права публиковать в канале")
        out=Table("telegram_relay_outbox",MetaData(),autoload_with=c)
        source="world-channel:shop-promo-20261206"
        prior=c.execute(select(out.c.state).where(out.c.source_key==source)).scalar_one_or_none()
        if prior:return {"channel":"@NyanShoping","state":prior,"already_queued":True}
        url="https://t.me/NyanWorld_bot?startapp"
        body="няник решил немного поиграть в мировую политику, а теперь приглашает и тебя!\n\nвыбирай государство, развивай экономику, заводи союзников, участвуй в переговорах и стань влиятельным мировым лидером. всё это прямо в telegram и совершенно бесплатно!"
        rich="NYAN_TG_RICH_V1:"+w.pack({"text":body,"buttons":[{"text":"🌐 стать главой государства","url":url}]})
        c.execute(out.insert().values(source_key=source,chat_id=chat["id"],body=rich,state="pending",attempts=0,created_at=w.now()))
        return {"channel":"@NyanShoping","state":"pending","mini_app":url,"main_app_confirmed":True}
    if kind=="broadcast_inactivity_20261206":
        validate_fields(step,{"kind","body"})
        from sqlalchemy import Table, MetaData, func
        body=w.string(step.get("body"),"текст рассылки",1600)
        if body!="ВНИМАНИЕ! ОБЯЗАТЕЛЬНОЕ ПРЕДУПРЕЖДЕНИЕ | NYAN WORLD\n\nНапоминаем: отсутствие активности в течение 72 часов без предварительного предупреждения администрации является основанием для исключения из NYAN WORLD и освобождения занимаемого государства.\n\nЕсли вы не можете участвовать в игре, заранее уведомите администрацию. Игнорирование данного требования недопустимо.\n\nС уважением, администрация NYAN WORLD.":w.fail("Текст не соответствует предупреждению")
        out=Table("telegram_relay_outbox",MetaData(),autoload_with=c)
        recipients={uid}
        for column in (core.User.telegram_id,w.countries.c.player_id,w.requests.c.author_id,w.notices.c.user_id,out.c.chat_id):
            recipients.update(int(v) for v in c.execute(select(column).distinct()).scalars() if v is not None and int(v)>0)
        prefix="world-broadcast:inactivity-20261206:"
        queued=0
        for copy in (1,2):
            for recipient in sorted(recipients):
                source=prefix+str(copy)+":"+str(recipient)
                if c.execute(select(out.c.id).where(out.c.source_key==source)).first():continue
                c.execute(out.insert().values(source_key=source,chat_id=recipient,body=body,state="pending",attempts=0,created_at=w.now()))
                w.notify(c,recipient,body,telegram=False,mirror=False)
                queued+=1
        counts=dict(c.execute(select(out.c.state,func.count()).where(out.c.source_key.startswith(prefix)).group_by(out.c.state)).all())
        return {"campaign":"inactivity-20261206","recipients":len(recipients),"copies":2,"newly_queued":queued,"states":counts}
    if kind=="broadcast_inactivity_20261207":
        validate_fields(step,{"kind","body"})
        from sqlalchemy import Table, MetaData, func
        body=w.string(step.get("body"),"текст рассылки",1600)
        if body!="ВНИМАНИЕ! СТРОГОЕ ПРЕДУПРЕЖДЕНИЕ ОБ АКТИВНОСТИ | NYAN WORLD\n\n72 ЧАСА БЕЗ АКТИВНОСТИ — ОСНОВАНИЕ ДЛЯ ИСКЛЮЧЕНИЯ ИЗ ИГРЫ И ОСВОБОЖДЕНИЯ ВАШЕГО ГОСУДАРСТВА.\n\nОтсутствие активности в течение 72 часов без предварительного предупреждения администрации недопустимо. Если вы не можете участвовать в игре, заранее сообщите об этом администрации.\n\nОтнеситесь к данному предупреждению максимально серьёзно. Игнорирование установленного правила может привести к исключению из NYAN WORLD.\n\nАдминистрация NYAN WORLD.":w.fail("Текст не соответствует предупреждению")
        out=Table("telegram_relay_outbox",MetaData(),autoload_with=c)
        recipients={uid}
        for column in (core.User.telegram_id,w.countries.c.player_id,w.requests.c.author_id,w.notices.c.user_id,out.c.chat_id):
            recipients.update(int(v) for v in c.execute(select(column).distinct()).scalars() if v is not None and int(v)>0)
        prefix="world-broadcast:inactivity-20261207:"
        queued=0
        for copy in (1,2,3):
            for recipient in sorted(recipients):
                source=prefix+str(copy)+":"+str(recipient)
                if c.execute(select(out.c.id).where(out.c.source_key==source)).first():continue
                c.execute(out.insert().values(source_key=source,chat_id=recipient,body=body,state="pending",attempts=0,created_at=w.now()))
                w.notify(c,recipient,body,telegram=False,mirror=False)
                queued+=1
        counts=dict(c.execute(select(out.c.state,func.count()).where(out.c.source_key.startswith(prefix)).group_by(out.c.state)).all())
        return {"campaign":"inactivity-20261207","recipients":len(recipients),"copies":3,"newly_queued":queued,"states":counts}
    if kind=="broadcast_delegation_20261208":
        validate_fields(step,{"kind"})
        from sqlalchemy import Table, MetaData, func
        from deployment.world_runtime import BOT_READY
        if not BOT_READY:w.fail("Не подтверждён @NyanWorld_bot")
        body="📢 НАПОМИНАНИЕ: 72 ЧАСА БЕЗ АКТИВНОСТИ\n\nмеждународное сообщество уже начало подозревать, что ваша делегация ушла на обед три дня назад. напоминаем: после 72 часов без игрового хода страну могут освободить. пора вернуться к делам."
        out=Table("telegram_relay_outbox",MetaData(),autoload_with=c)
        prefix="world-broadcast:delegation-20261208:"
        players=c.execute(select(w.countries.c.player_id).where(
            w.countries.c.season_id==sid,w.countries.c.frozen==0,
            w.countries.c.player_id>0).distinct()).scalars()
        recipients=sorted(set(players))
        existing=set(c.execute(select(out.c.source_key).where(out.c.source_key.startswith(prefix))).scalars())
        pending=[dict(source_key=prefix+str(player),chat_id=player,body=body,state="pending",
                      attempts=0,created_at=w.now()) for player in recipients
                 if prefix+str(player) not in existing]
        if pending:c.execute(out.insert(),pending)
        states=dict(c.execute(select(out.c.state,func.count()).where(
            out.c.source_key.startswith(prefix)).group_by(out.c.state)).all())
        return {"campaign":"delegation-20261208","recipients":len(recipients),
                "newly_queued":len(pending),"states":states}
    if kind=="broadcast_advisor_guide_20261209":
        validate_fields(step,{"kind"})
        from sqlalchemy import Table, MetaData, func
        from deployment.world_runtime import BOT_READY
        if not BOT_READY:w.fail("Не подтверждён @NyanWorld_bot")
        body="📋 СОВЕТНИК NYAN WORLD\n\nНе знаете, какое решение подать? Начните с одного дела: отремонтируйте участок дороги, обновите школьные кабинеты или установите резервный генератор.\n\nВ кабинете нажмите «Первое решение» или «Подать действие» и выберите «Государственное решение». Напишите, что хотите сделать, зачем, сколько выделяете из казны и какой результат ждете.\n\nПример: «Резервный генератор для больницы». Выделяем 500 GC на покупку и установку генератора, чтобы больница могла работать при отключении света."
        out=Table("telegram_relay_outbox",MetaData(),autoload_with=c)
        prefix="world-broadcast:advisor-guide-20261209:"
        players=c.execute(select(w.countries.c.player_id).where(
            w.countries.c.season_id==sid,w.countries.c.frozen==0,
            w.countries.c.player_id>0).distinct()).scalars()
        recipients=sorted(set(players))
        existing=set(c.execute(select(out.c.source_key).where(out.c.source_key.startswith(prefix))).scalars())
        pending=[dict(source_key=prefix+str(player),chat_id=player,body=body,state="pending",
                      attempts=0,created_at=w.now()) for player in recipients
                 if prefix+str(player) not in existing]
        if pending:c.execute(out.insert(),pending)
        states=dict(c.execute(select(out.c.state,func.count()).where(
            out.c.source_key.startswith(prefix)).group_by(out.c.state)).all())
        return {"campaign":"advisor-guide-20261209","recipients":len(recipients),
                "newly_queued":len(pending),"states":states}
    if kind=="broadcast_embassy_warning_20261209":
        validate_fields(step,{"kind"})
        from sqlalchemy import Table, MetaData, func
        from deployment.world_runtime import BOT_READY
        if not BOT_READY:w.fail("Не подтверждён @NyanWorld_bot")
        warning="⚠️ ПОСЛЕДНЕЕ ПРЕДУПРЕЖДЕНИЕ\n\nмировое сообщество дает вам последние 24 часа с момента этого сообщения, чтобы опубликовать пост в посольстве своей страны. подойдет короткое заявление, новость или план действий. сообщения бота о случайных событиях не считаются публикациями главы.\n\nесли за сутки от вас не появится ни одной публикации, ваше место главы может быть освобождено. дополнительного предупреждения не будет."
        rest="мировое сообщество видит ваше сообщение о ресте. предупреждение о публикации в течение суток на вас не распространяется. пока вы на ресте, ничего публиковать не нужно."
        names=["Бельгия","Германия","Казахстан","Украина","Эстония","Израиль","Италия","Северная Корея","Нидерланды","Китай","Польша","Россия","Финляндия","Япония","США","Франция"]
        out=Table("telegram_relay_outbox",MetaData(),autoload_with=c)
        prefix="world-broadcast:embassy-warning-20261209:"
        co=w.countries
        current=c.execute(select(co.c.name,co.c.player_id).where(
            co.c.season_id==sid,co.c.frozen==0,co.c.player_id>0,
            co.c.name.in_(names)).order_by(co.c.name)).all()
        existing=set(c.execute(select(out.c.source_key).where(out.c.source_key.startswith(prefix))).scalars())
        pending=[]
        for country,player in current:
            is_rest=country=="Северная Корея"
            source=prefix+("rest:" if is_rest else "warning:")+str(player)
            if source not in existing:
                pending.append(dict(source_key=source,chat_id=player,body=rest if is_rest else warning,
                                    state="pending",attempts=0,created_at=w.now()))
        if pending:c.execute(out.insert(),pending)
        return {"campaign":"embassy-warning-20261209","countries":[name for name,_ in current],
                "skipped":sorted(set(names)-{name for name,_ in current}),"newly_queued":len(pending)}
    if kind=="broadcast_delegation_status_20261208":
        validate_fields(step,{"kind"})
        from sqlalchemy import Table, MetaData, func
        out=Table("telegram_relay_outbox",MetaData(),autoload_with=c)
        states=dict(c.execute(select(out.c.state,func.count()).where(
            out.c.source_key.startswith("world-broadcast:delegation-20261208:")).group_by(out.c.state)).all())
        return {"campaign":"delegation-20261208","states":states}
    if kind=="broadcast_bank_launch":
        validate_fields(step,{"kind","body"})
        from sqlalchemy import Table, MetaData, func
        from sqlalchemy.dialects.postgresql import insert
        body=w.string(step.get("body"),"текст рассылки",1600)
        expected="🏦 в NYAN WORLD открылся международный банк! теперь государства могут оформлять кредиты до 10 000 GC, финансировать крупные проекты и восстанавливать экономику. стартовый капитал банка составляет 50 000 GC. новый раздел уже доступен в мини-приложении."
        if body!=expected:w.fail("Текст не соответствует утверждённому")
        out=Table("telegram_relay_outbox",MetaData(),autoload_with=c)
        recipients={uid}
        for column in (core.User.telegram_id,w.countries.c.player_id,w.requests.c.author_id,w.notices.c.user_id,out.c.chat_id):
            recipients.update(int(v) for v in c.execute(select(column).distinct()).scalars() if v is not None and int(v)>0)
        prefix="world-broadcast:bank-launch-20261203:"
        queued=0
        for recipient in sorted(recipients):
            source=prefix+str(recipient)
            if c.execute(select(out.c.id).where(out.c.source_key==source)).first():continue
            c.execute(out.insert().values(source_key=source,chat_id=recipient,body=body,state="pending",attempts=0,created_at=w.now()))
            w.notify(c,recipient,body,telegram=False,mirror=False)
            queued+=1
        counts=dict(c.execute(select(out.c.state,func.count()).where(out.c.source_key.startswith(prefix)).group_by(out.c.state)).all())
        return {"campaign":"bank-launch-20261203","recipients":len(recipients),"newly_queued":queued,"states":counts}
    if kind=="period_delivery_status":
        validate_fields(step,{"kind"})
        from sqlalchemy import Table, MetaData
        out=Table("telegram_relay_outbox",MetaData(),autoload_with=c)
        rows=c.execute(select(out).where(out.c.body.contains("Расчётный период 30.11.2026 — 03.12.2026"),out.c.body.contains("ФИНАНСОВЫЙ ОТЧЁТ")).order_by(out.c.id)).mappings().all()
        details=[{"id":r["id"],"country":next((line[8:] for line in r["body"].splitlines() if line.startswith("Страна: ")),"?"),"recipient":"owner" if r["chat_id"]==uid else "player","state":r["state"]} for r in rows]
        return {"total":len(details),"details":details}
    if kind=="period_settle":
        validate_fields(step,{"kind"})
        from deployment import world_periods
        return world_periods.settle(c,sid,uid,key)
    if kind=="period_inspect":
        validate_fields(step,{"kind"})
        from datetime import datetime,timezone
        cutoff=datetime(2026,11,29,0,0,tzinfo=timezone.utc)
        for a in c.execute(select(w.audit).where(w.audit.c.created_at>=cutoff).order_by(w.audit.c.id)).mappings():
            if a["kind"] in {"cycle","cycle_batch","render_admin","country","review","apply","budget","asset_save","npc_sanctions_target","reverse","period_batch"}:
                data=json.loads(a["payload"])
                if a["kind"]=="cycle_batch":
                    data={k:v for k,v in data.items() if k!="report"} | {"report_count":len(data.get("report",[])),"report_sample":data.get("report",[])[:1]}
                if a["kind"]=="render_admin":
                    data={k:v for k,v in data.items() if k in {"steps","results"}}
                log({"period_audit":{"id":a["id"],"kind":a["kind"],"operation_id":a["operation_id"],"created_at":str(a["created_at"]),"data":data}})
        for row in c.execute(select(w.ledger).where(w.ledger.c.season_id==sid,w.ledger.c.created_at>=cutoff).order_by(w.ledger.c.id)).mappings():
            log({"period_ledger":{k:str(row[k]) if k=="created_at" else row[k] for k in ("id","country_id","delta","balance_after","reason","group_key","reversal_of","created_at")}})
        for co in c.execute(select(w.countries).where(w.countries.c.season_id==sid).order_by(w.countries.c.id)).mappings():
            log({"period_country":country_public(co)|{"occupied":bool(co["player_id"])}})
        log({"period_assets":[dict(x) for x in c.execute(select(w.assets).where(w.assets.c.season_id==sid)).mappings()]})
        return {"inspected":True}
    if kind=="npc_sanctions":
        validate_fields(step,{"kind","country_id","country","target_id","target","title","body","comment","effects","target_effects"})
        co=w.row(c,w.countries,w.integer(step.get("country_id"),"страна",1))
        target=w.row(c,w.countries,w.integer(step.get("target_id"),"цель",1))
        if (co["season_id"]!=sid or target["season_id"]!=sid or co["id"]==target["id"]
            or co["name"]!=step.get("country") or target["name"]!=step.get("target")
            or co["name"]!="Польша" or not co["frozen"] or co["player_id"] not in (None,uid)):
            w.fail("Не подтверждён статус NPC Польши или страна-цель",409)
        if not target["player_id"] or target["player_id"]==uid:
            w.fail("Не найден отдельный игрок страны-цели",409)
        title=w.string(step.get("title"),"заголовок",160)
        body=w.string(step.get("body"),"описание",12000)
        comment=w.string(step.get("comment"),"комментарий",5000)
        changes={}
        for label,country in (("effects",co),("target_effects",target)):
            d=step[label]
            validate_fields(d,{"budget_delta","income_delta","expense_delta","indicators"})
            delta=w.integer(d.get("budget_delta",0),"бюджет")
            w.integer(country["budget"]+delta,"остаток бюджета",0)
            changes[label]={"budget_delta":delta,"indicators":delta_indicators(country,d.get("indicators",{}))}
            for name in ("income","expense"):
                if name+"_delta" in d:changes[label][name]=w.integer(country[name]+w.integer(d[name+"_delta"],name),name,0)
        ts=w.now()
        rid=c.execute(w.requests.insert().values(season_id=sid,country_id=co["id"],author_id=uid,kind="decision",title=title,body=body,status="submitted",revision=1,comment="",effects="{}",due_at="",created_at=ts,updated_at=ts)).inserted_primary_key[0]
        r=w.row(c,w.requests,rid)
        w.request_event(c,r,uid)
        c.execute(w.audit.insert().values(operation_id=str(uuid5(key,"npc_submit")),actor_id=uid,kind="npc_submit",payload=w.pack({"request_id":rid,"country_id":co["id"],"target_id":target["id"],"title":title,"body":body}),created_at=w.now()))
        w.notify(c,uid,f"Заявка NPC #{rid} подана от имени Польши.\n{title}\n\n{body}",mirror=False)
        audit_action(c,uid,uuid5(key,"review"),"review",{"id":rid,"status":"approved","comment":comment,"effects":changes["effects"],"due_at":""})
        audit_action(c,uid,uuid5(key,"apply"),"apply",{"id":rid})
        e=changes["target_effects"]
        if e["budget_delta"]:
            w.money(c,target,e["budget_delta"],f"Последствия санкций Польши по заявке #{rid}",str(uuid5(key,"target")),uid)
        values={k:e[k] for k in ("income","expense") if k in e}
        values["indicators"]=w.pack({**json.loads(target["indicators"]),**e["indicators"]})
        c.execute(w.countries.update().where(w.countries.c.id==target["id"]).values(**values))
        target_after=w.row(c,w.countries,target["id"])
        c.execute(w.audit.insert().values(operation_id=str(uuid5(key,"target")),actor_id=uid,kind="npc_sanctions_target",payload=w.pack({"request_id":rid,"target_id":target["id"],"effects":e}),created_at=w.now()))
        w.notify(c,target["player_id"],f"Дипломатическое уведомление NYAN WORLD.\nПольша (NPC) ввела пакет санкций против Финляндии.\n\n{body}\n\nПоследствия для Финляндии:\n"+w.effect_description(c,e)+f"\nКазна после операции: {target_after['budget']} GC.\nСальдо за период: {target_after['income']-target_after['expense']:+d} GC.\nВы можете подать ответное государственное решение.")
        return {"request_id":rid,"status":w.row(c,w.requests,rid)["status"],"poland":country_public(w.row(c,w.countries,co["id"])),"finland":country_public(target_after),"target_effects":e}
    if kind=="submit_and_review":
        validate_fields(step,{"kind","country_id","country","title","body","comment","budget_delta","income_delta","expense_delta","debt_delta","indicators"})
        co=w.row(c,w.countries,w.integer(step.get("country_id"),"страна",1))
        if co["season_id"]!=sid or co["name"]!=step.get("country") or co["player_id"]!=uid:
            w.fail("Заявку можно подать только от своей страны",403)
        data={"country_id":co["id"],"kind":"decision","title":w.string(step.get("title"),"заголовок",160),"body":w.string(step.get("body"),"описание",12000)}
        before=c.execute(select(w.requests.c.id).order_by(w.requests.c.id.desc()).limit(1)).scalar_one_or_none() or 0
        audit_action(c,uid,uuid5(key,"submit"),"submit",data)
        r=c.execute(select(w.requests).where(w.requests.c.id>before,w.requests.c.season_id==sid,w.requests.c.country_id==co["id"],w.requests.c.author_id==uid,w.requests.c.title==data["title"])).mappings().one()
        review={k:step[k] for k in ("comment","budget_delta","income_delta","expense_delta","debt_delta","indicators") if k in step}
        review.update(kind="review",id=r["id"],country=co["name"],title=r["title"],revision=r["revision"],status="approved",apply=True)
        result=run_step(c,sid,uid,uuid5(key,"decision"),review)
        result["before"]=country_public(co)
        return result
    if kind=="review":
        validate_fields(step,{"kind","id","country","title","revision","status","comment","budget_delta","income_delta","expense_delta","debt_delta","indicators","apply","due_at"})
        r=w.row(c,w.requests,w.integer(step.get("id"),"заявка",1))
        co=w.row(c,w.countries,r["country_id"])
        if r["season_id"]!=sid or r["revision"]!=step.get("revision") or r["title"]!=step.get("title") or co["name"]!=step.get("country") or r["status"]!="submitted":
            w.fail("Заявка изменилась: "+str(r["id"]),409)
        status=step.get("status")
        e={"budget_delta":w.integer(step.get("budget_delta",0),"бюджет"),"indicators":delta_indicators(co,step.get("indicators",{}))}
        for name in ("income","expense","debt"):
            if name+"_delta" in step:e[name]=w.integer(co[name]+w.integer(step[name+"_delta"],name),"новое значение "+name,0)
        if r["kind"]=="registration" and (e["budget_delta"] or e["indicators"] or any(k in e for k in ("income","expense","debt"))):w.fail("Регистрация не меняет бюджет и показатели")
        if step.get("apply") and (status!="approved" or r["kind"]=="registration"):w.fail("Некорректное применение")
        data={"id":r["id"],"status":status,"comment":step.get("comment",""),"effects":e,"due_at":step.get("due_at","")}
        audit_action(c,uid,uuid5(key,"review"),"review",data)
        if step.get("apply"):audit_action(c,uid,uuid5(key,"apply"),"apply",{"id":r["id"]})
        return {"request_id":r["id"],"status":w.row(c,w.requests,r["id"])["status"],"country":country_public(w.row(c,w.countries,co["id"])),"effects":e}
    if kind=="apply":
        validate_fields(step,{"kind","id","revision","title","country"})
        r=w.row(c,w.requests,w.integer(step.get("id"),"заявка",1))
        co=w.row(c,w.countries,r["country_id"])
        if r["season_id"]!=sid or r["revision"]!=step.get("revision") or r["title"]!=step.get("title") or co["name"]!=step.get("country"):
            w.fail("Заявка изменилась",409)
        audit_action(c,uid,key,"apply",{"id":r["id"]})
        return {"request_id":r["id"],"status":w.row(c,w.requests,r["id"])["status"],"country":country_public(w.row(c,w.countries,co["id"]))}
    if kind=="release_country":
        validate_fields(step,{"kind","country_id","country","reason"})
        co=w.row(c,w.countries,w.integer(step.get("country_id"),"страна",1))
        if co["season_id"]!=sid or co["name"]!=step.get("country"):w.fail("Страна изменилась",409)
        player=co["player_id"]
        if not player or player==uid:w.fail("Некорректное освобождение страны")
        reason=w.string(step.get("reason"),"причина",1000)
        data={k:co[k] for k in ("id","season_id","name","leader","player_id","income","expense","debt","frozen","notes")}
        data.update(player_id=None,leader="",indicators=json.loads(co["indicators"]))
        audit_action(c,uid,key,"country",data)
        w.notify(c,player,f"NYAN WORLD. Вы освобождены от управления страной {co['name']}. Причина: {reason}.")
        return {"kind":"release_country","reason":reason,"country":country_public(w.row(c,w.countries,co["id"])),"occupied":False}
    if kind in {"budget","country_metrics","notify"}:
        validate_fields(step,{"kind","country_id","country","delta","reason","income_delta","expense_delta","debt_delta","indicators","body"})
        co=w.row(c,w.countries,w.integer(step.get("country_id"),"страна",1))
        if co["season_id"]!=sid or co["name"]!=step.get("country"):w.fail("Страна изменилась",409)
        if kind=="budget":
            audit_action(c,uid,key,"budget",{"country_id":co["id"],"delta":step["delta"],"reason":step["reason"]})
        elif kind=="country_metrics":
            data={k:co[k] for k in ("id","season_id","name","leader","player_id","income","expense","debt","frozen","notes")}
            for name in ("income","expense","debt"):
                if name+"_delta" in step:data[name]=w.integer(co[name]+w.integer(step[name+"_delta"],name),name,0)
            data["indicators"]={**json.loads(co["indicators"]),**delta_indicators(co,step.get("indicators",{}))}
            audit_action(c,uid,key,"country",data)
        else:
            body=w.string(step.get("body"),"сообщение",5000)
            if not co["player_id"]:w.fail("Страна не занята")
            w.notify(c,co["player_id"],body)
        return {"country":country_public(w.row(c,w.countries,co["id"])),"kind":kind}
    if kind=="news":
        validate_fields(step,{"kind","category","title","body"})
        values=news.content(w.string(step.get("category"),"рубрика",120),w.string(step.get("title"),"заголовок",160),w.string(step.get("body"),"текст",12000))
        stamp=w.now()
        nid=c.execute(news.posts.insert().values(**values,revision=1,published_revision=1,published_content=w.pack(values),published_at=stamp,created_at=stamp,updated_at=stamp)).inserted_primary_key[0]
        return {"news_id":nid,"title":values["title"]}
    w.fail("Неподдерживаемая административная операция")

def leader_decision_report(c):
    co=w.countries
    req=w.requests
    sid=c.execute(select(w.settings.c.active_season_id).where(w.settings.c.id==1)).scalar_one()
    if not sid:w.fail("Нет текущего сезона")
    candidate=req.alias("candidate_decision")
    last_id=(select(candidate.c.id).where(candidate.c.season_id==co.c.season_id,
        candidate.c.country_id==co.c.id,candidate.c.author_id==co.c.player_id,
        candidate.c.kind=="decision").order_by(candidate.c.created_at.desc(),candidate.c.id.desc())
        .limit(1).correlate(co).scalar_subquery())
    items=(select(co.c.name,co.c.frozen,req.c.id.label("request_id"),req.c.title,
        req.c.status,req.c.created_at).select_from(co.outerjoin(req,req.c.id==last_id))
        .where(co.c.season_id==sid,co.c.player_id>0).order_by(co.c.name))
    return {"season":sid,"as_of":w.now(),"leaders":[dict(x) for x in c.execute(items).mappings()]}

def run():
    raw=os.getenv("NYAN_WORLD_ADMIN_COMMAND","").strip()
    if not raw:return
    try:
        if os.getenv("NYAN_WORLD_ACTIVE")!="1" or os.getenv("NYAN_RUNTIME_MODE")!="world":w.fail("World не активен")
        if len(raw)>50000:w.fail("Команда слишком велика")
        cmd=json.loads(raw)
        validate_fields(cmd,{"id","snapshot","steps","report"})
        key=UUID(cmd["id"]);uid=core.OWNER_TELEGRAM_ID
        if "report" in cmd:
            if set(cmd)!={"id","report"} or cmd["report"]!="leader_decisions":w.fail("Неизвестный отчёт")
            with core.engine.connect() as c:
                c.exec_driver_sql("SET TRANSACTION READ ONLY")
                if c.exec_driver_sql("SELECT current_schema()").scalar_one()!="nyan_world":w.fail("Неверная схема")
                result=leader_decision_report(c)
            log({"id":str(key),"report":"leader_decisions",**result})
            return
        steps=cmd.get("steps",[])
        if not isinstance(steps,list) or len(steps)>20 or not all(isinstance(s,dict) for s in steps):w.fail("До 20 операций")
        digest=hashlib.sha256(raw.encode()).hexdigest()
        with core.engine.begin() as c:
            if c.exec_driver_sql("SELECT current_schema()").scalar_one()!="nyan_world":w.fail("Неверная схема")
            sid=c.execute(select(w.settings.c.active_season_id).where(w.settings.c.id==1).with_for_update()).scalar_one()
            if not sid:w.fail("Нет текущего сезона")
            if steps and w.row(c,w.seasons,sid)["status"]!="active":w.fail("Сезон не активен")
            old=c.execute(select(w.audit).where(w.audit.c.operation_id==str(key))).mappings().first()
            if old:
                saved=json.loads(old["payload"])
                if old["kind"]!="render_admin" or saved["digest"]!=digest:w.fail("ID команды уже занят",409)
                log({"id":str(key),"repeated":True,"results":saved["results"]})
            elif steps:
                results=[run_step(c,sid,uid,uuid5(key,str(i)),s) for i,s in enumerate(steps)]
                c.execute(w.audit.insert().values(operation_id=str(key),actor_id=uid,kind="render_admin",payload=w.pack({"digest":digest,"steps":steps,"results":results}),created_at=w.now()))
            else:results=[]
            if cmd.get("snapshot"):snapshot(c,sid)
        if not old:log({"id":str(key),"committed":True,"results":results})
    except HTTPException as e:log({"committed":False,"error":e.detail})
    except Exception as e:log({"committed":False,"error_type":type(e).__name__})
