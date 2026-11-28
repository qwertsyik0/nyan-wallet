#!/usr/bin/env python3
"""Add seven free World countries without modifying existing ones."""
import os,sys,subprocess
from pathlib import Path

def main():
    def service(k):
        return subprocess.check_output(["systemctl","show","nyan-wallet","-p",k,"--value"],text=True,stderr=subprocess.DEVNULL).strip()
    root=Path(service("WorkingDirectory"));pid=service("MainPID")
    if not root.is_absolute() or pid in ("","0"):
        raise SystemExit("Run on the active Wallet VPS as root.")
    if os.environ.get("NYAN_SEED_29_WORKER")!="1":
        python=next((root/d/"bin/python" for d in (".venv","venv") if (root/d/"bin/python").is_file()),Path(sys.executable))
        raise SystemExit(subprocess.run([str(python),str(Path(__file__).resolve())],env=dict(os.environ,NYAN_SEED_29_WORKER="1")).returncode)
    import json,uuid
    from datetime import datetime,timezone
    from dotenv import dotenv_values
    from sqlalchemy import create_engine,MetaData,Table,select
    runtime=dict(x.decode().split("=",1) for x in Path("/proc/"+pid+"/environ").read_bytes().split(b"\0") if b"=" in x)
    cfg={**dotenv_values(root/".env"),**runtime}
    url=cfg.get("DATABASE_URL")
    if not url:raise SystemExit("DATABASE_URL not found")
    for prefix in ("postgres://","postgresql://"):
        if url.startswith(prefix):url=url.replace(prefix,"postgresql+psycopg://",1);break
    engine=create_engine(url)
    if engine.dialect.name!="postgresql":raise SystemExit("PostgreSQL required")
    m=MetaData()
    def t(n):return Table(n,m,autoload_with=engine)
    settings=t("nw_settings");seasons=t("nw_seasons");countries=t("nw_countries");ledger=t("nw_ledger");audit=t("nw_audit")
    items=[
        ("Япония",14000,1900,1500,(80,85,60,90),"Промышленность, электроника, машиностроение и морская торговля."),
        ("Южная Корея",12500,1700,1350,(75,85,60,85),"Электроника, судостроение, автомобилестроение и технологии."),
        ("Монголия",6500,850,650,(70,45,50,45),"Горнодобывающая промышленность, животноводство и транзит."),
        ("Бельгия",11000,1450,1150,(80,80,65,85),"Порты, логистика, химическая промышленность и торговля."),
        ("Латвия",7500,950,750,(75,60,55,65),"Порты, перевозки, деревообработка и сельское хозяйство."),
        ("Италия",12500,1650,1350,(70,80,60,80),"Машиностроение, производство, туризм и пищевая промышленность."),
        ("Сербия",8000,1000,800,(65,55,60,60),"Промышленность, сельское хозяйство, энергетика и транспорт.")]
    report=[]
    with engine.begin() as c:
        sid=c.execute(select(settings.c.active_season_id).where(settings.c.id==1).with_for_update()).scalar_one()
        if not sid:raise RuntimeError("No active season selected")
        se=c.execute(select(seasons).where(seasons.c.id==sid).with_for_update()).mappings().one()
        if se["status"]=="finished":raise RuntimeError("Season finished")
        existing={x.strip().casefold() for x in c.execute(select(countries.c.name).where(countries.c.season_id==sid)).scalars()}
        for name,budget,income,expense,values,notes in items:
            if name.casefold() in existing:
                report.append(name+": already exists, unchanged");continue
            key=str(uuid.uuid5(uuid.NAMESPACE_URL,f"nyan-world:add-country:20261129:{sid}:{name}"))
            if c.execute(select(audit.c.id).where(audit.c.operation_id==key)).first():
                raise RuntimeError("Country missing despite existing creation audit: "+name)
            indicators=dict(zip(("стабильность","экономика","энергетика","инфраструктура"),values))
            now=datetime.now(timezone.utc)
            data=dict(season_id=sid,name=name,leader="Не назначен",player_id=None,income=income,expense=expense,debt=0,frozen=0,indicators=json.dumps(indicators,ensure_ascii=False),notes=notes+"\n\nСтартовые показатели условные и используются для игрового баланса.")
            cid=c.execute(countries.insert().values(budget=budget,**data)).inserted_primary_key[0]
            c.execute(ledger.insert().values(season_id=sid,country_id=cid,delta=budget,balance_after=budget,reason="Стартовый бюджет",group_key=key,reversal_of=None,actor_id=6289461565,created_at=now))
            payload=dict(data,id=cid,opening_budget=budget,indicators=indicators)
            c.execute(audit.insert().values(operation_id=key,actor_id=6289461565,kind="country",payload=json.dumps(payload,ensure_ascii=False),created_at=now))
            existing.add(name.casefold())
            report.append(name+": created; budget "+str(budget)+", income "+str(income)+", expense "+str(expense))
    engine.dispose()
    print("\n".join(report))

if __name__=="__main__":main()
