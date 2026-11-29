"""Apply the 29 November World event batch and publish its public stories.

--apply runs on the wallet VPS and queues personal messages in its existing relay.
--publish runs on the bot host; no database packages or private exports needed.
No bot tokens, player IDs or claim codes are embedded in this file.
"""
import argparse
import hashlib
import json
import os
import sys
import time
import uuid
from pathlib import Path

BATCH = "world_events_20261129_afternoon_v1"
GROUP = -1006074926414
# country: embassy topic, public story, indicator deltas, income delta, expense delta
EVENTS = {
 "Бельгия": (2453, "Забастовка железнодорожных работников нарушила движение грузовых поездов. Предприятия сообщают о задержках поставок, профсоюзы требуют переговоров об условиях труда.", {"стабильность":-1}, -100, 0),
 "Германия": (1178, "Региональная программа ученичества привлекла молодых специалистов на предприятия. Несколько заводов закрыли часть вакансий и увеличили выпуск продукции.", {"экономика":1,"стабильность":1}, 50, 0),
 "Израиль": (950, "Группа местных предприятий получила дополнительные экспортные заказы на гражданское оборудование. Контракты обеспечили работой небольшие производства.", {"экономика":1}, 50, 0),
 "Италия": (2456, "В нескольких городах вырос поток туристов на культурные мероприятия. Гостиницы и небольшие магазины сообщают об увеличении выручки.", {"стабильность":1}, 100, 0),
 "Казахстан": (827, "Неисправность оборудования на грузовом терминале задержала обработку транзитных составов. Часть грузов временно перенаправлена по другим маршрутам.", {"инфраструктура":-1}, -100, 0),
 "Китай": (11, "Проверка экспортной продукции выявила партии товаров с нарушениями качества. Отгрузки нескольких предприятий приостановлены, покупатели потребовали замены продукции.", {"экономика":-1}, -100, 0),
 "Нидерланды": (816, "Производители сельскохозяйственной продукции заключили дополнительные экспортные контракты. Кооперативы расширили поставки овощей и цветов.", {"экономика":1}, 100, 0),
 "Польша": (420, "Сильные дожди подтопили местные дороги и несколько складских площадок. Грузовой транспорт направлен в объезд, содержание повреждённых участков требует дополнительных средств.", {"инфраструктура":-2}, 0, 50),
 "Россия": (9, "Сильные снегопады нарушили движение на нескольких грузовых железнодорожных участках. Поставки задерживаются, перевозчики работают по временному графику.", {"инфраструктура":-1}, -100, 0),
 "Северная Корея": (12, "Сельскохозяйственные кооперативы сообщили о росте поставок овощей и зерна на внутренний рынок. Перебои с отдельными продуктами сократились, выросла выручка местных производителей.", {"экономика":1}, 100, 0),
 "США": (10, "После обнаружения брака крупная сеть поставщиков отозвала партию бытовой техники. Производители столкнулись с возвратами и временным снижением продаж.", {"экономика":-1}, -100, 0),
 "Украина": (512, "Объединение сельхозпроизводителей заключило новые договоры на поставки продукции. Дополнительные заказы увеличили загрузку местных предприятий.", {"экономика":1}, 100, 0),
 "Финляндия": (918, "Сильный ветер повредил линии электропередачи и повалил деревья на местные дороги. В отдельных районах введены временные ограничения движения и подачи электричества.", {"энергетика":-2,"инфраструктура":-1}, 0, 0),
 "Франция": (8, "Региональные культурные фестивали привлекли дополнительных посетителей. Небольшие гостиницы, кафе и мастерские сообщили о росте выручки.", {"стабильность":1}, 100, 0),
 "Эстония": (869, "Технический сбой нарушил работу части электронных государственных услуг. Приём заявлений временно перенесён в отделения, жители жалуются на очереди.", {"инфраструктура":-1,"стабильность":-1}, 0, 0),
 "Япония": (2263, "Местные предприниматели и волонтёры открыли бесплатные пункты питания для пожилых жителей и нуждающихся семей. Инициатива получила поддержку местных сообществ.", {"стабильность":1}, 0, 0),
}
ALIASES = {
 "стабильность": {"стабильность","stability"},
 "экономика": {"экономика","economy"},
 "энергетика": {"энергетика","energy"},
 "инфраструктура": {"инфраструктура","infrastructure"},
}
# Conflicts confirmed in the operator's snapshot; final values come from
# completed decisions 50, 51 and 42. Any different conflict requires inspection.
VERIFIED = {
 "Казахстан": {
  "стабильность": ({"стабильность":75,"Стабильность":77},77),
  "экономика": ({"экономика":60,"Экономика":64},64),
  "инфраструктура": ({"инфраструктура":65,"Инфраструктура":73},73)},
 "Нидерланды": {
  "экономика": ({"экономика":85,"Экономика":87},87),
  "инфраструктура": ({"инфраструктура":90,"Инфраструктура":94},94)},
 "США": {
  "экономика": ({"экономика":90,"Экономика":92},92),
  "энергетика": ({"энергетика":75,"Энергетика":80},80),
  "инфраструктура": ({"инфраструктура":85,"Инфраструктура":88},88)},
}

