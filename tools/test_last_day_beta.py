"""Public event integration tests using isolated PostgreSQL, never real wallets."""
import os,sys,types,tempfile
from datetime import datetime,timezone,timedelta
from pathlib import Path
from fastapi import FastAPI,HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine,MetaData,Table,Column,Integer,BigInteger,String,Boolean,DateTime,LargeBinary,Text,UniqueConstraint,select,func
root=Path(__file__).resolve().parents[1]
pkg=types.ModuleType("server");pkg.__path__=[str(root/"server")];sys.modules["server"]=pkg
core=types.ModuleType("server.backend_app");core.engine=create_engine(os.environ["BETA_TEST_DB"]);core.now_utc=lambda:datetime.now(timezone.utc)
meta=MetaData()
def cls(t):return type("Model",(),{"__table__":t})
def i(n):return Column(n,Integer,nullable=False)
def uid():return Column("telegram_id",BigInteger,nullable=False)
def pk():return Column("id",Integer,primary_key=True,autoincrement=True)
def ts(n):return Column(n,DateTime(timezone=True),nullable=False)
def st(n):return Column(n,String,nullable=False)
core.User=cls(Table("test_users",meta,Column("telegram_id",BigInteger,primary_key=True),i("balance")))
core.Transaction=cls(Table("test_transactions",meta,pk(),uid(),i("amount"),st("operation_type"),st("description"),ts("created_at")))
class EmptySession:
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def get(self,*args):return None
core.SessionLocal=EmptySession
def verify(raw):
    if not raw or not raw.isdigit():raise HTTPException(401)
    return {"id":int(raw)}
core.verify_init_data=verify;sys.modules[core.__name__]=core
bans=types.ModuleType("server.user_bans");bans.BlockedUser=object();sys.modules[bans.__name__]=bans
ach=types.ModuleType("server.achievements")
ach.LimitedProfileBadge=cls(Table("test_badges",meta,uid(),st("badge_key"),st("title"),i("edition"),ts("acquired_at"),UniqueConstraint("telegram_id","badge_key"),UniqueConstraint("badge_key","edition")))
sys.modules[ach.__name__]=ach
appeals=types.ModuleType("server.appeals")
appeals.WalletSkin=cls(Table("test_skins",meta,pk(),st("title"),st("description"),st("text_theme"),st("image_mime"),Column("image_data",LargeBinary,nullable=False),st("image_sha256"),i("image_width"),i("image_height"),Column("is_template",Boolean),Column("is_active",Boolean),ts("created_at")))
appeals.UserWalletSkin=cls(Table("test_owned_skins",meta,pk(),uid(),i("skin_id"),Column("is_active",Boolean),ts("acquired_at"),UniqueConstraint("telegram_id","skin_id")))
sys.modules[appeals.__name__]=appeals
adv=types.ModuleType("server.advanced_features")
adv.WalletNotification=cls(Table("test_notices",meta,pk(),uid(),st("kind"),st("title"),Column("body",Text),Column("is_read",Boolean),ts("created_at")))
sys.modules[adv.__name__]=adv
from server import last_day as game
meta.create_all(core.engine)
app=FastAPI();game.register_last_day(app);c=TestClient(app)
order=[42,43,44,45]
with core.engine.begin() as conn:conn.execute(core.User.__table__.insert(),[dict(telegram_id=u,balance=0) for u in order])
def headers(uid):return {"X-Telegram-Init-Data":str(uid)}
def status(uid):return c.get("/api/last-day/status",headers=headers(uid))
def control(uid,action):return c.post("/api/last-day/control",headers=headers(uid),json={"action":action,"goal":3})
def join(uid):return c.post("/api/last-day/join",headers=headers(uid),json={})
def answer(uid,step,value):return c.post("/api/last-day/answer",headers=headers(uid),json={"step":step,"answer":value})
assert c.get("/api/last-day/status").status_code==401
assert status(42).status_code==200 and not status(42).json()["visible"]
assert control(42,"start").status_code==403
assert join(42).status_code==409
with tempfile.TemporaryDirectory() as tmp:
    game.ART=Path(tmp)
    for name in ("last-day-badge.webp","last-day-background.webp"):(game.ART/name).write_bytes(b"RIFF"+b"\0"*4+b"WEBPtest")
    assert control(game.OWNER,"start").status_code==200
    assert datetime.fromisoformat(status(game.OWNER).json()["ends_at"])-datetime.fromisoformat(status(game.OWNER).json()["started_at"])==timedelta(hours=12)
    assert control(game.OWNER,"goal").status_code==409
    assert join(123456).status_code==404
    for i,uid in enumerate(order):
        r=join(uid);assert r.status_code==200,r.text
        assert r.json()["task"]["clue"]==game.TASK_SETS[i%3][0]["clue"]
        assert join(uid).json()["task"]==r.json()["task"]
        assert "answer" not in r.json()["task"]
    assert answer(42,1,"02").status_code==409
    assert answer(42,0,"wrong").status_code==400
    for i,uid in enumerate(order):
        for step,task in enumerate(game.TASK_SETS[i%3]):
            r=answer(uid,step,task["answer"]);assert r.status_code==200,r.text
            assert r.json()["step"]==step+1
            assert answer(uid,step,task["answer"]).json()["step"]==step+1
        assert status(uid).json()["reward"]==500
        if i==0:assert status(uid).json()["bonus"]==0
    assert status(game.OWNER).json()["total"]==4
    for uid in order:assert status(uid).json()["bonus"]==250
    with core.engine.connect() as conn:
        assert set(conn.execute(select(core.User.__table__.c.balance)).scalars())=={750}
        for model,count in [(core.Transaction,8),(ach.LimitedProfileBadge,4),(appeals.WalletSkin,1),(appeals.UserWalletSkin,4),(adv.WalletNotification,8)]:
            assert conn.scalar(select(func.count()).select_from(model.__table__))==count
    assert control(game.OWNER,"pause").status_code==200
    assert status(42).json()["completed"]
    assert join(42).status_code==409
game.m.drop_all(core.engine);meta.drop_all(core.engine)
print("Public access, rotating sets, atomic rewards, unique badges, bonus and retries verified.")
