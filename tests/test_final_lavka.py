"""Isolated shop tests. No production credentials, database or Telegram calls."""
import ast
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import types
import unittest
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, HTTPException
from sqlalchemy import BigInteger, Boolean, Column, DateTime, Integer, String, Text, create_engine, func, select
from sqlalchemy.orm import declarative_base, sessionmaker

ROOT = Path(__file__).resolve().parents[1]
Base = declarative_base()

class User(Base):
    __tablename__ = "users"
    telegram_id = Column(BigInteger, primary_key=True)
    balance = Column(Integer, nullable=False, default=0)
    username = Column(String, nullable=True)

class Transaction(Base):
    __tablename__ = "transactions"
    id = Column(Integer, primary_key=True, autoincrement=True)
    telegram_id = Column(BigInteger)
    amount = Column(Integer)
    operation_type = Column(String)
    description = Column(Text)
    created_at = Column(DateTime(timezone=True))

class Notification(Base):
    __tablename__ = "wallet_notifications_test"
    id = Column(Integer, primary_key=True, autoincrement=True)
    telegram_id = Column(BigInteger)
    kind = Column(String)
    title = Column(String)
    body = Column(Text)
    is_read = Column(Boolean)
    created_at = Column(DateTime(timezone=True))

class BlockedUser(Base):
    __tablename__ = "blocked_users_test"
    telegram_id = Column(BigInteger, primary_key=True)

package = types.ModuleType("server")
package.__path__ = [str(ROOT / "server")]
sys.modules["server"] = package
core = types.ModuleType("server.backend_app")
core.Base = Base
core.User = User
core.Transaction = Transaction
core.now_utc = lambda: datetime.now(timezone.utc)
core.apply_telegram_profile = lambda *args: None
core.is_owner = lambda user_id: user_id == 1

def verify(raw):
    if raw not in ("test-signed", "test-owner"):
        raise HTTPException(status_code=401, detail="Invalid test signature")
    return {"id": 1 if raw == "test-owner" else 42}

core.verify_init_data = verify
core.require_owner = lambda user: None if user["id"] == 1 else (_ for _ in ()).throw(HTTPException(status_code=403))
sys.modules["server.backend_app"] = core
advanced = types.ModuleType("server.advanced_features")
advanced.WalletNotification = Notification
sys.modules[advanced.__name__] = advanced
bans = types.ModuleType("server.user_bans")
bans.BlockedUser = BlockedUser
sys.modules[bans.__name__] = bans
spec = importlib.util.spec_from_file_location("server.final_lavka", ROOT / "server/final_lavka.py")
shop = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = shop
spec.loader.exec_module(shop)

from unittest.mock import patch


