"""Personal five-day shop vouchers, separate from the archived Nyanik shop."""
from __future__ import annotations

import json
import re
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, mapped_column

from . import backend_app as core
from .advanced_features import WalletNotification
from .user_bans import BlockedUser

router = APIRouter(prefix="/api/final-lavka", tags=["Новое начало"])
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
REGISTERED = False
TTL = timedelta(days=5)
KEY = re.compile(r"[A-Za-z0-9_-]{16,64}\Z")


def offer(sku, title, kind, lk, *, rub=None, percent=None, minimum=None, stock=None):
    return dict(sku=sku,title=title,kind=kind,price=lk,offer_rub=rub,percent=percent,minimum_rub=minimum,stock=stock)


CATALOG = (
    offer("japan", "Япония", "price", 250, rub=129),
    offer("usa", "США", "price", 200, rub=65),
    offer("china", "Китай", "price", 250, rub=149),
    offer("germany", "Германия", "price", 400, rub=320),
    offer("kazakhstan", "Казахстан", "price", 350, rub=240),
    offer("moldova", "Молдова", "price", 300, rub=230),
    offer("israel", "Израиль", "price", 300, rub=180),
    offer("poland", "Польша", "price", 400, rub=330),
    offer("france", "Франция", "price", 400, rub=300),
    offer("ukraine", "Украина", "price", 350, rub=290),
    offer("usa2019", "Физ США · 2019 год", "year", 600, rub=399, stock=0),
    offer("usa2018", "Физ США · 2018 год", "year", 800, rub=499, stock=0),
    offer("usa2017", "Физ США · 2017 год", "year", 1000, rub=599, stock=0),
    *(offer("discount"+str(p), "Скидка "+str(p)+"%", "discount", lk, percent=p)
      for p,lk in ((7,100),(10,150),(15,250),(20,350),(29,500),(30,550))),
    offer("giftusa", "США в подарок", "gift", 400, minimum=200),
    offer("giftjapan", "Физ Японии в подарок", "gift", 550, minimum=300),
    offer("giftchina", "Физ Китая в подарок", "gift", 700, minimum=500),
)