def unpack(value):
    return json.loads(value) if isinstance(value,str) else dict(value)

def normalize(name, original):
    values = unpack(original)
    result = dict(values)
    for label, aliases in ALIASES.items():
        group = {k:v for k,v in values.items() if k.casefold() in aliases}
        if not group or any(type(v) is not int or not 0 <= v <= 100 for v in group.values()):
            raise ValueError(name + ": missing/invalid indicator " + label)
        unique = set(group.values())
        if len(unique) == 1:
            value = next(iter(unique))
        else:
            known = VERIFIED.get(name,{}).get(label)
            if not known or group != known[0]:
                raise ValueError(name + ": unverified indicator conflict " + label)
            value = known[1]
        for key in group:
            result.pop(key)
        result[label] = value
    return result

def calculate(country):
    name = country["name"]
    event = EVENTS[name]
    normalized = normalize(name, country["indicators"])
    indicators = dict(normalized)
    actual = {}
    for key, delta in event[2].items():
        indicators[key] = max(0,min(100,indicators[key]+delta))
        actual[key] = indicators[key]-normalized[key]
    income = country["income"] + event[3]
    expense = country["expense"] + event[4]
    if not 0 <= income <= 10**15 or not 0 <= expense <= 10**15:
        raise ValueError(name + ": invalid final income/expense")
    return {"income":income,"expense":expense,"indicators":indicators}, actual

def public_text(name):
    return "Случайное событие\n\n" + name + "\n" + EVENTS[name][1]

def public_jobs():
    jobs = [{"key":BATCH+":embassy:"+str(e[0]),"chat_id":GROUP,
             "topic":e[0],"text":public_text(name)} for name,e in EVENTS.items()]
    # Publish full stories, without OOC stats, in bounded news messages.
    parts, current = [], ""
    for name in EVENTS:
        block = name + "\n" + EVENTS[name][1]
        trial = current + ("\n\n" if current else "") + block
        if len(trial) > 3000:
            parts.append(current)
            current = block
        else:
            current = trial
    if current:
        parts.append(current)
    for i,body in enumerate(parts,1):
        jobs.append({"key":BATCH+":news:"+str(i),"chat_id":GROUP,"topic":5,
                     "text":"Случайные события\n\n"+body})
    return jobs