class VoucherShop(unittest.TestCase):
    def setUp(self):
        core.engine=create_engine("sqlite:///:memory:")
        core.SessionLocal=sessionmaker(bind=core.engine,expire_on_commit=False)
        Base.metadata.create_all(core.engine);shop.seed()
        with core.SessionLocal.begin() as s:
            s.add_all([User(telegram_id=42,balance=10000),User(telegram_id=1,balance=10000)])
            s.get(shop.Shop,1).opened=True

    def tearDown(self):
        core.engine.dispose()

    def buy(self,sku="usa",key="purchase_request_00000001"):
        return shop.buy(shop.Buy(sku=sku,request_key=key),"test-signed")

    def balance(self):
        with core.SessionLocal() as s:
            return s.get(User,42).balance,s.scalar(select(func.count()).select_from(Transaction))

    def redeem(self,code,uid=42,amount=6500):
        return shop.redeem(shop.Redeem(code=code,telegram_id=uid,order_kopecks=amount),"test-owner")

    def test_exact_catalog_and_no_invented_rare_stock(self):
        data=shop.catalog();self.assertEqual(len(data["items"]),22)
        bysku={p["sku"]:p for p in data["items"]}
        self.assertEqual([bysku[k]["offer_rub"] for k in ("japan","usa","china")],[129,65,149])
        self.assertEqual(sorted(p["percent"] for p in data["items"] if p["kind"]=="discount"),[7,10,15,20,29,30])
        self.assertEqual(bysku["usa2017"]["remaining"],0)
        self.assertEqual(bysku["giftusa"]["minimum_rub"],200)
        self.assertNotIn("vouchers",data)

    def test_personal_unique_code_and_exact_five_days(self):
        result=self.buy();v=result["voucher"]
        self.assertRegex(v["code"],r"^[A-HJ-NP-Z2-9]{7}$")
        self.assertEqual(v["telegram_id"],42)
        self.assertEqual(datetime.fromisoformat(v["expires_at"])-datetime.fromisoformat(v["created_at"]),timedelta(days=5))
        self.assertEqual(self.balance(),(9800,1))
        self.assertEqual(result["balance"],9800)

    def test_replay_survives_closed_shop_without_second_debit(self):
        first=self.buy()
        with core.SessionLocal.begin() as s:s.get(shop.Shop,1).opened=False
        again=self.buy()
        self.assertTrue(again["repeated"]);self.assertEqual(first["voucher"]["code"],again["voucher"]["code"])
        self.assertEqual(self.balance(),(9800,1))

    def test_same_key_cannot_change_sku(self):
        self.buy()
        with self.assertRaises(HTTPException):self.buy("japan")
        self.assertEqual(self.balance(),(9800,1))

    def test_new_request_cannot_buy_same_offer_twice(self):
        self.buy()
        with self.assertRaises(HTTPException):self.buy(key="another_request_00000002")
        self.assertEqual(self.balance(),(9800,1))

    def test_out_of_stock_closed_blocked_and_insufficient_roll_back(self):
        with self.assertRaises(HTTPException):self.buy("usa2017")
        with core.SessionLocal.begin() as s:s.get(shop.Shop,1).opened=False
        with self.assertRaises(HTTPException):self.buy()
        with core.SessionLocal.begin() as s:s.get(shop.Shop,1).opened=True;s.add(BlockedUser(telegram_id=42))
        with self.assertRaises(HTTPException):self.buy()
        with core.SessionLocal.begin() as s:s.delete(s.get(BlockedUser,42));s.get(User,42).balance=1
        with self.assertRaises(HTTPException):self.buy()
        self.assertEqual(self.balance(),(1,0))

    def test_collision_retries_and_exhaustion_restores_everything(self):
        with patch.object(shop.secrets,"choice",return_value="A"):first=self.buy()
        self.assertEqual(first["voucher"]["code"],"AAAAAAA")
        with patch.object(shop.secrets,"choice",return_value="A"):
            with self.assertRaises(HTTPException):self.buy("japan","second_request_0000002")
        self.assertEqual(self.balance(),(9800,1))
        with core.SessionLocal() as s:
            self.assertEqual(s.get(shop.Product,"japan").sold,0)
            self.assertEqual(s.scalar(select(func.count()).select_from(shop.Voucher)),1)

    def test_redemption_is_personal_and_owner_only(self):
        v=self.buy()["voucher"]
        with self.assertRaises(HTTPException):self.redeem(v["code"],uid=1)
        with self.assertRaises(HTTPException):
            shop.redeem(shop.Redeem(code=v["code"],telegram_id=42,order_kopecks=6500),"test-signed")
        self.assertFalse(self.redeem(v["code"])["repeated"])
        self.assertTrue(self.redeem(v["code"])["repeated"])
        self.assertEqual(self.balance(),(9800,1))

    def test_expiry_boundary_is_enforced_by_server(self):
        v=self.buy()["voucher"];end=datetime.fromisoformat(v["expires_at"])
        with patch.object(core,"now_utc",return_value=end):
            with self.assertRaises(HTTPException) as e:self.redeem(v["code"])
            self.assertEqual(e.exception.status_code,410)

    def test_gift_threshold_and_discount_math(self):
        gift=self.buy("giftusa")["voucher"]
        with self.assertRaises(HTTPException):self.redeem(gift["code"],amount=19999)
        self.assertEqual(self.redeem(gift["code"],amount=20000)["pay_kopecks"],20000)
        discount=self.buy("discount29","discount_request_000002")["voucher"]
        self.assertEqual(self.redeem(discount["code"],amount=12900)["pay_kopecks"],9159)

    def test_existing_offer_snapshot_and_seed_are_preserved(self):
        v=self.buy()["voucher"]
        with core.SessionLocal.begin() as s:
            item=s.get(shop.Product,"usa");item.title="Changed";item.offer_rub=100;item.price=500
        shop.seed()
        self.assertEqual(self.redeem(v["code"],amount=6500)["voucher"]["offer"]["offer_rub"],65)
        self.assertEqual(self.balance(),(9800,1))

    def test_codes_are_not_in_catalog_or_other_users_account(self):
        v=self.buy()["voucher"]
        self.assertNotIn(v["code"],json.dumps(shop.catalog()))
        self.assertEqual(shop.me("test-owner")["vouchers"],[])
        self.assertEqual(shop.me("test-signed")["vouchers"][0]["code"],v["code"])

    def test_configuration_owner_and_stock_guards(self):
        with self.assertRaises(HTTPException):shop.visibility(shop.Visibility(opened=False),"test-signed")
        self.buy()
        with self.assertRaises(HTTPException):shop.configure(shop.Configure(sku="usa",price=200,stock=0),"test-owner")
        self.assertTrue(shop.visibility(shop.Visibility(opened=False),"test-owner")["ok"])

    def test_notification_failure_rolls_back_debit_and_code(self):
        from sqlalchemy import event
        def fail(*args):raise RuntimeError("notification insert failed")
        event.listen(Notification,"before_insert",fail)
        try:
            with self.assertRaises(RuntimeError):self.buy()
        finally:event.remove(Notification,"before_insert",fail)
        self.assertEqual(self.balance(),(10000,0))
        with core.SessionLocal() as session:
            self.assertEqual(session.get(shop.Product,"usa").sold,0)
            self.assertEqual(session.scalar(select(func.count()).select_from(shop.Voucher)),0)



if __name__=="__main__":unittest.main()

