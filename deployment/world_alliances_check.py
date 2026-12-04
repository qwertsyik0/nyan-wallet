"""Isolated smoke test, no production data writes."""
from uuid import uuid4
from sqlalchemy import create_engine, select, func
from fastapi import HTTPException
from server import nyan_world as w, world_alliances as a, backend_app as core

def run():
    engine=create_engine("sqlite+pysqlite:///:memory:")
    w.m.create_all(engine);a.m.create_all(engine)
    messages=[]
    old_notify=w.notify
    def notify(c,uid,body,**kw):
        if uid:messages.append((uid,body))
    w.notify=notify
    try:
        with engine.begin() as c:
            c.execute(w.seasons.insert().values(id=1,name="Test",currency="GC",status="active",rules="",chat_url="",created_at=w.now()))
            c.execute(w.settings.insert().values(id=1,active_season_id=1))
            for cid in range(1,5):
                c.execute(w.countries.insert().values(id=cid,season_id=1,name=f"Test {cid}",leader="",player_id=100+cid,budget=2000,income=0,expense=0,debt=0,frozen=0,indicators="{}",notes=""))
            def act(cid,operation,**d):
                p=w.Action(operation_id=uuid4(),kind="alliance_"+operation,data=d)
                w.perform(c,{"id":100+cid},p)
            def denied(cid,operation,**d):
                try:
                    with c.begin_nested():act(cid,operation,**d)
                except HTTPException:return
                raise AssertionError("Unexpected permission: "+operation)
            def budget(cid):return w.row(c,w.countries,cid)["budget"]
            def alliance():return w.row(c,a.alliances,1)
            def total():return c.execute(select(func.sum(w.countries.c.budget))).scalar_one()+alliance()["treasury"]
            act(1,"create",name="Test Union",type="economic",charter="Shared economic projects")
            assert budget(1)==1500 and alliance()["treasury"]==500 and total()==8000
            denied(4,"deposit",alliance_id=1,amount=100)
            denied(4,"invite",alliance_id=1,country_id=2)
            for cid in (2,3):
                act(1,"invite",alliance_id=1,country_id=cid)
                inv=c.execute(select(a.invites.c.id).where(a.invites.c.country_id==cid)).scalar_one()
                denied(4,"answer",alliance_id=1,invite_id=inv,accept=True)
                act(cid,"answer",alliance_id=1,invite_id=inv,accept=True)
            assert a.member_ids(c,1)=={1,2,3}
            act(2,"deposit",alliance_id=1,amount=300)
            assert budget(2)==1700 and alliance()["treasury"]==800 and total()==8000
            act(1,"propose",alliance_id=1,kind="funding",title="Test funding",body="Test",target_id=3,amount=600)
            denied(4,"vote",alliance_id=1,proposal_id=1,choice="yes")
            denied(2,"leave",alliance_id=1)
            act(1,"vote",alliance_id=1,proposal_id=1,choice="yes")
            assert budget(3)==2000 and alliance()["treasury"]==800
            denied(1,"vote",alliance_id=1,proposal_id=1,choice="yes")
            act(2,"vote",alliance_id=1,proposal_id=1,choice="yes")
            assert budget(3)==2600 and alliance()["treasury"]==200 and total()==8000
            assert w.row(c,a.proposals,1)["status"]=="approved"
            denied(3,"vote",alliance_id=1,proposal_id=1,choice="yes")
            act(3,"propose",alliance_id=1,kind="chair",title="Elect",body="Test",target_id=3,amount=0)
            act(1,"vote",alliance_id=1,proposal_id=2,choice="no")
            act(2,"vote",alliance_id=1,proposal_id=2,choice="no")
            assert w.row(c,a.proposals,2)["status"]=="rejected" and alliance()["chair_id"]==1
            act(2,"propose",alliance_id=1,kind="chair",title="Elect",body="Test",target_id=2,amount=0)
            act(2,"vote",alliance_id=1,proposal_id=3,choice="yes")
            act(3,"vote",alliance_id=1,proposal_id=3,choice="yes")
            assert alliance()["chair_id"]==2
            act(1,"leave",alliance_id=1)
            assert a.member_ids(c,1)=={2,3} and total()==8000
            state=a.state(c,{"id":103},1)
            assert state["alliances"][0]["is_member"] and len(state["alliances"][0]["transactions"])==3
            stranger=a.state(c,{"id":104},1)
            assert not stranger["alliances"][0]["proposals"] and not stranger["alliances"][0]["transactions"]
            # Reject negative or unaffordable transfers.
            denied(2,"deposit",alliance_id=1,amount=-100)
            denied(2,"deposit",alliance_id=1,amount=10000)
            denied(2,"propose",alliance_id=1,kind="funding",title="Invalid",body="Test",target_id=3,amount=10000)
            assert total()==8000
        return {"ok":True,"checks":["creation","invites","authorization","deposits","majority","duplicate votes","funding","rejection","election","leave","privacy","conservation"],"notifications":len(messages)}
    finally:
        w.notify=old_notify
        engine.dispose()
