"""One-off audited catch-up for 1–3 December 2026 in NYAN WORLD only."""
import json
from datetime import datetime, timezone
from uuid import uuid5, NAMESPACE_URL
from sqlalchemy import select
from server import nyan_world as w, backend_app as core

# Rates verified against the live 3 Dec pre-decision snapshot and audit history.
# Estonia's +50 operating expense and Italy's project were applied on 30 Nov.
BASE={
1:(2000,1400),2:(2400,2250),3:(2300,2775),4:(1950,1450),5:(2050,1600),
6:(1800,1450),7:(1500,1150),8:(1100,950),9:(1400,1100),10:(1100,850),
11:(1400,1050),12:(1700,1450),13:(1800,1450),14:(800,650),15:(1300,1000),
16:(1500,1200),17:(1000,800),18:(1750,1450),19:(2050,1950),20:(1700,1350),
21:(850,650),22:(1350,1150),23:(950,750),24:(1950,1450),25:(1000,800)}
FINAL=BASE|{1:(2700,1750),9:(1250,1200),12:(2150,1650),18:(1550,1550),24:(2050,1700)}
NAMES=["Россия","США","Китай","Франция","Германия","Великобритания","Турция","Северная Корея","Польша","Украина","Казахстан","Израиль","Нидерланды","Молдова","Таиланд","Иран","Эстония","Финляндия","Япония","Южная Корея","Монголия","Бельгия","Латвия","Италия","Сербия"]
ADVICE=[
"Развивайте экспорт готовой промышленной продукции и заключайте контракты, чтобы окупить вложения в модернизацию.",
"Сдерживайте постоянные расходы и развивайте экспорт высокотехнологичной продукции; сальдо пока небольшое.",
"Приоритет — сократить постоянные расходы и увеличить экспортную выручку: нынешний дефицит истощает казну.",
"Поддержите малый бизнес и занятость, одновременно развивая переработку и экспорт.",
"Снизьте энергетические издержки промышленности за счёт энергоэффективности и долгосрочных контрактов.",
"Увеличьте доход от финансовых, логистических и технологических услуг без роста постоянных расходов.",
"Развивайте энергосбережение и переработку сырья для повышения экспортной выручки.",
"Сохраните бюджетный резерв; небольшими этапами модернизируйте энергетику и пищевую промышленность.",
"После санкций сальдо почти исчезло. Сократите административные расходы и найдите альтернативных торговых партнёров.",
"Восстановление энергетики и транспортных связей повысит устойчивость бизнеса и доходы.",
"Развивайте переработку сырья и железнодорожную логистику, не увеличивая содержание предприятий без контрактов.",
"Закрепите эффект автоматизации агросектора и не запускайте новые дорогие стройки до окупаемости программы.",
"Используйте развитую инфраструктуру для расширения портовых, складских и экспортных услуг.",
"Приоритет — энергоэффективность, переработка сельхозпродукции и устойчивые экспортные контракты.",
"Развивайте пищевую переработку и туристические услуги, снижая издержки энергетики.",
"Увеличьте экспорт переработанной продукции и доходы малых предприятий, сохраняя бюджетный резерв.",
"Используйте цифровую инфраструктуру для экспорта ИТ-услуг и снижения затрат государственных сервисов.",
"Сохраните резерв и заключайте новые морские торговые контракты. При нулевом текущем сальдо избегайте крупных новых расходов.",
"Не начинайте затратные стройки до восстановления резервов; приоритет — энергоэффективность и высокотехнологичный экспорт.",
"Развивайте экспорт электроники и сокращайте энергозатраты промышленных предприятий.",
"Начните с переработки сырья и модернизации транспортных коридоров небольшими этапами.",
"Увеличьте доходы портовой логистики и химической промышленности, снижая энергозатраты.",
"Развивайте транзитные и цифровые услуги, контролируя расходы на энергию.",
"Не расширяйте нерентабельную добычу; направьте капитал в производственные проекты с подтверждённым спросом.",
"Поддержите переработку сельхозсырья и энергоэффективность малых предприятий."
]
DAYS=("01.12.2026","02.12.2026","03.12.2026")
PERIOD="Расчётный период 30.11.2026 — 03.12.2026"
LAST="Суточный расчётный период · 30.11.2026"
EXPECTED_AUDITS={479,480,481,482,488,489,490,491,492,493,494,495,496,497,498,499,500,501,502,504,505,506,507}
def settle(c,sid,uid,key):
    if sid!=1:w.fail("Ожидался первый сезон")
    # Same settings lock is held by the administrative transaction.
    cs=[dict(x) for x in c.execute(select(w.countries).where(w.countries.c.season_id==sid).order_by(w.countries.c.id).with_for_update()).mappings()]
    if {r["id"]:r["name"] for r in cs}!=dict(enumerate(NAMES,1)):w.fail("Состав стран изменился, расчёт остановлен")
    if c.execute(select(w.assets.c.id).where(w.assets.c.season_id==sid)).first():w.fail("Появились активы, нужен пересмотр расчёта")
    prior=c.execute(select(w.ledger).where(w.ledger.c.season_id==sid,w.ledger.c.reason==LAST)).mappings().all()
    if len(prior)!=25 or {x["country_id"] for x in prior}!=set(BASE):w.fail("Не подтверждён расчёт 30 ноября")
    old={x["country_id"]:x for x in prior}
    for cid,row in old.items():
        expected=BASE[cid][0]-BASE[cid][1]+(50 if cid==17 else 0)
        if row["delta"]!=expected or row["reversal_of"] is not None:w.fail("Расхождение предыдущего расчёта: "+NAMES[cid-1])
    last_id=max(x["id"] for x in prior)
    if last_id!=179:w.fail("Изменилась история расчёта")
    after=c.execute(select(w.ledger).where(w.ledger.c.season_id==sid,w.ledger.c.id>last_id)).mappings().all()
    if {x["id"] for x in after}!=set(range(180,188)) or any(x["reversal_of"] is not None for x in after):
        w.fail("Есть новые операции после проверенного снимка; повторный расчёт запрещён")
    for a in c.execute(select(w.audit).where(w.audit.c.id>476)).mappings():
        if a["kind"] in {"cycle","cycle_batch","period_batch","reverse","asset_save"}:w.fail("После 30 ноября обнаружен другой расчёт или изменение активов")
        if a["kind"] in {"country","apply","npc_sanctions_target"} and a["id"] not in EXPECTED_AUDITS:
            w.fail("Изменились ставки после сверки")
    for co in cs:
        cid=co["id"]
        if (co["income"],co["expense"])!=FINAL[cid]:w.fail("Ставки изменились: "+co["name"])
        if co["budget"]!=old[cid]["balance_after"]+sum(x["delta"] for x in after if x["country_id"]==cid):w.fail("Казна не совпадает с журналом: "+co["name"])
        if co["budget"]+2*(BASE[cid][0]-BASE[cid][1])+co["income"]-co["expense"]<0:w.fail("Недостаточно средств: "+co["name"])
    reports=[]; occupied=0
    for co in cs:
        cid=co["id"];before=co["budget"];opening=old[cid]["balance_after"]
        other=before-opening
        entries=[];total_income=total_expense=0
        for i,day in enumerate(DAYS):
            inc,exp=BASE[cid] if i<2 else FINAL[cid]
            delta=inc-exp
            op=str(uuid5(NAMESPACE_URL,f"nyan-world:daily-period:{sid}:{day}:{cid}"))
            reason=f"Суточный расчётный период · {day}"
            if c.execute(select(w.audit.c.id).where(w.audit.c.operation_id==op)).first() or c.execute(select(w.ledger.c.id).where(w.ledger.c.season_id==sid,w.ledger.c.country_id==cid,w.ledger.c.reason==reason)).first():
                w.fail("Повторный расчёт запрещён")
            w.money(c,co,delta,reason,op,uid)
            c.execute(w.audit.insert().values(operation_id=op,actor_id=uid,kind="cycle",payload=w.pack({"country_id":cid,"reason":reason,"income":inc,"expense":exp,"delta":delta,"period_date":day}),created_at=w.now()))
            entries.append({"date":day,"income":inc,"expense":exp,"delta":delta,"balance_after":co["budget"]})
            total_income+=inc;total_expense+=exp
        saldo=total_income-total_expense
        advice=ADVICE[cid-1]
        msg=(f"ФИНАНСОВЫЙ ОТЧЁТ\n{PERIOD}\nСтрана: {co['name']}\n\n"
             f"Доход за 3 суток: +{total_income:,} GC\nРасход за 3 суток: −{total_expense:,} GC\n"
             f"Сальдо: {saldo:+,} GC\n\n"
             f"Казна после прошлого расчёта (30.11): {opening:,} GC\n"
             f"Прочие операции после 30.11: {other:+,} GC\n"
             f"Казна до начисления: {before:,} GC\n"
             f"Текущая казна: {co['budget']:,} GC\n\n"
             f"Текущий доход/расход за сутки: {co['income']:,} / {co['expense']:,} GC\n"
             f"Совет советника: {advice}\n\n"
             "За 1–2 декабря применены действовавшие тогда ставки, за 3 декабря — актуальные. Прочие операции не списывались повторно.").replace(","," ")
        player=co["player_id"]
        w.notify(c,player or uid,msg,mirror=False)
        if player and player!=uid:
            w.notify(c,uid,"Копия отчёта организатору\n"+msg,mirror=False)
        if player:occupied+=1
        reports.append({"country_id":cid,"country":co["name"],"opening":opening,"other":other,"balance_before":before,"income":total_income,"expense":total_expense,"delta":saldo,"balance_after":co["budget"],"current_income":co["income"],"current_expense":co["expense"],"occupied":bool(player),"entries":entries,"advice":advice})
    batch=str(uuid5(NAMESPACE_URL,"nyan-world:daily-period:2026-11-30:2026-12-03:1"))
    c.execute(w.audit.insert().values(operation_id=batch,actor_id=uid,kind="cycle_batch",payload=w.pack({"season_id":sid,"from":"2026-11-30","to":"2026-12-03","days":list(DAYS),"report":reports}),created_at=w.now()))
    return {"period":PERIOD,"countries":len(reports),"occupied":occupied,"telegram_notices":len(reports)+occupied-1,"report":[{k:r[k] for k in ("country","opening","other","balance_before","income","expense","delta","balance_after","occupied")} for r in reports],"total_income":sum(r["income"] for r in reports),"total_expense":sum(r["expense"] for r in reports),"total_before":sum(r["balance_before"] for r in reports),"total_after":sum(r["balance_after"] for r in reports)}
