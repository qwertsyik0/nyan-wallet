#!/usr/bin/env python3
"""Install a read-only, beta-restricted gift diagnostic in Nyan Wallet."""
import os
from pathlib import Path
import shutil
import tempfile

MODULE = '''
from fastapi import APIRouter, Header, HTTPException
from sqlalchemy import inspect, select
from . import backend_app as core
from . import nyan_collectibles as gifts
from . import telegram_relay as relay

router = APIRouter()

@router.get("/api/collectibles/diagnostics")
def diagnostics(x_telegram_init_data: str = Header(default="")):
    user = core.verify_init_data(x_telegram_init_data or "")
    uid = user["id"]
    if not (core.is_owner(uid) or uid == gifts.TESTER_ID):
        raise HTTPException(403, "Закрытая бета")
    result = {"relay_configured": relay.relay_enabled(), "checks": {}}
    try:
        inspector = inspect(core.engine)
        for table in ("nyan_collectible_items", "nyan_collectible_events", "telegram_relay_outbox"):
            exists = inspector.has_table(table)
            result["checks"][table] = {"exists": exists}
            if exists:
                result["checks"][table]["columns"] = [c["name"] for c in inspector.get_columns(table)]
        with core.SessionLocal() as session:
            rows = session.execute(select(gifts.events).where(
                (gifts.events.c.actor_id == uid) | (gifts.events.c.recipient_id == uid)
            ).order_by(gifts.events.c.id.desc()).limit(8)).mappings().all()
            result["events"] = []
            for row in rows:
                prefix = "collectible:" + str(row["actor_id"]) + ":" + row["operation_id"] + ":"
                notices = session.execute(select(relay.TelegramRelayMessage).where(
                    relay.TelegramRelayMessage.source_key.startswith(prefix),
                    relay.TelegramRelayMessage.chat_id == uid
                )).scalars().all()
                result["events"].append({
                    "serial": row["serial"], "kind": row["kind"],
                    "role": "sender" if row["actor_id"] == uid else "recipient",
                    "notifications": [{"state": n.state, "attempts": n.attempts,
                        "error_present": bool(n.last_error)} for n in notices]
                })
    except Exception as exc:
        result["check_error"] = type(exc).__name__
        original = getattr(exc, "orig", None)
        if original is not None:
            result["database_error"] = type(original).__name__
    return result
'''

JS = r"""
(() => {
  const tg = window.Telegram?.WebApp;
  if (!tg?.initData) return;
  const endpoint = "https://nyanwallet.ru/nyan_api.wsgi/api/collectibles/diagnostics";
  let added = false;
  function install() {
    const menu = document.querySelector(".nyan-home-more");
    if (!menu || document.getElementById("nyan-gift-diagnostics")) return false;
    fetch(endpoint, {headers: {"X-Telegram-Init-Data":tg.initData}, cache:"no-store"})
      .then(r => {
        if (!r.ok) return;
        const b = document.createElement("button");
        b.id = "nyan-gift-diagnostics";
        b.className = "nyan-home-more-button";
        b.textContent = "Проверка подарков";
        b.type = "button";
        b.onclick = async () => {
          try {
            const response = await fetch(endpoint, {headers: {"X-Telegram-Init-Data":tg.initData}, cache:"no-store"});
            const data = await response.json();
            const report = JSON.stringify(data, null, 2);
            const dialog = document.createElement("dialog");
            dialog.style.cssText = "width:85%;max-width:500px;border:0;border-radius:20px;padding:18px";
            const title = document.createElement("h3"); title.textContent = "Проверка подарков";
            const field = document.createElement("textarea");
            field.value = report; field.readOnly = true;
            field.style.cssText = "width:100%;height:230px;font-size:12px";
            const close = document.createElement("button"); close.textContent = "Закрыть";
            close.onclick = () => {dialog.close(); dialog.remove();};
            const copy = document.createElement("button"); copy.textContent = "Копировать";
            copy.onclick = async () => {field.select(); try {await navigator.clipboard.writeText(report);} catch (_) {document.execCommand("copy");}};
            dialog.append(title, field, copy, close); document.body.append(dialog); dialog.showModal();
          } catch (_) { alert("Проверка недоступна"); }
        };
        if (!document.getElementById(b.id)) menu.append(b);
      }).catch(() => {});
    return true;
  }
  if (!install()) {
    const observer = new MutationObserver(() => {if (install()) observer.disconnect();});
    observer.observe(document.body, {childList:true, subtree:true});
  }
})();
"""

def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=".gift-check-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        if path.exists():
            shutil.copymode(path, temp)
        else:
            os.chmod(temp, 0o644)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)

def main():
    home = Path.home()
    stage = home / "nyan-wallet-private/site-preparation"
    public = home / "domains/nyanwallet.ru/public_html"
    registry = stage / "server/__init__.py"
    wsgi = public / "nyan_api.wsgi"
    if not all(p.is_file() for p in (registry, wsgi, stage / "server/nyan_collectibles.py", stage / "server/telegram_relay.py", stage / "index.html", public / "index.html")):
        raise SystemExit("Не найдена установленная версия кошелька. Изменений нет.")
    reg = registry.read_text(encoding="utf-8")
    if "# NYAN_COLLECTIBLES_BETA_V1" not in reg:
        raise SystemExit("Не найдена регистрация подарков. Изменений нет.")
    marker = "# NYAN_GIFT_DIAGNOSTICS_V1"
    if marker not in reg:
        reg += "\n" + marker + "\nfrom .gift_diagnostics import router as _gift_diag_router\nbackend_app.app.include_router(_gift_diag_router)\n"
    compile(reg, str(registry), "exec")
    compile(MODULE, "gift_diagnostics.py", "exec")
    changes = {registry: reg.encode(), stage / "server/gift_diagnostics.py": MODULE.encode()}
    for root in (stage, public):
        index = root / "index.html"
        html = index.read_text(encoding="utf-8")
        tag = '<script src="./gift-diagnostics.js?v=1" defer></script>'
        if tag not in html:
            if "</body>" not in html:
                raise SystemExit("Неизвестный HTML. Изменений нет.")
            html = html.replace("</body>", tag + "\n</body>", 1)
        changes[index] = html.encode()
        changes[root / "gift-diagnostics.js"] = JS.encode()
    changes = {p:d for p,d in changes.items() if not p.exists() or p.read_bytes() != d}
    if not changes:
        print("Проверка уже установлена.")
        return
    backup = Path(tempfile.mkdtemp(prefix="gift-diagnostics-backup-", dir=home))
    old = {}
    for p in changes:
        old[p] = p.read_bytes() if p.exists() else None
        if old[p] is not None:
            dest = backup / p.relative_to(home)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dest)
    written = []
    try:
        for p, data in changes.items():
            write(p, data)
            written.append(p)
        os.utime(wsgi, None)
    except BaseException:
        for p in reversed(written):
            if old[p] is None:
                p.unlink(missing_ok=True)
            else:
                write(p, old[p])
        raise
    print("Проверка установлена. Копия:", backup)
    print("Откройте кошелёк → Ещё → Проверка подарков.")

if __name__ == "__main__":
    main()
