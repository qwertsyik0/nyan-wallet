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

def run_step(c,sid,uid,key,step):
    kind=step.get("kind")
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

def run():
    raw=os.getenv("NYAN_WORLD_ADMIN_COMMAND","").strip()
    if not raw:return
    try:
        if os.getenv("NYAN_WORLD_ACTIVE")!="1" or os.getenv("NYAN_RUNTIME_MODE")!="world":w.fail("World не активен")
        if len(raw)>50000:w.fail("Команда слишком велика")
        cmd=json.loads(raw)
        validate_fields(cmd,{"id","snapshot","steps"})
        key=UUID(cmd["id"]);uid=core.OWNER_TELEGRAM_ID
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
