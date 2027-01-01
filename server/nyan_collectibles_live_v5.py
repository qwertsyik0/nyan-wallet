"""Public Nyan Wallet collectible gifts."""
import json
from uuid import UUID, uuid4

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import (Table, Column, BigInteger, Integer, String, Text, DateTime, Boolean,
                        UniqueConstraint, select, text, func, MetaData)
from . import backend_app as core

router = APIRouter(prefix="/api/collectibles", tags=["Collectibles beta"])
LIMIT = 30
PRICE = 50
metadata = MetaData()
items = Table("nyan_collectible_items", metadata,
    Column("serial", Integer, primary_key=True, autoincrement=False),
    Column("owner_id", BigInteger, nullable=False, index=True),
    Column("created_at", DateTime(timezone=True), nullable=False))
events = Table("nyan_collectible_events", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("serial", Integer, nullable=False, index=True),
    Column("actor_id", BigInteger, nullable=False),
    Column("recipient_id", BigInteger, nullable=False),
    Column("kind", String(16), nullable=False),
    Column("operation_id", String(36), nullable=False),
    Column("message", Text, nullable=False, default=""),
    Column("anonymous", Boolean, nullable=False, server_default=text("false")),
    Column("special_id", String(36), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("actor_id", "operation_id", name="uq_collectible_operation"))

specials = Table("nyan_collectible_specials", metadata,
    Column("special_id", String(36), primary_key=True),
    Column("owner_id", BigInteger, nullable=False, index=True),
    Column("created_at", DateTime(timezone=True), nullable=False))

class Purchase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation_id: UUID

class Transfer(Purchase):
    serial: int = Field(ge=0, le=LIMIT, strict=True)
    special_id: UUID | None = None
    recipient: str = Field(min_length=1, max_length=65)
    message: str = Field(default="", max_length=200)
    anonymous: bool = False

def authenticate(header):
    user = core.verify_init_data(header or "")
    uid = user["id"]
    return uid

def lock(session):
    # The wallet requires PostgreSQL. Serialize issuance and transfers in this beta.
    session.execute(text("SELECT pg_advisory_xact_lock(735104921)"))

def previous(session, uid, operation, kind, serial=None, recipient=None, message="", anonymous=False, special_id=None):
    row = session.execute(select(events).where(events.c.actor_id == uid,
        events.c.operation_id == str(operation))).mappings().first()
    if not row:
        return None
    if row["kind"] != kind or (serial is not None and row["serial"] != serial) or (
        recipient is not None and str(row["recipient_id"]) != recipient) or row["message"] != message or bool(row["anonymous"]) != anonymous or (row["special_id"] or None) != special_id:
        raise HTTPException(409, "Ключ операции уже использован")
    return {"ok": True, "serial": row["serial"], "repeated": True}

def resolve(session, value):
    value = value.strip()
    q = select(core.User)
    if value.isdigit():
        q = q.where(core.User.telegram_id == int(value))
    elif value.startswith("@") and len(value) > 1:
        q = q.where(func.lower(core.User.username) == value[1:].lower())
    else:
        raise HTTPException(400, "Введите Telegram ID или @username")
    matches = session.scalars(q).all()
    if len(matches) != 1:
        raise HTTPException(404, "Получатель должен открыть кошелёк")
    return matches[0].telegram_id

@router.get("/state")
def state(x_telegram_init_data: str = Header(default="")):
    uid = authenticate(x_telegram_init_data)
    with core.SessionLocal() as session:
        sold = session.scalar(select(func.count()).select_from(items))
        owned = session.execute(select(items).where(items.c.owner_id == uid)
            .order_by(items.c.serial)).mappings().all()
        special = session.execute(select(specials).where(specials.c.owner_id == uid)
            .order_by(specials.c.created_at, specials.c.special_id)).mappings().all()
        inventory = [{"serial": r["serial"], "created_at": r["created_at"].isoformat()} for r in owned]
        inventory += [{"serial": 0, "special_id": r["special_id"],
            "created_at": r["created_at"].isoformat()} for r in special]
        return {"ok": True, "price": PRICE, "is_owner": core.is_owner(uid),
            "available": sold < LIMIT, "items": inventory}

@router.post("/buy")
def buy(p: Purchase, x_telegram_init_data: str = Header(default="")):
    uid = authenticate(x_telegram_init_data)
    with core.SessionLocal.begin() as session:
        lock(session)
        old = previous(session, uid, p.operation_id, "purchase")
        if old:
            return old
        user = session.scalar(select(core.User).where(core.User.telegram_id == uid).with_for_update())
        if not user:
            raise HTTPException(404, "Сначала откройте кошелёк")
        serial = (session.scalar(select(func.max(items.c.serial))) or 0) + 1
        if serial > LIMIT:
            raise HTTPException(409, "Тираж закончился")
        # Existing owner account has an unlimited wallet balance.
        if not core.is_owner(uid):
            if user.balance < PRICE:
                raise HTTPException(409, "Недостаточно нянкоинов")
            user.balance -= PRICE
            session.add(core.Transaction(telegram_id=uid, amount=-PRICE,
                operation_type="collectible_purchase", description=f"Нянмишка #{serial:03}",
                created_at=core.now_utc()))
        now = core.now_utc()
        session.execute(items.insert().values(serial=serial, owner_id=uid, created_at=now))
        session.execute(events.insert().values(serial=serial, actor_id=uid, recipient_id=uid,
            kind="purchase", operation_id=str(p.operation_id), message="", created_at=now))
        from . import telegram_relay as relay
        if relay.relay_enabled():
            caption = f"🎉 Вы купили себе коллекционный подарок!\n🧸 Нянмишка #{serial:03}"
            envelope = "NYAN_TG_GIFT_V1:" + json.dumps({"caption": caption}, ensure_ascii=False)
            session.connection().execute(relay.TelegramRelayMessage.__table__.insert().values(
                **relay._new_message(f"collectible:{uid}:{p.operation_id}:purchase", uid, envelope)))
        return {"ok": True, "serial": serial}

@router.post("/transfer")
def transfer(p: Transfer, x_telegram_init_data: str = Header(default="")):
    uid = authenticate(x_telegram_init_data)
    with core.SessionLocal.begin() as session:
        lock(session)
        recipient = resolve(session, p.recipient)
        if recipient == uid:
            raise HTTPException(400, "Выберите другого получателя")
        special_id = str(p.special_id) if p.special_id else None
        if (p.serial == 0) != bool(special_id):
            raise HTTPException(400, "Укажите экземпляр подарка")
        old = previous(session, uid, p.operation_id, "transfer", p.serial, str(recipient),
                       p.message, p.anonymous, special_id)
        if old:
            return old
        table = specials if special_id else items
        key = (specials.c.special_id == special_id) if special_id else (items.c.serial == p.serial)
        owner = session.scalar(select(table.c.owner_id).where(key).with_for_update())
        if owner != uid:
            raise HTTPException(403, "Подарок вам не принадлежит")
        session.execute(table.update().where(key).values(owner_id=recipient))
        session.execute(events.insert().values(serial=p.serial, actor_id=uid, recipient_id=recipient,
            kind="transfer", operation_id=str(p.operation_id), message=p.message, anonymous=p.anonymous,
            special_id=special_id, created_at=core.now_utc()))
        # Queue delivery in the same transaction as the ownership change.
        from . import telegram_relay as relay
        if relay.relay_enabled():
            connection = session.connection()
            sender = session.get(core.User, uid)
            label = "Анонимный отправитель"
            if not p.anonymous and sender:
                label = ("@" + sender.username if sender.username else
                         " ".join((sender.first_name or "Пользователь").split())[:80])
            caption = (f"🎁 Вам подарили коллекционный подарок!\n"
                       f"🧸 Нянмишка #{p.serial:03}\n"
                       f"От: {label}")
            if p.message:
                caption += f"\n💌 {p.message}"
            envelope = "NYAN_TG_GIFT_V1:" + json.dumps({"caption": caption}, ensure_ascii=False)
            for target, suffix, body in (
                (recipient, "recipient", envelope),
                (uid, "sender", f"🎁 Нянмишка #{p.serial:03} передан получателю {recipient}."),
            ):
                connection.execute(relay.TelegramRelayMessage.__table__.insert().values(
                    **relay._new_message(f"collectible:{uid}:{p.operation_id}:{suffix}", target, body)))
        return {"ok": True, "serial": p.serial}

def install(app):
    # The reset and two owner grants were completed by v4. Never repeat them here.
    paths = {"/api/collectibles/state", "/api/collectibles/buy", "/api/collectibles/transfer",
             "/api/collectibles/live-check-v3", "/api/collectibles/live-check-v4",
             "/api/collectibles/live-check-v5", "/api/collectibles/diagnostics"}
    app.router.routes[:] = [r for r in app.router.routes if getattr(r, "path", "") not in paths]
    app.include_router(router)

@router.get("/live-check-v5")
def live_check(x_telegram_init_data: str = Header(default="")):
    authenticate(x_telegram_init_data)
    return {"ok": True, "version": "live-v5"}