def apply():
    import subprocess
    from datetime import datetime, timezone
    from dotenv import dotenv_values
    from sqlalchemy import create_engine, MetaData, Table, select
    pid = subprocess.check_output(["systemctl","show","nyan-wallet","-p",
                                  "MainPID","--value"],text=True).strip()
    if pid in ("","0"):
        raise ValueError("nyan-wallet is not running")
    runtime = dict(x.decode().split("=",1) for x in
                  Path("/proc",pid,"environ").read_bytes().split(b"\0") if b"=" in x)
    cfg = {**dotenv_values(Path.cwd()/".env"),**runtime}
    if not cfg.get("NYAN_TELEGRAM_RELAY_SECRET","").strip():
        raise ValueError("Telegram relay is not configured")
    url = cfg["DATABASE_URL"]
    for prefix in ("postgres://","postgresql://"):
        if url.startswith(prefix):
            url = url.replace(prefix,"postgresql+psycopg://",1)
            break
    if not url.startswith("postgresql+psycopg://"):
        raise ValueError("PostgreSQL is required")
    engine = create_engine(url)
    meta = MetaData()
    settings,countries,audit,notices,outbox = [
        Table(n,meta,autoload_with=engine) for n in (
            "nw_settings","nw_countries","nw_audit","nw_notices",
            "telegram_relay_outbox")]
    owner = int(cfg["OWNER_TELEGRAM_ID"])
    stamp = datetime.now(timezone.utc)
    report = []
    with engine.begin() as c:
        sid = c.execute(select(settings.c.active_season_id).where(
            settings.c.id==1).with_for_update()).scalar_one()
        if not sid:
            raise ValueError("Current season missing")
        batch_key = str(uuid.uuid5(uuid.NAMESPACE_URL,f"{BATCH}:{sid}"))
        old = c.execute(select(audit.c.payload).where(
            audit.c.operation_id==batch_key)).scalar_one_or_none()
        if old is not None:
            print("Already applied. No changes or notices repeated.")
            for row in unpack(old)["report"]:
                print(row["name"],json.dumps(row["after"],ensure_ascii=False))
            return
        rows = [dict(r) for r in c.execute(select(countries).where(
            countries.c.season_id==sid).order_by(countries.c.id).with_for_update()
            ).mappings()]
        selected = [r for r in rows if r["player_id"] is not None or r["name"]=="Польша"]
        unknown = [r["name"] for r in selected if r["name"] not in EVENTS]
        missing = set(EVENTS)-{r["name"] for r in selected}
        if unknown:
            raise ValueError("Unknown embassy/event: "+", ".join(unknown))
        if missing:
            raise ValueError("Expected participant no longer active: "+", ".join(sorted(missing)))
        # Compute and validate every country before mutating anything.
        work = [(r,*calculate(r)) for r in selected]
        for co,after,actual in work:
            name = co["name"]
            before = {"income":co["income"],"expense":co["expense"],
                      "indicators":unpack(co["indicators"])}
            event_key = str(uuid.uuid5(uuid.NAMESPACE_URL,f"{BATCH}:{sid}:{co['id']}"))
            if c.execute(select(audit.c.id).where(audit.c.operation_id==event_key)).first():
                raise ValueError("Partial batch already exists; inspect before retry")
            c.execute(countries.update().where(countries.c.id==co["id"]).values(
                income=after["income"],expense=after["expense"],
                indicators=json.dumps(after["indicators"],ensure_ascii=False)))
            payload = {"batch":BATCH,"season_id":sid,"country_id":co["id"],
                       "name":name,"before":before,"after":after,
                       "normalization":normalize(name,co["indicators"]),
                       "event":EVENTS[name][1]}
            c.execute(audit.insert().values(operation_id=event_key,actor_id=owner,
                kind="country_event",payload=json.dumps(payload,ensure_ascii=False),
                created_at=stamp))
            lines = []
            for label,delta in actual.items():
                lines.append(f"{label.capitalize()}: {delta:+d}. Теперь: {after['indicators'][label]}")
            for key,label,delta in (
                ("income","Доход за период",EVENTS[name][3]),
                ("expense","Расход за период",EVENTS[name][4])):
                if delta:
                    lines.append(f"{label}: {delta:+d}. Теперь: {after[key]} кредитов")
            body = public_text(name)+"\n\nПоследствия:\n"+"\n".join(lines)
            body += "\n\nСредства из казны не списывались. Изменения доходов и расходов действуют со следующего расчётного периода."
            if name=="Польша" and co["player_id"] is None:
                body += "\nУведомление администрации о стране под управлением НПС."
            player = int(co["player_id"] or owner)
            for uid in sorted({player,owner}):
                message = body if uid==player else "Копия уведомления лидеру:\n\n"+body
                c.execute(notices.insert().values(user_id=uid,body=message,
                                                  is_read=0,created_at=stamp))
                c.execute(outbox.insert().values(source_key=f"{BATCH}:{sid}:{co['id']}:{uid}",
                    chat_id=uid,body=message,state="pending",attempts=0,created_at=stamp))
            report.append({"name":name,"before":before,"after":after})
        c.execute(audit.insert().values(operation_id=batch_key,actor_id=owner,
            kind="country_event_batch",payload=json.dumps(
                {"batch":BATCH,"season_id":sid,"report":report},ensure_ascii=False),
            created_at=stamp))
    for r in report:
        print(r["name"],json.dumps(r["after"],ensure_ascii=False))
    print("APPLIED:",len(report),". Personal notices queued for the MJ Drive relay.")
    print("Now run --publish on MJ Drive. No SFTP transfer required.")
    engine.dispose()

