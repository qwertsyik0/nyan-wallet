"""Season-scoped alliances; all actions use the existing World transaction lock."""
import json
from datetime import timedelta, timezone
from sqlalchemy import (MetaData, Table, Column, Integer, BigInteger, String, Text,
                        DateTime, UniqueConstraint, select, func)
from server import nyan_world as w, backend_app as core

m=MetaData()
alliances=Table("nw_alliances",m,Column("id",Integer,primary_key=True),
    Column("season_id",Integer,nullable=False),Column("name",String(100),nullable=False),
    Column("name_key",String(200),nullable=False),Column("type",String(24),nullable=False),
    Column("charter",Text,nullable=False),Column("chair_id",Integer,nullable=False),
    Column("treasury",BigInteger,nullable=False),Column("status",String(24),nullable=False),
    Column("created_at",DateTime(timezone=True),nullable=False),
    UniqueConstraint("season_id","name_key",name="uq_nw_alliance_name"))
members=Table("nw_alliance_members",m,Column("alliance_id",Integer,primary_key=True),
    Column("country_id",Integer,primary_key=True),Column("joined_at",DateTime(timezone=True),nullable=False))
invites=Table("nw_alliance_invites",m,Column("id",Integer,primary_key=True),
    Column("alliance_id",Integer,nullable=False),Column("country_id",Integer,nullable=False),
    Column("status",String(24),nullable=False),Column("created_at",DateTime(timezone=True),nullable=False))
proposals=Table("nw_alliance_proposals",m,Column("id",Integer,primary_key=True),
    Column("alliance_id",Integer,nullable=False),Column("author_country_id",Integer,nullable=False),
    Column("kind",String(24),nullable=False),Column("title",String(160),nullable=False),
    Column("body",Text,nullable=False),Column("target_id",Integer,nullable=True),
    Column("amount",BigInteger,nullable=False),Column("electorate",Text,nullable=False),
    Column("status",String(24),nullable=False),Column("expires_at",DateTime(timezone=True),nullable=False),
    Column("created_at",DateTime(timezone=True),nullable=False))
votes=Table("nw_alliance_votes",m,Column("proposal_id",Integer,primary_key=True),
    Column("country_id",Integer,primary_key=True),Column("choice",String(12),nullable=False),
    Column("created_at",DateTime(timezone=True),nullable=False))
transactions=Table("nw_alliance_transactions",m,Column("id",Integer,primary_key=True),
    Column("alliance_id",Integer,nullable=False),Column("country_id",Integer,nullable=False),
    Column("delta",BigInteger,nullable=False),Column("balance_after",BigInteger,nullable=False),
    Column("reason",Text,nullable=False),Column("operation_id",String(36),nullable=False,unique=True),
    Column("created_at",DateTime(timezone=True),nullable=False))
TYPES={"economic":"Экономический","defense":"Оборонный","political":"Политический",
       "energy":"Энергетический","financial":"Финансовый"}
FOUNDING=500
MAX_MEMBERSHIPS=3
def initialize(engine):
    m.create_all(engine)
    print("WORLD_ALLIANCES_READY",flush=True)
def exact(d,fields):
    if set(d)!=set(fields):w.fail("Некорректные поля действия союза")
def active_country(c,sid,uid):
    co=c.execute(select(w.countries).where(w.countries.c.season_id==sid,w.countries.c.player_id==uid)).mappings().one_or_none()
    if not co or co["frozen"]:w.fail("Необходимо управлять действующей страной",403)
    return dict(co)
def get_alliance(c,sid,aid):
    a=w.row(c,alliances,w.integer(aid,"союз",1))
    if a["season_id"]!=sid or a["status"]!="active":w.fail("Союз недоступен",404)
    return a
def member_ids(c,aid):
    return set(c.execute(select(members.c.country_id).where(members.c.alliance_id==aid)).scalars())
def membership_count(c,cid):
    return c.execute(select(func.count()).select_from(members.join(alliances,members.c.alliance_id==alliances.c.id)).where(members.c.country_id==cid,alliances.c.status=="active")).scalar_one()
def countries_for(c,aid):
    return [dict(r) for r in c.execute(select(w.countries).join(members,members.c.country_id==w.countries.c.id).where(members.c.alliance_id==aid).order_by(w.countries.c.id)).mappings()]
def notify_members(c,a,message):
    for co in countries_for(c,a["id"]):
        if co["player_id"] and co["player_id"]!=core.OWNER_TELEGRAM_ID:
            w.notify(c,co["player_id"],message,mirror=False)
    w.notify(c,core.OWNER_TELEGRAM_ID,message,mirror=False)
