"""Audited, one-off 8–11 December catch-up. No rules or ongoing settings changed."""
import json
from datetime import datetime,timezone
from uuid import uuid5,NAMESPACE_URL
from sqlalchemy import select
from deployment.world_periods import NAMES,ADVICE
from server import nyan_world as w,world_bank as bank

CUTOFF="2026-12-07T16:38:16.972714+00:00"
EXPECTED_AUDITS=[766,767,772,773,774,775,780,781,785,786,790,791]
RATES=[{int(k):v for k,v in day.items()} for day in [{"1":[2700,1750],"2":[2400,2250],"3":[2300,2775],"4":[2450,1750],"5":[2050,1600],"6":[1800,1450],"7":[1500,1150],"8":[1100,950],"9":[1200,1250],"10":[1100,850],"11":[1400,1050],"12":[2300,1700],"13":[1800,1450],"14":[800,650],"15":[1300,1000],"16":[1500,1200],"17":[1000,800],"18":[1250,1850],"19":[2400,2100],"20":[1700,1350],"21":[850,650],"22":[1350,1150],"23":[950,750],"24":[2050,1700],"25":[1000,800]},{"1":[2700,1750],"2":[2500,2300],"3":[2300,2775],"4":[2450,1750],"5":[2050,1600],"6":[1800,1450],"7":[1500,1150],"8":[1100,950],"9":[1200,1250],"10":[1100,850],"11":[1400,1050],"12":[2300,1700],"13":[1800,1450],"14":[800,650],"15":[1300,1000],"16":[1500,1200],"17":[1000,800],"18":[1350,1700],"19":[2400,2100],"20":[1700,1350],"21":[850,650],"22":[1350,1150],"23":[950,750],"24":[2050,1700],"25":[1000,800]},{"1":[2700,1750],"2":[2500,2300],"3":[2300,2775],"4":[2450,1750],"5":[2050,1600],"6":[1800,1450],"7":[1500,1150],"8":[1100,950],"9":[1200,1250],"10":[1100,850],"11":[1400,1050],"12":[2300,1700],"13":[1800,1450],"14":[800,650],"15":[1300,1000],"16":[1500,1200],"17":[1000,800],"18":[1350,1700],"19":[2400,2100],"20":[1700,1350],"21":[850,650],"22":[1350,1150],"23":[950,750],"24":[2050,1700],"25":[1000,800]},{"1":[2700,1750],"2":[2500,2300],"3":[2300,2775],"4":[2450,1750],"5":[2050,1600],"6":[1800,1450],"7":[1500,1150],"8":[1100,950],"9":[1200,1250],"10":[1100,850],"11":[1400,1050],"12":[2300,1700],"13":[1800,1450],"14":[800,650],"15":[1300,1000],"16":[1500,1200],"17":[1000,800],"18":[1350,1700],"19":[2400,2100],"20":[1700,1350],"21":[850,650],"22":[1350,1150],"23":[950,750],"24":[2050,1700],"25":[1000,800]}]]