def publish():
    import fcntl
    from urllib.request import Request,urlopen
    from urllib.error import HTTPError,URLError
    ctx = {"__name__":"__main__"}
    helper = Path("/tmp/nyan_event.py")
    if not helper.exists():
        raise ValueError("Missing /tmp/nyan_event.py; no messages sent")
    exec(helper.read_text(encoding="utf-8").split("import fcntl",1)[0],ctx)
    token = ctx["token"]
    state_path = Path("."+BATCH+"-publish.json")
    def save(state):
        tmp = state_path.with_suffix(".tmp")
        with tmp.open("w",encoding="utf-8") as f:
            json.dump(state,f,ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp,0o600)
        os.replace(tmp,state_path)
    with open(str(state_path)+".lock","a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        state = json.loads(state_path.read_text()) if state_path.exists() else {}
        jobs = public_jobs()
        # Detect mismatched saved content before sending any messages.
        for job in jobs:
            digest = hashlib.sha256(json.dumps(job,sort_keys=True).encode()).hexdigest()
            old = state.get(job["key"])
            if old and old.get("digest")!=digest:
                raise ValueError("Saved message content differs; inspect state file")
        for job in jobs:
            key = job["key"]
            digest = hashlib.sha256(json.dumps(job,sort_keys=True).encode()).hexdigest()
            old = state.get(key,{})
            if old.get("status") in ("sent","unknown"):
                print(key,old["status"])
                continue
            state[key] = {"status":"unknown","digest":digest}
            save(state)
            payload = {"chat_id":job["chat_id"],"message_thread_id":job["topic"],
                       "text":job["text"]}
            request = Request(f"https://api.telegram.org/bot{token}/sendMessage",
                data=json.dumps(payload).encode(),headers={"Content-Type":"application/json"})
            try:
                with urlopen(request,timeout=25) as response:
                    result = json.load(response)
                if result.get("ok"):
                    state[key].update(status="sent",message_id=result["result"]["message_id"])
                else:
                    state[key].update(status="failed",
                                      error=str(result.get("description","Telegram rejected"))[:200])
            except HTTPError as error:
                # Most 4xx mean the request was explicitly rejected. A server
                # error or request-timeout can still be ambiguous.
                if 400<=error.code<500 and error.code!=408:
                    state[key].update(status="failed",error=f"HTTP {error.code}")
            except (URLError,TimeoutError,OSError,ValueError):
                pass
            save(state)
            print(key,state[key]["status"])
            time.sleep(1.1)
    print("sent = confirmed; unknown = inspect manually before any resend.")

def main():
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--apply",action="store_true")
    modes.add_argument("--publish",action="store_true")
    args = parser.parse_args()
    apply() if args.apply else publish()

if __name__=="__main__":
    try:
        main()
    except ValueError as error:
        raise SystemExit(str(error))
    except Exception as error:
        raise SystemExit("Stopped: "+type(error).__name__+
                         ". Do not reset saved delivery state without checking delivery.")
