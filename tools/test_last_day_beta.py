"""Isolated API integration test against PostgreSQL; no Wallet DB or bot token."""
import importlib.util
import os
import sys
import types
from datetime import datetime, timezone
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

root=Path(__file__).resolve().parents[1]
pkg=types.ModuleType("server")
pkg.__path__=[str(root/"server")]
sys.modules["server"]=pkg
core=types.ModuleType("server.backend_app")
core.engine=create_engine(os.environ["BETA_TEST_DB"])
core.now_utc=lambda:datetime.now(timezone.utc)
class EmptySession:
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def get(self,*args):return None
core.SessionLocal=EmptySession
def verify(raw):
    if not raw or not raw.isdigit():raise HTTPException(401)
    return {"id":int(raw)}
core.verify_init_data=verify
sys.modules[core.__name__]=core
bans=types.ModuleType("server.user_bans")
bans.BlockedUser=object()
sys.modules[bans.__name__]=bans
from server import last_day as game
app=FastAPI()
game.register_last_day(app)
c=TestClient(app)
owner=game.BETA_OWNER
other=next(iter(game.BETA_IDS-{owner}))
def headers(uid):return {"X-Telegram-Init-Data":str(uid)}
def status(uid):return c.get("/api/last-day/status",headers=headers(uid))
def control(uid,action):return c.post("/api/last-day/control",headers=headers(uid),json={"action":action,"goal":3})
def answer(uid,step,value):return c.post("/api/last-day/answer",headers=headers(uid),json={"step":step,"answer":value})
assert c.get("/api/last-day/status").status_code==401
assert status(42).status_code==403
assert answer(42,0,"память").status_code==403
assert control(42,"start").status_code==403
assert control(other,"start").status_code==403
assert status(owner).json()["owner"]
assert not status(other).json()["visible"]
assert answer(other,0,"память").status_code==409
assert control(owner,"start").status_code==200
assert status(other).json()["visible"]
assert "answer" not in status(other).json()["task"]
assert answer(other,1,"02").status_code==409
assert answer(other,0,"wrong").status_code==400
for uid in game.BETA_IDS:
    for step,task in enumerate(game.TASKS):
        r=answer(uid,step,task["answer"])
        assert r.status_code==200,r.text
        assert r.json()["step"]==step+1
        assert answer(uid,step,task["answer"]).json()["step"]==step+1
assert status(owner).json()["total"]==3
assert control(owner,"pause").status_code==200
assert not status(other).json()["visible"]
assert status(42).status_code==403
assert control(owner,"resume").status_code==200
assert status(other).json()["completed"]
game.m.drop_all(core.engine)
print("Closed beta access, owner control, all three players and retry safety verified.")