def timestamp(v):
    return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
def expire(c,aid):
    c.execute(proposals.update().where(proposals.c.alliance_id==aid,proposals.c.status=="open",proposals.c.expires_at<=w.now()).values(status="expired"))
def open_proposal(c,aid):
    expire(c,aid)
    return c.execute(select(proposals.c.id).where(proposals.c.alliance_id==aid,proposals.c.status=="open")).first() is not None
def transfer(c,a,co,delta,key,uid,reason):
    # Positive delta means a deposit into the alliance; no funds are minted.
    balance=w.integer(a["treasury"]+delta,"казна союза",0)
    w.money(c,co,-delta,"Международный союз: "+a["name"]+" — "+reason,str(key),uid)
    c.execute(alliances.update().where(alliances.c.id==a["id"]).values(treasury=balance))
    a["treasury"]=balance
    c.execute(transactions.insert().values(alliance_id=a["id"],country_id=co["id"],delta=delta,
        balance_after=balance,reason=reason,operation_id=str(key),created_at=w.now()))
def handle(c,user,p):
    d=p.data;uid=int(user["id"]);kind=p.kind;key=p.operation_id
    sid=c.execute(select(w.settings.c.active_season_id).where(w.settings.c.id==1)).scalar_one()
    if not sid or w.row(c,w.seasons,sid)["status"]!="active":w.fail("Союзы работают в активном сезоне")
    if kind=="alliance_admin_cancel":
        w.owner(user);exact(d,("alliance_id","proposal_id","reason"))
        a=get_alliance(c,sid,d["alliance_id"]);expire(c,a["id"])
        pr=w.row(c,proposals,w.integer(d["proposal_id"],"голосование",1))
        if pr["alliance_id"]!=a["id"] or pr["status"]!="open":w.fail("Голосование уже закрыто")
        reason=w.string(d["reason"],"причина",500)
        c.execute(proposals.update().where(proposals.c.id==pr["id"]).values(status="cancelled"))
        notify_members(c,a,f"МЕЖДУНАРОДНЫЕ СОЮЗЫ\n{a['name']}: голосование «{pr['title']}» отменено организатором. {reason}")
        return
    co=active_country(c,sid,uid);cid=co["id"]
    if kind=="alliance_create":
        exact(d,("name","type","charter"))
        name=w.string(d["name"],"название",100)
        if d["type"] not in TYPES:w.fail("Неизвестный тип союза")
        charter=w.string(d["charter"],"устав",3000)
        if membership_count(c,cid)>=MAX_MEMBERSHIPS:w.fail("Достигнут лимит участия в союзах")
        if co["budget"]<FOUNDING:w.fail("Недостаточно средств для стартового взноса")
        aid=c.execute(alliances.insert().values(season_id=sid,name=name,name_key=" ".join(name.casefold().split()),type=d["type"],charter=charter,chair_id=cid,treasury=0,status="active",created_at=w.now())).inserted_primary_key[0]
        c.execute(members.insert().values(alliance_id=aid,country_id=cid,joined_at=w.now()))
        a=w.row(c,alliances,aid)
        transfer(c,a,co,FOUNDING,key,uid,"учредительный взнос")
        notify_members(c,a,f"МЕЖДУНАРОДНЫЕ СОЮЗЫ\nСоздан союз «{name}». Председатель: {co['name']}. Казна союза: {FOUNDING} GC. Устав: {charter}")
        return
    a=get_alliance(c,sid,d.get("alliance_id"));aid=a["id"];ids=member_ids(c,aid)
    if kind=="alliance_invite":
        exact(d,("alliance_id","country_id"))
        if a["chair_id"]!=cid or cid not in ids:w.fail("Приглашать может председатель",403)
        target=w.row(c,w.countries,w.integer(d["country_id"],"страна",1))
        if target["season_id"]!=sid or not target["player_id"] or target["frozen"] or target["id"] in ids:w.fail("Страна недоступна для приглашения")
        if membership_count(c,target["id"])>=MAX_MEMBERSHIPS:w.fail("Страна достигла лимита союзов")
        if c.execute(select(invites.c.id).where(invites.c.alliance_id==aid,invites.c.country_id==target["id"],invites.c.status=="pending")).first():w.fail("Приглашение уже отправлено")
        c.execute(invites.insert().values(alliance_id=aid,country_id=target["id"],status="pending",created_at=w.now()))
        w.notify(c,target["player_id"],f"МЕЖДУНАРОДНЫЕ СОЮЗЫ\n{co['name']} приглашает вас вступить в «{a['name']}». Устав: {a['charter']}\nОтветьте в разделе «Международные союзы».")
        return
    if kind=="alliance_answer":
        exact(d,("alliance_id","invite_id","accept"))
        if type(d["accept"]) is not bool:w.fail("Некорректный ответ")
        inv=w.row(c,invites,w.integer(d["invite_id"],"приглашение",1))
        if inv["alliance_id"]!=aid or inv["country_id"]!=cid or inv["status"]!="pending":w.fail("Приглашение недоступно",403)
        if d["accept"]:
            if open_proposal(c,aid):w.fail("Дождитесь завершения голосования")
            if cid in ids or membership_count(c,cid)>=MAX_MEMBERSHIPS:w.fail("Вступление недоступно")
            c.execute(members.insert().values(alliance_id=aid,country_id=cid,joined_at=w.now()))
        c.execute(invites.update().where(invites.c.id==inv["id"]).values(status="accepted" if d["accept"] else "declined"))
        notify_members(c,a,f"МЕЖДУНАРОДНЫЕ СОЮЗЫ\n{co['name']}: "+("вступление в " if d["accept"] else "отказ от приглашения в ")+a["name"])
        if not d["accept"]:w.notify(c,uid,f"Приглашение в «{a['name']}» отклонено.",mirror=False)
        return
    if cid not in ids:w.fail("Вы не состоите в этом союзе",403)
    if kind=="alliance_leave":
        exact(d,("alliance_id",))
        if open_proposal(c,aid):w.fail("Дождитесь завершения голосования")
        if a["chair_id"]==cid:w.fail("Председатель должен передать руководство голосованием или распустить союз")
        c.execute(members.delete().where(members.c.alliance_id==aid,members.c.country_id==cid))
        notify_members(c,a,f"МЕЖДУНАРОДНЫЕ СОЮЗЫ\n{co['name']} покидает «{a['name']}». Внесённые взносы остаются в казне.")
        w.notify(c,uid,f"Вы вышли из «{a['name']}».",mirror=False);return
    if kind=="alliance_deposit":
        exact(d,("alliance_id","amount"))
        amount=w.integer(d["amount"],"взнос",100,10000)
        transfer(c,a,co,amount,key,uid,"добровольный взнос")
        notify_members(c,a,f"МЕЖДУНАРОДНЫЕ СОЮЗЫ\n{co['name']} внесла {amount} GC в «{a['name']}». Казна союза: {a['treasury']} GC.")
        return
    if kind=="alliance_propose":
        exact(d,("alliance_id","kind","title","body","target_id","amount"))
        if open_proposal(c,aid):w.fail("Сначала завершите текущее голосование")
        k=d["kind"]
        if k not in ("resolution","funding","chair","dissolve"):w.fail("Неизвестный вид голосования")
        electorate=[r["id"] for r in countries_for(c,aid) if r["player_id"] and not r["frozen"]]
        title=w.string(d["title"],"название решения",160);body=w.string(d["body"],"обоснование",2000)
        target_id=None;amount=0
        if k in ("funding","chair"):
            target_id=w.integer(d["target_id"],"страна",1)
            if target_id not in electorate:w.fail("Получатель должен быть действующим участником")
            if k=="funding":
                amount=w.integer(d["amount"],"сумма",100,10000)
                if amount>a["treasury"]:w.fail("Недостаточно средств в казне союза")
            elif target_id==a["chair_id"]:w.fail("Страна уже председательствует")
        if k=="dissolve" and (cid!=a["chair_id"] or a["treasury"]!=0):w.fail("Роспуск предлагает председатель после распределения всей казны")
        pid=c.execute(proposals.insert().values(alliance_id=aid,author_country_id=cid,kind=k,title=title,body=body,target_id=target_id,amount=amount,electorate=w.pack(electorate),status="open",expires_at=w.now()+timedelta(hours=24),created_at=w.now())).inserted_primary_key[0]
        notify_members(c,a,f"МЕЖДУНАРОДНЫЕ СОЮЗЫ\n{a['name']}: новое голосование №{pid} «{title}».\n{body}\nСрок: 24 часа. Нужно голосов за: {len(electorate)//2+1}.")
        return
    if kind=="alliance_vote":
        exact(d,("alliance_id","proposal_id","choice"))
        expire(c,aid)
        pr=w.row(c,proposals,w.integer(d["proposal_id"],"голосование",1))
        electorate=json.loads(pr["electorate"])
        if pr["alliance_id"]!=aid or pr["status"]!="open" or cid not in electorate:w.fail("Голосование недоступно",403)
        if d["choice"] not in ("yes","no"):w.fail("Некорректный голос")
        if c.execute(select(votes.c.country_id).where(votes.c.proposal_id==pr["id"],votes.c.country_id==cid)).first():w.fail("Вы уже проголосовали")
        c.execute(votes.insert().values(proposal_id=pr["id"],country_id=cid,choice=d["choice"],created_at=w.now()))
        counts=dict(c.execute(select(votes.c.choice,func.count()).where(votes.c.proposal_id==pr["id"]).group_by(votes.c.choice)).all())
        needed=len(electorate)//2+1
        status="open"
        if counts.get("yes",0)>=needed:
            status="approved"
            if pr["kind"] in ("funding","chair"):
                target=w.row(c,w.countries,pr["target_id"])
                if target["id"] not in ids or target["season_id"]!=sid or not target["player_id"] or target["frozen"]:status="cancelled"
                elif pr["kind"]=="funding":
                    if a["treasury"]<pr["amount"]:status="cancelled"
                    else:
                        transfer(c,a,target,-pr["amount"],key,uid,"выплата по голосованию №"+str(pr["id"]))
                        w.notify(c,target["player_id"],f"Союз «{a['name']}»: получено {pr['amount']} GC по голосованию №{pr['id']}. Казна государства: {target['budget']} GC.",mirror=False)
                else:c.execute(alliances.update().where(alliances.c.id==aid).values(chair_id=target["id"]))
            elif pr["kind"]=="dissolve":
                if a["treasury"]:status="cancelled"
                else:
                    c.execute(alliances.update().where(alliances.c.id==aid).values(status="closed"))
                    c.execute(invites.update().where(invites.c.alliance_id==aid,invites.c.status=="pending").values(status="cancelled"))
        elif counts.get("no",0)>len(electorate)-needed:status="rejected"
        c.execute(proposals.update().where(proposals.c.id==pr["id"]).values(status=status))
        if status!="open":
            label={"approved":"принято","rejected":"отклонено","cancelled":"отменено из-за изменившихся условий"}[status]
            notify_members(c,a,f"МЕЖДУНАРОДНЫЕ СОЮЗЫ\n{a['name']}: решение «{pr['title']}» {label}. За: {counts.get('yes',0)}, против: {counts.get('no',0)}. Казна: {a['treasury']} GC.")
        return
    w.fail("Неизвестное действие союза")
