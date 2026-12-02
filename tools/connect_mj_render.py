"""Switch the existing MJ Drive bot to the restored Render API, preserving state."""
import hashlib
import hmac
import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.request import Request, urlopen

API = "https://nyan-world-season1-20261202.onrender.com"
BASE = Path("/home/nyanteam/new_bot")
WORKER_REF = "41a17281b6af52b5f9117bd3596f5868a45e54b6"


def read_env(text):
    result = {}
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip().isidentifier():
            result[key.strip()] = value.strip().strip("\"'")
    return result


def json_request(url, data=None, headers=None):
    request = Request(url, headers=headers or {},
                      data=json.dumps(data).encode() if data is not None else None)
    if data is not None:
        request.add_header("Content-Type", "application/json")
    with urlopen(request, timeout=90) as response:
        result = json.load(response)
    if not result.get("ok"):
        raise RuntimeError("Connection check failed")
    return result


def bot_processes():
    result = []
    for process in Path("/proc").glob("[0-9]*"):
        try:
            args = (process / "cmdline").read_bytes().split(b"\0")
            if len(args) > 1 and args[1].decode() in (str(BASE / "bot.py"), "bot.py"):
                if (process / "cwd").resolve() == BASE:
                    result.append(int(process.name))
        except (OSError, UnicodeError):
            pass
    return result


def main():
    if Path.cwd().resolve() != BASE or not (BASE / "venv/bin/python").is_file():
        raise RuntimeError("Run in /home/nyanteam/new_bot on MJ Drive")
    os.umask(0o077)
    original_resolve = socket.getaddrinfo
    def resolve(host, port, family=0, type=0, proto=0, flags=0):
        answers = original_resolve(host, port, family, type, proto, flags)
        if host == "api.telegram.org":
            ipv6 = [item for item in answers if item[0] == socket.AF_INET6]
            if ipv6:
                return ipv6
        return answers
    socket.getaddrinfo = resolve
    before = (BASE / ".env").read_text()
    cfg = read_env(before)
    token = cfg.get("BOT_TOKEN", "")
    if not token:
        raise RuntimeError("BOT_TOKEN missing")
    secret = hmac.new(token.encode(), b"nyan-render-relay-20261202", hashlib.sha256).hexdigest()
    # This route is absent in migration-only mode. No local changes until the
    # new API and authenticated delivery queue both answer successfully.
    json_request(API + "/api/health")
    json_request(API + "/api/internal/telegram-relay/status", headers={"X-Nyan-Relay-Secret": secret})
    worker_url = ("https://raw.githubusercontent.com/qwertsyik0/nyan-wallet/" + WORKER_REF
                  + "/tools/nyan_telegram_relay_worker.py")
    with urlopen(worker_url, timeout=30) as response:
        worker = response.read().decode()
    compile(worker, "render_relay_worker.py", "exec")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = BASE / (".before-render-" + stamp)
    backup.mkdir(mode=0o700)
    (backup / ".env").write_text(before)
    bot_source = (BASE / "bot.py").read_text()
    (backup / "bot.py").write_text(bot_source)
    current_cron = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
    if current_cron.returncode not in (0, 1):
        raise RuntimeError("Cannot inspect scheduled jobs")
    (backup / "crontab.txt").write_text(current_cron.stdout)
    updates = {"NYAN_WALLET_API": API, "NYAN_WALLET_API_URL": API,
               "NYAN_MAFIA_API_URL": API, "NYAN_STORY_API_URL": API,
               "MINI_APP_URL": API + "/", "NYAN_MINI_APP_URL": API + "/",
               "NYAN_TELEGRAM_RELAY_SECRET": secret}
    lines = [line for line in before.splitlines()
             if line.partition("=")[0].strip() not in updates]
    lines += [key + "=" + value for key, value in updates.items()]
    temp = BASE / ".env.render-new"
    temp.write_text("\n".join(lines) + "\n")
    temp.chmod(0o600)
    temp.replace(BASE / ".env")
    os.environ.update(updates)
    # Do not discard Telegram updates accumulated during the brief restart.
    changed = bot_source.replace("drop_pending_updates=True", "drop_pending_updates=False")
    compile(changed, "bot.py", "exec")
    (BASE / "bot.py").write_text(changed)
    (BASE / "render_relay_worker.py").write_text(worker)
    watchdog = '''import fcntl, subprocess
from pathlib import Path
b=Path('/home/nyanteam/new_bot')
with (b/'.render-relay.lock').open('a') as lock:
 try: fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
 except BlockingIOError: raise SystemExit(0)
 subprocess.run([str(b/'venv/bin/python'),str(b/'render_relay_worker.py'),'--env-file',str(b/'.env')],cwd=b)
'''
    (BASE / "render_relay_watchdog.py").write_text(watchdog)
    cron = [line for line in current_cron.stdout.splitlines() if "# nyan-render-relay" not in line]
    cron.append("* * * * * /home/nyanteam/new_bot/venv/bin/python /home/nyanteam/new_bot/render_relay_watchdog.py >> /home/nyanteam/new_bot/render-relay.log 2>&1 # nyan-render-relay")
    subprocess.run(["crontab", "-"], input="\n".join(cron) + "\n", text=True, check=True)
    old_pids = bot_processes()
    for pid in old_pids:
        try: os.kill(pid, signal.SIGTERM)
        except ProcessLookupError: pass
    for _ in range(30):
        if not any(pid in bot_processes() for pid in old_pids): break
        time.sleep(0.5)
    else:
        raise RuntimeError("Bot did not stop; do not start a second poller")
    subprocess.run(["bash", str(BASE / "keep_bot_alive.sh")], check=True, cwd=BASE)
    with (BASE / "render-relay.log").open("ab") as log:
        subprocess.Popen([str(BASE / "venv/bin/python"), str(BASE / "render_relay_watchdog.py")],
                         cwd=BASE, stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True)
    for chat_id, title in ((None, "Nyan Wallet"), (int(cfg["OWNER_TELEGRAM_ID"]), "Управлять")):
        payload = {"menu_button": {"type": "web_app", "text": title,
                   "web_app": {"url": API + "/?nyan_build=render20261202"}}}
        if chat_id is not None: payload["chat_id"] = chat_id
        json_request("https://api.telegram.org/bot" + token + "/setChatMenuButton", payload)
    print("Connected bot and notification relay to Render. Private backup:", backup)
    print("Bot processes:", len(bot_processes()))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # URL errors can contain credentials. Never print exception URLs.
        raise SystemExit("Connection did not finish: " + type(error).__name__ + ". Check service status; no databases were deleted.")
