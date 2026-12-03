"""Audited daily settlement for 4 Dec 2026; no repeat or unverified period."""
import json
from uuid import uuid5,NAMESPACE_URL
from sqlalchemy import select
from server import nyan_world as w, world_bank as bank, backend_app as core
from deployment.world_periods import NAMES,ADVICE

DAY="04.12.2026"
PREV="03.12.2026"
PERIOD="Расчётный период 03.12.2026 — 04.12.2026"
REASON="Суточный расчётный период · "+DAY
def settle(c,sid,uid,key):
    if sid!=1:w.fail("Ожидался первый сезон")
    batch=str(uuid5(NAMESPACE_URL,f"nyan-world:daily-period:2026-12-03:2026-12-04:{sid}"))
    if c.execute(select(w.audit.c.id).where(w.audit.c.operation_id==batch)).first():
        w.fail("Расчёт 4 декабря уже проведён",409)
    cs=[dict(x) for x in c.execute(select(w.countries).where(w.countries.c.season_id==sid).order_by(w.countries.c.id).with_for_update()).mappings()]
    prior=c.execute(select(w.ledger).where(w.ledger.c.season_id==sid,w.ledger.c.reason=="Суточный расчётный период · "+PREV)).mappings().all()
    if len(prior)!=len(cs) or {r["country_id"] for r in prior}!={r["id"] for r in cs}:
        w.fail("Не подтверждён расчёт 3 декабря для всех стран")
    old={r["country_id"]:r for r in prior}
    for r in prior:
        if r["reversal_of"] is not None or c.execute(select(w.ledger.c.id).where(w.ledger.c.reversal_of==r["id"])).first():
            w.fail("Предыдущий расчёт исправлен")
    cutoff=max(r["created_at"] for r in prior)
    for a in c.execute(select(w.audit).where(w.audit.c.kind=="cycle",w.audit.c.created_at>=cutoff)).mappings():
        d=json.loads(a["payload"])
        if d.get("reason")!="Суточный расчётный период · "+PREV:
            w.fail("Обнаружен другой расчёт после 3 декабря")
    if c.execute(select(w.ledger.c.id).where(w.ledger.c.season_id==sid,w.ledger.c.reason==REASON)).first():
        w.fail("Расчёт 4 декабря уже имеется в журнале")
    reports=[];notifications=0
    for co in cs:
        cid=co["id"];before=co["budget"];opening=old[cid]["balance_after"]
        op=str(uuid5(NAMESPACE_URL,f"nyan-world:daily-period:{sid}:{DAY}:{cid}"))
        if c.execute(select(w.audit.c.id).where(w.audit.c.operation_id==op)).first():w.fail("Повторный расчёт")
        ai,ae,events=w.asset_cycle(c,co,op)
        income=co["income"]+ai;expense=co["expense"]+ae
        delta=income-expense
        w.money(c,co,delta,REASON,op,uid)
        before_bank=co["budget"]
        bank.cycle(c,co,op,uid)
        payment=before_bank-co["budget"]
        c.execute(w.audit.insert().values(operation_id=op,actor_id=uid,kind="cycle",payload=w.pack({"country_id":cid,"reason":REASON,"income":income,"expense":expense,"delta":delta,"bank_payment":payment,"period_date":DAY}),created_at=w.now()))
        advice=ADVICE[NAMES.index(co["name"])] if co["name"] in NAMES else "Сохраняйте бюджетный резерв и развивайте проекты с устойчивым доходом."
        if delta<0:advice=f"Сократите постоянные расходы и нарастите доход: текущий дефицит {abs(delta)} GC за период. Не увеличивайте долг без плана погашения."
        elif co["budget"]<2*expense:advice="Сохраните резерв на обязательные расходы. Приоритет — небольшие проекты с быстрой окупаемостью и увеличение стабильного дохода."
        if co["debt"]:advice+=" Учитывайте график банковских платежей при новых инвестициях."
        fmt=lambda v:format(v,",d").replace(","," ")
        signed=lambda v:format(v,"+,d").replace(","," ")
        msg=(f"ФИНАНСОВЫЙ ОТЧЁТ\n{PERIOD}\nСтрана: {co['name']}\n\n"
             f"Доход: +{fmt(income)} GC\nРасход: −{fmt(expense)} GC\n"
             f"Операционное сальдо: {signed(delta)} GC\n"
             f"Банковские платежи: −{fmt(payment)} GC\n"
             f"Итог периода: {signed(delta-payment)} GC\n\n"
             f"Казна после прошлого расчёта: {fmt(opening)} GC\n"
             f"Прочие операции до начисления: {signed(before-opening)} GC\n"
             f"Казна до начисления: {fmt(before)} GC\n"
             f"Текущая казна: {fmt(co['budget'])} GC\n"
             f"Государственный долг: {fmt(co['debt'])} GC\n\n"
             f"Совет советника: {advice}")
        if events:msg+="\n\nАктивы:\n"+"\n".join(events)[:600]
        msg+="\n\nС уважением, администрация NYAN WORLD."
        player=co["player_id"]
        w.notify(c,player or uid,msg,mirror=False);notifications+=1
        if player and player!=uid:
            w.notify(c,uid,"Копия отчёта организатору\n"+msg,mirror=False);notifications+=1
        reports.append({"country_id":cid,"country":co["name"],"opening":opening,"before":before,"income":income,"expense":expense,"delta":delta,"bank_payment":payment,"net":delta-payment,"after":co["budget"],"debt":co["debt"],"advice":advice})
    c.execute(w.audit.insert().values(operation_id=batch,actor_id=uid,kind="cycle_batch",payload=w.pack({"season_id":sid,"from":"2026-12-03","to":"2026-12-04","days":[DAY],"report":reports}),created_at=w.now()))
    return {"period":PERIOD,"countries":len(reports),"notices":notifications,"report":reports,"total_income":sum(r["income"] for r in reports),"total_expense":sum(r["expense"] for r in reports),"total_bank_payment":sum(r["bank_payment"] for r in reports),"total_before":sum(r["before"] for r in reports),"total_after":sum(r["after"] for r in reports)}
