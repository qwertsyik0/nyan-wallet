#!/usr/bin/env python3
"""Restore only the old MJ Drive Wallet bot's migration-related settings."""
import os, re, json, signal, subprocess, time, socket
from pathlib import Path
from urllib.request import Request, urlopen
BASE=Path("/home/nyanteam/new_bot")
WALLET="https://qwertsyik0.github.io/nyan-wallet/?nyan_build=20261202-beta1"
RENDER="nyan-world-season1-20261202.onrender.com"
KEYS={"NYAN_WALLET_API","NYAN_WALLET_API_URL","NYAN_MAFIA_API_URL","NYAN_STORY_API_URL","MINI_APP_URL","NYAN_MINI_APP_URL","NYAN_TELEGRAM_RELAY_SECRET"}
def env(text):
    return {k.strip():v.strip().strip("\"'") for line in text.splitlines() for k,sep,v in [line.partition("=")] if sep and k.strip().isidentifier()}
def request(token,method,payload=None):
    req=Request("https://api.telegram.org/bot"+token+"/"+method,data=json.dumps(payload).encode() if payload is not None else None,headers={"Content-Type":"application/json"})
    with urlopen(req,timeout=25) as r:d=json.load(r)
    if not d.get("ok"):raise RuntimeError("Telegram API rejected "+method)
    return d["result"]
def pids(names):
    result=[]
    for p in Path("/proc").glob("[0-9]*"):
        try:
            args=(p/"cmdline").read_bytes().split(b"\0")
            if len(args)>1 and Path(os.fsdecode(args[1])).name in names and (p/"cwd").resolve()==BASE:
                result.append(int(p.name))
        except (OSError,ValueError):pass
    return result
def stop(names):
    old=pids(names)
    for pid in old:
        try:os.kill(pid,signal.SIGTERM)
        except ProcessLookupError:pass
    for _ in range(30):
        if not set(old)&set(pids(names)):return
        time.sleep(.5)
    raise RuntimeError("Process did not stop")
def cron_write(s):
    subprocess.run(["crontab","-"],input=s,text=True,check=True)
def write(path,s):
    tmp=path.with_name(path.name+".wallet-restore")
    tmp.write_text(s)
    tmp.chmod(0o600 if path.name==".env" else path.stat().st_mode&0o777)
    tmp.replace(path)
def main():
    if Path.cwd().resolve()!=BASE:raise RuntimeError("Run on MJ Drive, in "+str(BASE))
    os.umask(0o077)
    current=(BASE/".env").read_text()
    cfg=env(current)
    token=cfg.get("BOT_TOKEN")
    if not token:raise RuntimeError("BOT_TOKEN missing")
    # Prefer IPv6 for Telegram on this host, as in the original migration.
    oldresolve=socket.getaddrinfo
    def resolve(host,*args,**kwargs):
        rows=oldresolve(host,*args,**kwargs)
        return ([x for x in rows if x[0]==socket.AF_INET6] or rows) if host=="api.telegram.org" else rows
    socket.getaddrinfo=resolve
    bot=request(token,"getMe")
    if bot.get("username","").lower()=="nyanworld_bot":raise RuntimeError("Wrong bot: NYAN WORLD")
    candidates=[]
    for b in sorted(BASE.glob(".before-render-*"),reverse=True):
        if (b/".env").is_file():
            source=env((b/".env").read_text())
            if source.get("BOT_TOKEN")==token and not any(RENDER in source.get(k,"") for k in KEYS):candidates.append(b)
    if not candidates:raise RuntimeError("Original pre-Render backup not found")
    original=candidates[0]
    prior=env((original/".env").read_text())
    lines=[line for line in current.splitlines() if line.partition("=")[0].strip() not in KEYS]
    updates={k:prior[k] for k in KEYS if k in prior}
    updates.update(MINI_APP_URL=WALLET,NYAN_MINI_APP_URL=WALLET)
    lines += [k+"="+v for k,v in sorted(updates.items())]
    restored="\n".join(lines)+"\n"
    if RENDER in restored:raise RuntimeError("Other Render setting remains; inspect locally")
    source=(BASE/"bot.py").read_text()
    # Preserve new code and change only a literal stale URL, if present.
    source_new=source.replace("https://"+RENDER+"/",WALLET).replace("https://"+RENDER,WALLET)
    compile(source_new,"bot.py","exec")
    cr=subprocess.run(["crontab","-l"],capture_output=True,text=True)
    if cr.returncode not in (0,1):raise RuntimeError("Cannot read cron")
    cron=cr.stdout
    cron_new="\n".join(x for x in cron.splitlines() if "# nyan-render-relay" not in x)+"\n"
    backup=BASE/(".wallet-restore-"+time.strftime("%Y%m%d-%H%M%S")+"-"+str(os.getpid()))
    backup.mkdir(mode=0o700)
    for name,value in [(".env",current),("bot.py",source),("crontab.txt",cron)]:(backup/name).write_text(value)
    try:
        cron_write(cron_new)
        stop({"render_relay_watchdog.py","render_relay_worker.py"})
        stop({"bot.py"})
        write(BASE/".env",restored)
        if source_new!=source:write(BASE/"bot.py",source_new)
        subprocess.run(["bash",str(BASE/"keep_bot_alive.sh")],cwd=BASE,check=True,timeout=45)
        for _ in range(15):
            if pids({"bot.py"}):break
            time.sleep(1)
        else:raise RuntimeError("Wallet bot did not start")
        for chat,title in [(None,"Nyan Wallet"),(6289461565,"Управлять")]:
            p={"menu_button":{"type":"web_app","text":title,"web_app":{"url":WALLET}}}
            if chat is not None:p["chat_id"]=chat
            request(token,"setChatMenuButton",p)
        actual=request(token,"getChatMenuButton",{})
        if actual.get("web_app",{}).get("url")!=WALLET:raise RuntimeError("Menu verification failed")
    except BaseException:
        print("Restoring settings from private backup",backup)
        stop({"bot.py"})
        write(BASE/".env",current)
        write(BASE/"bot.py",source)
        cron_write(cron)
        subprocess.run(["bash",str(BASE/"keep_bot_alive.sh")],cwd=BASE,check=False,timeout=45)
        raise
    print("WALLET_BOT_RESTORED @"+bot["username"])
    print("MENU_URL",WALLET)
    print("Original Wallet API settings restored; Render relay stopped")
    print("Backup:",backup)
    print("Send a new /start and inspect the new message, not old buttons.")
if __name__=="__main__":
    try:main()
    except Exception as e:raise SystemExit("Stopped: "+type(e).__name__+" (details withheld to protect secrets)")
