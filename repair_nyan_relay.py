#!/usr/bin/env python3
"""Check and restart only the Nyan Wallet Telegram relay on the bot host."""
import fcntl
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

def matches(pid, worker):
    try:
        proc = Path("/proc") / str(pid)
        if proc.stat().st_uid != os.getuid():
            return False
        args = (proc / "cmdline").read_bytes().split(b"\0")
        cwd = (proc / "cwd").resolve(strict=True)
        for arg in args[1:]:
            if not arg:
                continue
            path = Path(os.fsdecode(arg))
            if path.name != worker.name:
                continue
            if (path if path.is_absolute() else cwd / path).resolve() == worker:
                return True
    except (OSError, ValueError):
        pass
    return False

def main():
    home = Path.home()
    candidates = [home / "nyan_telegram_relay_worker.py",
                  home / "nyan-wallet/tools/nyan_telegram_relay_worker.py"]
    worker = next((p.resolve() for p in candidates if p.is_file()), None)
    envfile = home / "new_bot/.env"
    if not worker or not envfile.is_file():
        raise SystemExit("Не найден worker или ~/new_bot/.env. Ничего не изменено.")
    lock = open(home / ".nyan-relay-repair.lock", "a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    env = os.environ.copy()
    env["NYAN_WALLET_API_URL"] = "https://nyanwallet.ru"
    args = [sys.executable, "-u", str(worker), "--env-file", str(envfile)]
    print("Проверяю Telegram и очередь API без отправки сообщений.", flush=True)
    check = subprocess.run(args + ["--check"], env=env, timeout=180)
    if check.returncode:
        raise SystemExit("Проверка не прошла. Работающий отправщик не тронут.")
    pids = [int(p.name) for p in Path("/proc").iterdir()
            if p.name.isdigit() and matches(int(p.name), worker)]
    for pid in pids:
        if matches(pid, worker):
            os.kill(pid, signal.SIGTERM)
    for _ in range(30):
        if not any(matches(pid, worker) for pid in pids):
            break
        time.sleep(0.3)
    if any(matches(pid, worker) for pid in pids):
        raise SystemExit("Старый отправщик ещё работает. Новый не запущен.")
    logpath = home / "new_bot/relay.log"
    fd = os.open(logpath, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "ab", buffering=0) as log:
        process = subprocess.Popen(args, env=env, cwd=str(home),
            stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            start_new_session=True, close_fds=True)
    time.sleep(3)
    if process.poll() is not None:
        raise SystemExit("Отправщик завершился. Проверьте последние строки ~/new_bot/relay.log.")
    print("Отправщик запущен, PID", process.pid)
    print("Ожидающие сообщения будут доставляться. Журнал:", logpath)

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit("Ошибка: " + type(exc).__name__ + ": " + str(exc))
