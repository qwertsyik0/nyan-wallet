"""Issue explicitly planned wallet gifts; queue Telegram notices separately.

No application imports or startup jobs. Shop vouchers are for manual redemption
by the seller, not lapcoin promo_codes. Private plans stay on the operator host.
"""
import argparse
import json
import re
import secrets
import string
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import (BigInteger, Column, DateTime, Integer, MetaData, String,
                        Table, Text, create_engine, select, text)

metadata = MetaData()
grants = Table(
    "wallet_gift_grants", metadata,
    Column("request_id", Integer, primary_key=True),
    Column("batch", String(40), nullable=False, index=True),
    Column("user_id", BigInteger, nullable=False),
    Column("spec", Text, nullable=False),
    Column("code", String(7), unique=True),
    Column("body", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

PRIZES = {
    "discount15": "Скидка 15% на один аккаунт в Nyan Shop",
    "discount30": "Скидка 30% на один аккаунт в Nyan Shop",
    "coins250": "250 лапкоинов — уже начислены на баланс",
    "coins600": "600 лапкоинов — уже начислены на баланс",
    "usa": "Физ США в подарок при покупке аккаунта от 150 ₽",
    "usa_discount10": "Физ США в подарок при покупке аккаунта от 150 ₽ и скидка 10% на эту покупку",
    "japan90": "Аккаунт Японии по специальной цене 90 ₽",
}
ALLOWED = {
    "random": {"discount15", "coins250", "usa"},
    "improved": {"discount30", "coins600", "usa_discount10", "japan90"},
}


def tables(connection):
    m = MetaData()
    return {name: Table(name, m, autoload_with=connection) for name in (
        "spend_requests", "users", "transactions", "spend_request_meta",
        "wallet_notifications", "admin_audit")}


def issue(connection, plan, batch):
    if not plan or len({p["id"] for p in plan}) != len(plan):
        raise ValueError("Empty plan or duplicate request IDs")
    t = tables(connection)
    if connection.dialect.name == "postgresql":
        connection.execute(text("SELECT pg_advisory_xact_lock(723091129)"))
    stamp = datetime.now(timezone.utc)
    result = []
    # Lock in a consistent order. All validation/mutations share one transaction.
    for p in sorted(plan, key=lambda p: p["id"]):
        if set(p) != {"id", "uid", "type", "prize"}:
            raise ValueError("Unexpected plan fields")
        if p["prize"] not in ALLOWED.get(p["type"], set()):
            raise ValueError("Prize does not match gift type")
    for uid in sorted({p["uid"] for p in plan}):
        if connection.execute(select(t["users"].c.telegram_id).where(
                t["users"].c.telegram_id == uid).with_for_update()).first() is None:
            raise ValueError("Recipient is missing")
    for p in sorted(plan, key=lambda p: p["id"]):
        spec = json.dumps(p, sort_keys=True, ensure_ascii=False)
        existing = connection.execute(select(grants).where(
            grants.c.request_id == p["id"])).mappings().first()
        if existing:
            if existing["batch"] != batch or existing["spec"] != spec:
                raise ValueError("Gift was issued with a different plan")
            result.append(dict(existing))
            continue
        requests = t["spend_requests"]
        row = connection.execute(select(requests).where(
            requests.c.id == p["id"]).with_for_update()).mappings().one()
        title = "Случайный подарок" if p["type"] == "random" else "Улучшенный подарок"
        cost = 450 if p["type"] == "random" else 800
        if (row["telegram_id"] != p["uid"] or row["cost"] != cost
                or title not in row["reward_title"]
                or row["status"] not in ("pending", "processing")):
            raise ValueError("Request no longer matches plan: " + str(p["id"]))
        prize = p["prize"]
        coins = {"coins250": 250, "coins600": 600}.get(prize, 0)
        code = None
        if not coins:
            # Seven alphanumeric characters; uniqueness enforced in the DB.
            while True:
                candidate = "".join(secrets.choice(string.ascii_uppercase + string.digits)
                                    for _ in range(7))
                if connection.execute(select(grants.c.request_id).where(
                        grants.c.code == candidate)).first() is None:
                    code = candidate
                    break
        body = "🎁 Ваш подарок из Nyan Wallet\n\n" + PRIZES[prize]
        if code:
            body += "\n\nПромокод: " + code
            body += ("\nПредъявите продавцу до покупки и оплаты. Один раз, только для вас."
                     " Не вводите код в кошельке. С другими акциями не суммируется.")
            if prize == "usa_discount10":
                body += " Сумма покупки после скидки должна быть не меньше 150 ₽."
        if coins:
            users = t["users"]
            connection.execute(users.update().where(users.c.telegram_id == p["uid"])
                               .values(balance=users.c.balance + coins))
            connection.execute(t["transactions"].insert().values(
                telegram_id=p["uid"], amount=coins, operation_type="gift_reward",
                description="Подарок по покупке #" + str(p["id"]), created_at=stamp))
        connection.execute(requests.update().where(requests.c.id == p["id"]).values(
            status="fulfilled", processed_at=stamp))
        meta = t["spend_request_meta"]
        if connection.execute(select(meta.c.request_id).where(
                meta.c.request_id == p["id"])).first():
            connection.execute(meta.update().where(meta.c.request_id == p["id"])
                               .values(owner_comment=body, updated_at=stamp))
        else:
            connection.execute(meta.insert().values(
                request_id=p["id"], owner_comment=body, updated_at=stamp))
        connection.execute(t["wallet_notifications"].insert().values(
            telegram_id=p["uid"], kind="reward_status", title="Ваш подарок",
            body=body, is_read=False, created_at=stamp))
        record = dict(request_id=p["id"], batch=batch, user_id=p["uid"],
                      spec=spec, code=code, body=body, created_at=stamp)
        connection.execute(grants.insert().values(**record))
        connection.execute(t["admin_audit"].insert().values(
            action="gift_reward", target_telegram_id=p["uid"],
            details=json.dumps({"batch": batch, "request_id": p["id"],
                                "prize": prize, "code": code}, ensure_ascii=False),
            created_at=stamp))
        result.append(record)
    return result


def queue(connection, batch, owner):
    from sqlalchemy.dialects.postgresql import insert
    outbox = Table("telegram_relay_outbox", MetaData(), autoload_with=connection)
    rows = connection.execute(select(grants).where(grants.c.batch == batch)
                              .order_by(grants.c.request_id)).mappings().all()
    if not rows:
        raise ValueError("Batch not found; run --issue first")
    jobs = [(f"wallet-gifts:{batch}:{r['request_id']}", r["user_id"], r["body"])
            for r in rows]
    # Keep each owner copy comfortably below Telegram's message length limit.
    for i in range(0, len(rows), 3):
        body = "🎁 Копии выданных подарков\n\n" + "\n\n".join(
            "#" + str(r["request_id"]) + " | ID " + str(r["user_id"]) + "\n" + r["body"]
            for r in rows[i:i+3])
        jobs.append((f"wallet-gifts:{batch}:owner:{i//3}", owner, body))
    states = []
    for key, uid, body in jobs:
        statement = insert(outbox).values(source_key=key, chat_id=uid, body=body,
            state="pending", attempts=0, created_at=datetime.now(timezone.utc))
        connection.execute(statement.on_conflict_do_nothing(index_elements=["source_key"]))
        state = connection.execute(select(outbox.c.state).where(
            outbox.c.source_key == key)).scalar_one()
        states.append({"key": key, "state": state})
    return states


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--issue", action="store_true")
    mode.add_argument("--notify", action="store_true")
    parser.add_argument("--batch", required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9_-]{1,40}", args.batch):
        raise ValueError("Invalid batch name")
    root = Path.cwd()
    pid = subprocess.check_output(["systemctl", "show", "nyan-wallet", "-p",
                                   "MainPID", "--value"], text=True).strip()
    if pid in ("", "0"):
        raise ValueError("nyan-wallet is not running")
    runtime = dict(x.decode().split("=", 1) for x in
                   Path("/proc", pid, "environ").read_bytes().split(b"\0") if b"=" in x)
    cfg = {**dotenv_values(root / ".env"), **runtime}
    url = cfg.get("DATABASE_URL", "")
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            url = url.replace(prefix, "postgresql+psycopg://", 1)
            break
    if not url.startswith("postgresql+psycopg://"):
        raise ValueError("PostgreSQL DATABASE_URL is required")
    engine = create_engine(url)
    if args.issue:
        plan = json.load(sys.stdin)
        metadata.create_all(engine)
        with engine.begin() as connection:
            result = issue(connection, plan, args.batch)
        for r in result:
            print("#" + str(r["request_id"]) + " | ID " + str(r["user_id"]) + "\n" + r["body"] + "\n")
        print("Issued:", len(result), "Repeat runs do not credit again.")
    else:
        if not cfg.get("NYAN_TELEGRAM_RELAY_SECRET", "").strip():
            raise ValueError("Telegram relay is not enabled")
        with engine.begin() as connection:
            result = queue(connection, args.batch, int(cfg["OWNER_TELEGRAM_ID"]))
        for r in result:
            print(r["key"], r["state"])
        print("Queued for the MJ Drive worker. Pending does not mean delivered.")
    engine.dispose()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError) as error:
        raise SystemExit(str(error))
    except Exception as error:
        raise SystemExit("Operation failed: " + type(error).__name__ + "; transaction rolled back")
