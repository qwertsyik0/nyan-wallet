#!/usr/bin/env python3
"""Fill placeholder World leader names; player assignments and finances stay intact."""
import os,sys,subprocess
from pathlib import Path

LEADERS={
 "Россия":"Владимир Путин","США":"Дональд Трамп",
 "Китай":"Си Цзиньпин","Франция":"Эмманюэль Макрон",
 "Германия":"Фридрих Мерц","Великобритания":"Энди Бёрнем",
 "Турция":"Реджеп Тайип Эрдоган","Северная Корея":"Ким Чен Ын",
 "КНДР":"Ким Чен Ын","Польша":"Кароль Навроцкий",
 "Украина":"Владимир Зеленский","Казахстан":"Касым-Жомарт Токаев",
 "Израиль":"Биньямин Нетаньяху","Нидерланды":"Роб Йеттен",
 "Молдова":"Майя Санду","Таиланд":"Анутин Чанвиракун",
 "Иран":"Масуд Пезешкиан","Эстония":"Юлле Мадизе",
 "Финляндия":"Александр Стубб","Япония":"Санаэ Такаити",
 "Южная Корея":"Ли Чжэ Мён","Монголия":"Ухнаагийн Хурэлсух",
 "Бельгия":"Барт Де Вевер","Латвия":"Эдгарс Ринкевичс",
 "Италия":"Джорджа Мелони","Сербия":"Ана Брнабич"
}
# The named role for Serbia is Acting President; Iran uses the President,
# while Japan, Israel, Netherlands, Belgium, Italy, UK and Thailand use PMs.
VERIFIED_DATE="2026-11-29"
SOURCES={
 "Япония":"https://japan.kantei.go.jp/105/meibo/index.html",
 "Южная Корея":"https://en.president.go.kr/president",
 "Монголия":"https://president.mn/en/president-khurelsukh/",
 "Бельгия":"https://premier.be/en/biography",
 "Латвия":"https://www.president.lv/en/president-latvia-edgars-rinkevics",
 "Италия":"https://governo.it/il-presidente",
 "Сербия":"https://www.srbija.gov.rs/vest/en/288494",
 "Эстония":"https://president.ee/en/ulle-madise",
 "Нидерланды":"https://www.government.nl/government/members-of-cabinet/rob-jetten",
 "Финляндия":"https://www.presidentti.fi/en/curriculum-vitae/cai-goran-alexander-stubb/",
 "Молдова":"https://presedinte.md/eng/",
 "Таиланд":"https://www.thaigov.go.th/en/cabinet/prime-minister",
 "Иран":"https://www.un.org/dgacm/sites/www.un.org.dgacm/files/Documents_Protocol/hspmfmlist.pdf",
 "Казахстан":"https://www.akorda.kz/en",
 "Израиль":"https://www.gov.il/en/departments/prime_ministers_office",
 "Украина":"https://president.gov.ua/en",
 "Великобритания":"https://www.gov.uk/government/ministers/prime-minister",
 "Германия":"https://www.bundesregierung.de/breg-de/bundesregierung/bundeskabinett/friedrich-merz-2342660",
 "Польша":"https://www.prezydent.pl/prezydent/biografia"
}
PLACEHOLDERS={"","не назначен","не назначено","не указан","не указано","не определён","не определен","не назначена","не указана"}
def placeholder(value):
    return " ".join((value or "").strip().casefold().split()) in PLACEHOLDERS

def main():
    def service(k):
        return subprocess.check_output(["systemctl","show","nyan-wallet","-p",k,"--value"],text=True,stderr=subprocess.DEVNULL).strip()
    try:
        root=Path(service("WorkingDirectory"));pid=service("MainPID")
    except Exception:
        raise SystemExit("Run on root@qwertsyik, not the bot host.")
    if not root.is_absolute() or pid in ("","0"):
        raise SystemExit("Wallet service is not running")
    if os.environ.get("NYAN_FILL_LEADERS_WORKER")!="1":
        python=next((root/d/"bin/python" for d in (".venv","venv") if (root/d/"bin/python").is_file()),Path(sys.executable))
        raise SystemExit(subprocess.run([str(python),str(Path(__file__).resolve())],env=dict(os.environ,NYAN_FILL_LEADERS_WORKER="1")).returncode)
    import json,uuid
    from datetime import datetime,timezone
    from dotenv import dotenv_values
    from sqlalchemy import create_engine,MetaData,Table,select
    runtime=dict(x.decode().split("=",1) for x in Path("/proc/"+pid+"/environ").read_bytes().split(b"\0") if b"=" in x)
    cfg={**dotenv_values(root/".env"),**runtime}
    url=cfg.get("DATABASE_URL")
    if not url:raise SystemExit("DATABASE_URL missing")
    for prefix in ("postgres://","postgresql://"):
        if url.startswith(prefix):url=url.replace(prefix,"postgresql+psycopg://",1);break
    engine=create_engine(url)
    if engine.dialect.name!="postgresql":raise SystemExit("PostgreSQL required")
    meta=MetaData()
    def t(n):return Table(n,meta,autoload_with=engine)
    settings=t("nw_settings");countries=t("nw_countries");audit=t("nw_audit")
    report=[]
    with engine.begin() as c:
        sid=c.execute(select(settings.c.active_season_id).where(settings.c.id==1).with_for_update()).scalar_one()
        if not sid:raise RuntimeError("No current season")
        rows=c.execute(select(countries).where(countries.c.season_id==sid).order_by(countries.c.id).with_for_update()).mappings().all()
        for row in rows:
            co=dict(row)
            if not placeholder(co["leader"]):
                report.append(co["name"]+": unchanged ("+co["leader"]+")");continue
            name=co["name"].strip()
            leader=LEADERS.get(name)
            if not leader:
                report.append(name+": unknown country, not changed");continue
            c.execute(countries.update().where(countries.c.id==co["id"]).values(leader=leader))
            values={k:co[k] for k in ("id","season_id","name","player_id","income","expense","debt","frozen","notes")}
            values.update(leader=leader,opening_budget=0,
                          indicators=json.loads(co["indicators"]))
            values["leader_before"]=co["leader"]
            values["verified_date"]=VERIFIED_DATE
            values["source"]=SOURCES.get(name,"")
            c.execute(audit.insert().values(
                operation_id=str(uuid.uuid4()),actor_id=6289461565,kind="country",
                payload=json.dumps(values,ensure_ascii=False),created_at=datetime.now(timezone.utc)))
            report.append(name+": "+leader)
    engine.dispose()
    print("\n".join(report))
    print("Only placeholder leader names were updated. Player IDs and budgets unchanged.")

if __name__=="__main__":main()