DAYS=("08.12.2026","09.12.2026","10.12.2026","11.12.2026")
PREFIX="Суточный расчётный период · "
PERIOD="Расчётный период 07.12.2026 — 11.12.2026"
def settle(c,sid,uid,key):
    if sid!=1:w.fail("Ожидался первый сезон")
    co=w.countries
    countries=[dict(r) for r in c.execute(select(co).where(co.c.season_id==sid).order_by(co.c.id).with_for_update()).mappings()]
    expected=dict(enumerate(NAMES,1))
    if {r["id"]:r["name"] for r in countries}!=expected:w.fail("Состав стран изменился")
    before_rows=c.execute(select(w.ledger).where(w.ledger.c.season_id==sid,
                      w.ledger.c.reason==PREFIX+"07.12.2026")).mappings().all()
    if len(before_rows)!=len(expected) or {r["country_id"] for r in before_rows}!=set(expected):w.fail("Предыдущий расчет не подтвержден")
    opening={r["country_id"]:r for r in before_rows}
    for r in before_rows:
        if r["reversal_of"] is not None or c.execute(select(w.ledger.c.id).where(w.ledger.c.reversal_of==r["id"])).first():
            w.fail("Предыдущий расчет был изменен")
    if c.execute(select(w.ledger.c.id).where(w.ledger.c.season_id==sid,w.ledger.c.reason.in_([PREFIX+d for d in DAYS]))).first():
        w.fail("Дни уже рассчитаны")
    if c.execute(select(w.assets.c.id).where(w.assets.c.season_id==sid)).first():
        w.fail("Нужна сверка истории активов")
    if c.execute(select(bank.loans.c.id).where(bank.loans.c.season_id==sid,bank.loans.c.status.in_(bank.OPEN))).first():
        w.fail("Нужна сверка истории кредитов")
    cutoff=datetime.fromisoformat(CUTOFF)
    kinds=("cycle","cycle_batch","period_batch","apply","review","country","asset_save","reverse","npc_sanctions_target")
    last=c.execute(select(w.audit.c.id).where(w.audit.c.created_at>=cutoff,w.audit.c.kind.in_(kinds))
         .order_by(w.audit.c.id)).scalars().all()
    if set(last)!=set(EXPECTED_AUDITS):w.fail("История ставок или расчетов изменилась после сверки")
    for r in countries:
        cid=r["id"]
        if [r["income"],r["expense"]]!=RATES[-1][cid]:w.fail("Новые ставки: "+r["name"])
        bal=r["budget"]
        for rates in RATES:
            inc,expense=rates[cid];bal+=inc-expense
            if bal<0:w.fail("Не хватает средств: "+r["name"])
    fmt=lambda n:format(n,",d").replace(","," ")
    plus=lambda n:format(n,"+,d").replace(","," ")
    reports=[];notices=0
    batch=str(uuid5(NAMESPACE_URL,f"nyan-world:daily-period:2026-12-07:2026-12-11:{sid}"))
    if c.execute(select(w.audit.c.id).where(w.audit.c.operation_id==batch)).first():w.fail("Расчет уже проведен")
    for r in countries:
        cid=r["id"];before=r["budget"];old=opening[cid]["balance_after"];entries=[]
        for day,rates in zip(DAYS,RATES):
            inc,expense=rates[cid];delta=inc-expense
            op=str(uuid5(NAMESPACE_URL,f"nyan-world:daily-period:{sid}:{day}:{cid}"))
            if c.execute(select(w.audit.c.id).where(w.audit.c.operation_id==op)).first():w.fail("День уже рассчитан")
            w.money(c,r,delta,PREFIX+day,op,uid)
            c.execute(w.audit.insert().values(operation_id=op,actor_id=uid,kind="cycle",
                payload=w.pack({"country_id":cid,"reason":PREFIX+day,"income":inc,"expense":expense,"delta":delta,
                                 "bank_payment":0,"period_date":day}),created_at=w.now()))
            entries.append({"date":day,"income":inc,"expense":expense,"delta":delta,"balance_after":r["budget"]})
        inc=sum(e["income"] for e in entries);expense=sum(e["expense"] for e in entries);saldo=inc-expense
        if r["budget"]!=before+saldo:w.fail("Баланс не сошелся: "+r["name"])
        daily="\n".join(f"{e['date']}: +{fmt(e['income'])} / −{fmt(e['expense'])}, сальдо {plus(e['delta'])} GC" for e in entries)
        recurring=r["income"]-r["expense"]
        if recurring<0:
            advice=f"Текущий дефицит {fmt(-recurring)} GC в сутки. Сократите постоянные расходы и отложите новые крупные проекты."
        elif r["budget"]<2*r["expense"]:
            advice="Сохраните резерв на обязательные расходы перед новыми инвестициями."
        else:
            advice=ADVICE[cid-1]
        msg=(f"ФИНАНСОВЫЙ ОТЧЁТ\n{PERIOD}\nСтрана: {r['name']}\n\n"
             f"Доход за 4 суток: +{fmt(inc)} GC\nРасход за 4 суток: −{fmt(expense)} GC\n"
             f"Сальдо: {plus(saldo)} GC\n\nПо дням:\n{daily}\n\n"
             f"Казна после прошлого расчета: {fmt(old)} GC\nПрочие операции: {plus(before-old)} GC\n"
             f"Казна до начисления: {fmt(before)} GC\nТекущая казна: {fmt(r['budget'])} GC\n\n"
             f"Совет советника: {advice}")
        player=r["player_id"]
        w.notify(c,player or uid,msg,mirror=False);notices+=1
        if player and player!=uid:
            w.notify(c,uid,"Копия отчета организатору\n"+msg,mirror=False);notices+=1
        reports.append({"country":r["name"],"country_id":cid,"before":before,"opening":old,"income":inc,"expense":expense,
                        "net":saldo,"after":r["budget"],"entries":entries})
    c.execute(w.audit.insert().values(operation_id=batch,actor_id=uid,kind="cycle_batch",
        payload=w.pack({"season_id":sid,"from":"2026-12-07","to":"2026-12-11","days":list(DAYS),"report":reports}),created_at=w.now()))
    return {"period":PERIOD,"countries":len(reports),"notices":notices,
            "total_income":sum(r["income"] for r in reports),"total_expense":sum(r["expense"] for r in reports),
            "total_net":sum(r["net"] for r in reports),
            "report":[{k:r[k] for k in ("country","income","expense","net","after")} for r in reports]}