def state(c,user,sid):
    uid=int(user["id"]);admin=core.is_owner(uid)
    cs=[dict(r) for r in c.execute(select(w.countries).where(w.countries.c.season_id==sid).order_by(w.countries.c.name)).mappings()]
    own=next((x for x in cs if x["player_id"]==uid),None);cid=own["id"] if own else None
    result=[]
    for r in c.execute(select(alliances).where(alliances.c.season_id==sid,alliances.c.status=="active").order_by(alliances.c.id)).mappings():
        a=dict(r);aid=a["id"];ids=member_ids(c,aid);a["members"]=sorted(ids);a["is_member"]=cid in ids
        a.pop("name_key")
        q=select(invites).where(invites.c.alliance_id==aid,invites.c.status=="pending")
        if not admin and cid!=a["chair_id"]:q=q.where(invites.c.country_id==cid)
        a["invites"]=[dict(i) for i in c.execute(q).mappings()]
        a["proposals"]=[];a["transactions"]=[]
        if admin or cid in ids:
            for pr in c.execute(select(proposals).where(proposals.c.alliance_id==aid).order_by(proposals.c.id.desc()).limit(30)).mappings():
                p=dict(pr);p["electorate"]=json.loads(p["electorate"])
                if p["status"]=="open" and timestamp(p["expires_at"])<=w.now():p["status"]="expired"
                vv=list(c.execute(select(votes).where(votes.c.proposal_id==p["id"])).mappings())
                p["yes"]=sum(v["choice"]=="yes" for v in vv);p["no"]=sum(v["choice"]=="no" for v in vv)
                p["my_vote"]=next((v["choice"] for v in vv if v["country_id"]==cid),None)
                a["proposals"].append(p)
            a["transactions"]=[dict(t) for t in c.execute(select(transactions).where(transactions.c.alliance_id==aid).order_by(transactions.c.id.desc()).limit(30)).mappings()]
        result.append(a)
    return {"season_id":sid,"active":bool(sid and w.row(c,w.seasons,sid)["status"]=="active"),"is_owner":admin,"types":TYPES,"founding":FOUNDING,"max_memberships":MAX_MEMBERSHIPS,
        "country":{k:own[k] for k in ("id","name","budget","frozen")} if own else None,
        "countries":[{"id":x["id"],"name":x["name"],"available":bool(x["player_id"] and not x["frozen"])} for x in cs],"alliances":result}