class Shop(core.Base):
    __tablename__ = "final_lavka_settings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    opened: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class Product(core.Base):
    __tablename__ = "final_lavka_products"
    sku: Mapped[str] = mapped_column(String(32), primary_key=True)
    title: Mapped[str] = mapped_column(String(140), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    price: Mapped[int] = mapped_column(Integer, nullable=False)
    offer_rub: Mapped[int | None] = mapped_column(Integer)
    percent: Mapped[int | None] = mapped_column(Integer)
    minimum_rub: Mapped[int | None] = mapped_column(Integer)
    stock: Mapped[int | None] = mapped_column(Integer)
    sold: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Voucher(core.Base):
    __tablename__ = "final_lavka_vouchers"
    __table_args__ = (UniqueConstraint("telegram_id","request_key",name="uq_final_request"),
                     UniqueConstraint("telegram_id","sku",name="uq_final_user_sku"))
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(7), nullable=False, unique=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.telegram_id"), nullable=False, index=True)
    sku: Mapped[str] = mapped_column(String(32), ForeignKey("final_lavka_products.sku"), nullable=False)
    request_key: Mapped[str] = mapped_column(String(64), nullable=False)
    transaction_id: Mapped[int] = mapped_column(Integer, ForeignKey("transactions.id"), nullable=False, unique=True)
    price: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    redeemed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    order_kopecks: Mapped[int | None] = mapped_column(BigInteger)


class Buy(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    sku: str = Field(min_length=1,max_length=32)
    request_key: str = Field(min_length=16,max_length=64)


class Configure(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    sku: str
    price: int = Field(ge=1,le=1_000_000)
    stock: int | None = Field(default=None,ge=0,le=100_000)
    enabled: bool = True


class Visibility(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    opened: bool


class Redeem(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    code: str = Field(min_length=7,max_length=7)
    telegram_id: int = Field(gt=0)
    order_kopecks: int = Field(gt=0,le=100_000_000)


def utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def benefit(product):
    return {key:getattr(product,key) for key in ("sku","title","kind","offer_rub","percent","minimum_rub")}


def view(voucher, now):
    state = "redeemed" if voucher.redeemed_at else "expired" if utc(now)>=utc(voucher.expires_at) else "active"
    return dict(id=voucher.id,code=voucher.code,telegram_id=voucher.telegram_id,price=voucher.price,
                offer=json.loads(voucher.snapshot),created_at=utc(voucher.created_at).isoformat(),
                expires_at=utc(voucher.expires_at).isoformat(),status=state,
                redeemed_at=utc(voucher.redeemed_at).isoformat() if voucher.redeemed_at else None)


def seed():
    core.Base.metadata.create_all(core.engine,tables=[Shop.__table__,Product.__table__,Voucher.__table__])
    with core.SessionLocal.begin() as session:
        if not session.get(Shop,1):
            session.add(Shop(id=1,opened=False))
        for data in CATALOG:
            if not session.get(Product,data["sku"]):
                session.add(Product(**data,sold=0,enabled=True))


@router.get("/catalog")
def catalog():
    with core.SessionLocal() as session:
        settings=session.get(Shop,1)
        items=session.scalars(select(Product)).all()
        return dict(ok=True,opened=bool(settings and settings.opened),valid_days=5,
                    items=[dict(**benefit(item),price=item.price,enabled=item.enabled,stock=item.stock,sold=item.sold,
                                remaining=None if item.stock is None else max(0,item.stock-item.sold)) for item in items])


@router.get("/me")
def me(x_telegram_init_data: str=Header(default="",alias="X-Telegram-Init-Data")):
    user=core.verify_init_data(x_telegram_init_data)
    with core.SessionLocal() as session:
        profile=session.get(core.User,user["id"])
        vouchers=session.scalars(select(Voucher).where(Voucher.telegram_id==user["id"]).order_by(Voucher.id.desc())).all()
        return dict(ok=True,is_owner=core.is_owner(user["id"]),balance=profile.balance if profile else None,
                    blocked=session.get(BlockedUser,user["id"]) is not None,server_now=core.now_utc().isoformat(),
                    vouchers=[view(v,core.now_utc()) for v in vouchers])


@router.post("/buy")
def buy(payload: Buy,x_telegram_init_data: str=Header(default="",alias="X-Telegram-Init-Data")):
    telegram=core.verify_init_data(x_telegram_init_data)
    if not KEY.fullmatch(payload.request_key):
        raise HTTPException(422,"Неверный ключ покупки")
    uid=telegram["id"]
    with core.SessionLocal.begin() as session:
        # A consistent lock order prevents two simultaneous purchases from
        # spending the same balance or issuing two codes for a retried request.
        settings=session.scalar(select(Shop).where(Shop.id==1).with_for_update())
        existing=session.scalar(select(Voucher).where(Voucher.telegram_id==uid,Voucher.request_key==payload.request_key))
        if existing:
            if existing.sku!=payload.sku:
                raise HTTPException(409,"Этот ключ уже относится к другой покупке")
            return dict(ok=True,voucher=view(existing,core.now_utc()),balance=session.get(core.User,uid).balance,repeated=True)
        if not settings or not settings.opened:
            raise HTTPException(409,"Лавка пока закрыта")
        if session.get(BlockedUser,uid):
            raise HTTPException(403,"Покупки недоступны")
        product=session.scalar(select(Product).where(Product.sku==payload.sku).with_for_update())
        if not product or not product.enabled:
            raise HTTPException(404,"Предложение недоступно")
        if product.stock is not None and product.sold>=product.stock:
            raise HTTPException(409,"Промокоды закончились")
        if session.scalar(select(Voucher.id).where(Voucher.telegram_id==uid,Voucher.sku==payload.sku)):
            raise HTTPException(409,"У тебя уже есть код на это предложение")
        profile=session.scalar(select(core.User).where(core.User.telegram_id==uid).with_for_update())
        if not profile:
            raise HTTPException(409,"Сначала открой главную страницу кошелька")
        if profile.balance<product.price:
            raise HTTPException(409,"Не хватает лапкоинов")
        now=core.now_utc()
        profile.balance-=product.price
        product.sold+=1
        transaction=core.Transaction(telegram_id=uid,amount=-product.price,operation_type="final_lavka_purchase",
                                     description="Новое начало: "+product.title,created_at=now)
        session.add(transaction);session.flush()
        voucher=None
        for _ in range(12):
            code="".join(secrets.choice(ALPHABET) for _ in range(7))
            if session.scalar(select(Voucher.id).where(Voucher.code==code)):
                continue
            try:
                with session.begin_nested():
                    voucher=Voucher(code=code,telegram_id=uid,sku=product.sku,request_key=payload.request_key,
                                    transaction_id=transaction.id,price=product.price,snapshot=json.dumps(benefit(product),ensure_ascii=False),
                                    created_at=now,expires_at=now+TTL)
                    session.add(voucher);session.flush()
                break
            except IntegrityError:
                voucher=None
        if voucher is None:
            raise HTTPException(503,"Код не создан. Лапкоины не списаны, попробуй ещё раз")
        session.add(WalletNotification(telegram_id=uid,kind="final_lavka",title="Новое начало",
                    body=f"{product.title}. Твой код: {code}. Действует 5 суток. Покажи продавцу код и свой Telegram ID.",
                    is_read=False,created_at=now))
        result=dict(ok=True,voucher=view(voucher,now),balance=profile.balance,repeated=False)
    return result


@router.post("/owner/configure")
def configure(payload: Configure,x_telegram_init_data: str=Header(default="",alias="X-Telegram-Init-Data")):
    core.require_owner(core.verify_init_data(x_telegram_init_data))
    with core.SessionLocal.begin() as session:
        session.scalar(select(Shop).where(Shop.id==1).with_for_update())
        product=session.get(Product,payload.sku)
        if not product:
            raise HTTPException(404,"Предложение не найдено")
        if payload.stock is not None and payload.stock<product.sold:
            raise HTTPException(409,"Остаток не может быть меньше уже выданных кодов")
        product.price=payload.price;product.stock=payload.stock;product.enabled=payload.enabled
    return {"ok":True}


@router.post("/owner/visibility")
def visibility(payload: Visibility,x_telegram_init_data: str=Header(default="",alias="X-Telegram-Init-Data")):
    core.require_owner(core.verify_init_data(x_telegram_init_data))
    with core.SessionLocal.begin() as session:
        row=session.scalar(select(Shop).where(Shop.id==1).with_for_update())
        row.opened=payload.opened
    return {"ok":True,"opened":payload.opened}


@router.get("/owner/orders")
def orders(x_telegram_init_data: str=Header(default="",alias="X-Telegram-Init-Data")):
    core.require_owner(core.verify_init_data(x_telegram_init_data))
    with core.SessionLocal() as session:
        rows=session.execute(select(Voucher,core.User).join(core.User,core.User.telegram_id==Voucher.telegram_id)
                             .order_by(Voucher.id.desc()).limit(500)).all()
        return dict(ok=True,orders=[dict(**view(v,core.now_utc()),username=u.username) for v,u in rows])


@router.post("/owner/redeem")
def redeem(payload: Redeem,x_telegram_init_data: str=Header(default="",alias="X-Telegram-Init-Data")):
    core.require_owner(core.verify_init_data(x_telegram_init_data))
    with core.SessionLocal.begin() as session:
        voucher=session.scalar(select(Voucher).where(Voucher.code==payload.code.upper()).with_for_update())
        if not voucher:
            raise HTTPException(404,"Код не найден")
        if voucher.telegram_id!=payload.telegram_id:
            raise HTTPException(409,"Код закреплён за другим Telegram ID")
        if voucher.redeemed_at:
            return dict(ok=True,repeated=True,voucher=view(voucher,core.now_utc()))
        if utc(core.now_utc())>=utc(voucher.expires_at):
            raise HTTPException(410,"Срок действия кода истёк")
        data=json.loads(voucher.snapshot)
        if data["minimum_rub"] and payload.order_kopecks<data["minimum_rub"]*100:
            raise HTTPException(409,"Сумма покупки меньше условия подарка")
        if data["offer_rub"] and payload.order_kopecks!=data["offer_rub"]*100:
            raise HTTPException(409,"Цена аккаунта должна совпадать со специальной ценой")
        voucher.order_kopecks=payload.order_kopecks
        voucher.redeemed_at=core.now_utc()
        # Integer arithmetic rounds the final discounted price to kopecks.
        pay=(payload.order_kopecks*(100-data["percent"])+50)//100 if data["percent"] else payload.order_kopecks
        result=dict(ok=True,repeated=False,pay_kopecks=pay,voucher=view(voucher,core.now_utc()))
    return result


def register_final_lavka(app):
    global REGISTERED
    if REGISTERED:
        return
    seed();app.include_router(router);REGISTERED=True
