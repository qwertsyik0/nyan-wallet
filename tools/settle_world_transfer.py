"""Create and settle one explicitly authorized country transfer atomically."""
import argparse
import json
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path
from dotenv import dotenv_values
from sqlalchemy import MetaData, Table, create_engine, select


def settle(c, sender, recipient, amount, reason, operation, owner):
    if type(amount) is not int or not 0 < amount <= 10**15 or sender == recipient:
        raise ValueError("Invalid transfer")
    m = MetaData()
    settings, countries, requests, history, ledger, audit, notices, outbox = [
        Table(n, m, autoload_with=c) for n in (
            "nw_settings", "nw_countries", "nw_requests", "nw_request_history",
            "nw_ledger", "nw_audit", "nw_notices", "telegram_relay_outbox")]
    sid = c.execute(select(settings.c.active_season_id).where(
        settings.c.id == 1).with_for_update()).scalar_one()
    if not sid:
        raise ValueError("Current season missing")
    key = str(uuid.uuid5(uuid.NAMESPACE_URL, f"world:settlement:{sid}:{operation}"))
    old = c.execute(select(audit.c.payload).where(audit.c.operation_id == key)).scalar_one_or_none()
    if old is not None:
        data = json.loads(old)
        if (data["sender"], data["recipient"], data["amount"], data["reason"]) != (
                sender, recipient, amount, reason):
            raise ValueError("Operation key already used for a different transfer")
        return data, False
    rows = c.execute(select(countries).where(
        countries.c.season_id == sid, countries.c.name.in_([sender, recipient]))
        .order_by(countries.c.id).with_for_update()).mappings().all()
    by_name = {r["name"]: dict(r) for r in rows}
    if set(by_name) != {sender, recipient}:
        raise ValueError("Country missing")
    source, target = by_name[sender], by_name[recipient]
    if not source["player_id"] or not target["player_id"]:
        raise ValueError("Both countries must have leaders")
    if source["budget"] < amount or target["budget"] + amount > 10**15:
        raise ValueError("Insufficient budget or recipient budget limit")
    stamp = datetime.now(timezone.utc)
    effects = {"budget_delta": 0, "indicators": {},
               "recipient_id": target["id"], "transfer_amount": amount}
    rid = c.execute(requests.insert().values(
        season_id=sid, country_id=source["id"], author_id=source["player_id"],
        kind="transfer", title=f"Перевод {amount} кредитов: {sender} → {recipient}",
        body=reason, status="completed", revision=1,
        comment="Перевод выполнен организатором по согласованной оплате.",
        effects=json.dumps(effects, ensure_ascii=False), due_at="",
        created_at=stamp, updated_at=stamp)).inserted_primary_key[0]
    request = dict(c.execute(select(requests).where(requests.c.id == rid)).mappings().one())
    c.execute(history.insert().values(request_id=rid, actor_id=owner,
        body=json.dumps(request, ensure_ascii=False, default=str), created_at=stamp))
    balances = {}
    for co, delta in ((source, -amount), (target, amount)):
        balance = co["budget"] + delta
        c.execute(countries.update().where(countries.c.id == co["id"]).values(budget=balance))
        c.execute(ledger.insert().values(season_id=sid, country_id=co["id"],
            delta=delta, balance_after=balance, reason=f"Заявка #{rid}: {reason}",
            group_key=key, reversal_of=None, actor_id=owner, created_at=stamp))
        balances[co["name"]] = balance
        body = (f"NYAN WORLD\nПеревод по заявке #{rid} выполнен\n\n"
                f"{sender} → {recipient}: {amount} мировых кредитов\n"
                f"Основание: {reason}\n\nБюджет страны {co['name']}: {balance}")
        uid = int(co["player_id"])
        c.execute(notices.insert().values(user_id=uid, body=body, is_read=0, created_at=stamp))
        c.execute(outbox.insert().values(source_key=f"world-settlement:{key}:{co['id']}",
            chat_id=uid, body=body, state="pending", attempts=0, created_at=stamp))
    data = {"operation": operation, "season_id": sid, "request_id": rid,
            "sender": sender, "recipient": recipient, "amount": amount,
            "reason": reason, "balances": balances,
            "before": {source["name"]: source["budget"], target["name"]: target["budget"]}}
    c.execute(audit.insert().values(operation_id=key, actor_id=owner,
        kind="transfer_settlement", payload=json.dumps(data, ensure_ascii=False), created_at=stamp))
    return data, True


def main():
    parser = argparse.ArgumentParser()
    for arg in ("sender", "recipient", "reason", "operation"):
        parser.add_argument("--" + arg, required=True)
    parser.add_argument("--amount", type=int, required=True)
    args = parser.parse_args()
    pid = subprocess.check_output(["systemctl", "show", "nyan-wallet", "-p",
                                   "MainPID", "--value"], text=True).strip()
    if pid in ("", "0"):
        raise ValueError("nyan-wallet is not running")
    runtime = dict(x.decode().split("=", 1) for x in
        Path("/proc", pid, "environ").read_bytes().split(b"\0") if b"=" in x)
    cfg = {**dotenv_values(Path.cwd() / ".env"), **runtime}
    if not cfg.get("NYAN_TELEGRAM_RELAY_SECRET", "").strip():
        raise ValueError("Telegram relay is not configured")
    url = cfg["DATABASE_URL"]
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            url = url.replace(prefix, "postgresql+psycopg://", 1)
            break
    if not url.startswith("postgresql+psycopg://"):
        raise ValueError("PostgreSQL is required")
    engine = create_engine(url)
    with engine.begin() as c:
        result, changed = settle(c, args.sender, args.recipient, args.amount,
            args.reason, args.operation, int(cfg["OWNER_TELEGRAM_ID"]))
    engine.dispose()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print("Completed; both personal notices queued for MJ Drive." if changed
          else "Already completed. No duplicate transfer or notices.")


if __name__ == "__main__":
    try:
        main()
    except ValueError as error:
        raise SystemExit(str(error))
    except Exception as error:
        raise SystemExit("Stopped: " + type(error).__name__ + "; transaction rolled back")
