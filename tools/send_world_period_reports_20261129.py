#!/usr/bin/env python3
"""Send stored period reports without changing balances."""
import os,sys,json,uuid,fcntl,subprocess
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError

def main():
    def service(k):
        return subprocess.check_output(["systemctl","show","nyan-wallet","-p",k,"--value"],text=True,stderr=subprocess.DEVNULL).strip()
    try:
        root=Path(service("WorkingDirectory"));pid=service("MainPID")
    except Exception:
        raise SystemExit("Run on root@qwertsyik (Wallet VPS), not mjodgiver.")
    if not root.is_absolute() or pid in ("","0"):
        raise SystemExit("Wallet service is not running. Run on root@qwertsyik.")
    if os.environ.get("NYAN_REPORT_WORKER")!="1":
        python=next((root/d/"bin/python" for d in (".venv","venv") if (root/d/"bin/python").is_file()),Path(sys.executable))
        raise SystemExit(subprocess.run([str(python),str(Path(__file__).resolve())],env=dict(os.environ,NYAN_REPORT_WORKER="1")).returncode)
    from dotenv import dotenv_values
    from sqlalchemy import create_engine,text
    runtime=dict(x.decode().split("=",1) for x in Path("/proc/"+pid+"/environ").read_bytes().split(b"\0") if b"=" in x)
    cfg={**dotenv_values(root/".env"),**runtime}
    token=next((cfg[k] for k in ("BOT_TOKEN","TELEGRAM_BOT_TOKEN","TOKEN") if cfg.get(k)),None)
    if not token:
        raise SystemExit("Bot token not found on Wallet server. Nothing sent.")
    def api(method,data):
        request=Request("https://api.telegram.org/bot"+token+"/"+method,
            data=json.dumps(data).encode(),headers={"Content-Type":"application/json"})
        with urlopen(request,timeout=40) as response:
            result=json.load(response)
        if not result.get("ok"):
            raise RuntimeError("Telegram rejected request")
        return result["result"]
    try:
        me=api("getMe",{})
    except Exception:
        raise SystemExit("Bot connection check failed. Nothing sent.")
    if me.get("username","").lower()!="nyancash_bot":
        raise SystemExit("Unexpected bot. Nothing sent.")
    url=cfg.get("DATABASE_URL")
    if not url:
        raise SystemExit("DATABASE_URL missing")
    for prefix in ("postgres://","postgresql://"):
        if url.startswith(prefix):
            url=url.replace(prefix,"postgresql+psycopg://",1);break
    engine=create_engine(url)
    with engine.connect() as c:
        c.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
        sid=c.execute(text("SELECT active_season_id FROM nw_settings WHERE id=1")).scalar_one()
        batch=str(uuid.uuid5(uuid.NAMESPACE_URL,f"nyan-world:daily-period:2026-11-28:2026-11-29:{sid}"))
        payload=c.execute(text("SELECT payload FROM nw_audit WHERE operation_id=:key AND kind='cycle_batch'"),{"key":batch}).scalar_one_or_none()
        if payload is None:
            raise SystemExit("Completed period 28-29 November not found. Nothing sent.")
        reports=json.loads(payload).get("report",[])
        players={r["id"]:r["player_id"] for r in c.execute(text("SELECT id,player_id FROM nw_countries WHERE season_id=:sid"),{"sid":sid}).mappings()}
    engine.dispose()
    path=root/".world-personal-period-20261128-20261129.json"
    lock=path.with_suffix(".lock").open("a");fcntl.flock(lock,fcntl.LOCK_EX)
    state=json.loads(path.read_text()) if path.exists() else {}
    def save():
        tmp=path.with_suffix(".tmp");tmp.write_text(json.dumps(state));tmp.replace(path)
    for r in reports:
        uid=players.get(r["country_id"])
        if not uid:continue
        key=f"{batch}:{r['country_id']}:{uid}"
        previous=state.get(key,{}).get("status")
        if previous in ("sent","sending"):
            print(r["country"]+": "+("already sent" if previous=="sent" else "delivery unknown; check manually"));continue
        message=(
            "NYAN WORLD\nЛичный отчёт за 28–29 ноября 2026\n\n"
            "Страна: "+r["country"]+
            "\nДоход: "+str(r["income"])+" кредитов"+
            "\nРасход: "+str(r["expense"])+" кредитов"+
            "\nИтог: "+format(r["delta"],"+d")+" кредитов"+
            "\nКазна после расчёта: "+str(r["balance_after"])+" кредитов"+
            "\n\nУказаны суммы на момент расчёта. Более поздние операции сюда не входят.")
        state[key]={"status":"sending"};save()
        try:
            result=api("sendMessage",{"chat_id":uid,"text":message})
        except HTTPError as e:
            if e.code<500:state[key]={"status":"failed"};save()
            try:description=json.loads(e.read()).get("description","Telegram error")
            except Exception:description="Telegram error"
            print(r["country"]+": "+description);continue
        except Exception:
            print(r["country"]+": delivery unknown; check manually");continue
        state[key]={"status":"sent","message_id":result["message_id"]};save()
        print(r["country"]+": sent")

if __name__=="__main__":
    main()
