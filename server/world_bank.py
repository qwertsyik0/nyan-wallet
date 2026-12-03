"""Season-scoped game bank. All writes run inside the World settings lock."""
from uuid import uuid5, UUID
from sqlalchemy import MetaData, Table, Column, Integer, BigInteger, String, Text, DateTime, UniqueConstraint, select
from server import nyan_world as w, backend_app as core
m=MetaData()
funds=Table("nw_bank_funds",m,Column("id",Integer,primary_key=True,autoincrement=False),
    Column("cash",BigInteger,nullable=False),Column("capital",BigInteger,nullable=False))
loans=Table("nw_bank_loans",m,Column("id",Integer,primary_key=True),
    Column("season_id",Integer,nullable=False),Column("country_id",Integer,nullable=False),
    Column("author_id",BigInteger,nullable=False),Column("product",String(24),nullable=False),
    Column("principal",BigInteger,nullable=False),Column("outstanding",BigInteger,nullable=False),
    Column("rate",Integer,nullable=False),Column("term",Integer,nullable=False),
    Column("paid",Integer,nullable=False),Column("missed",Integer,nullable=False),
    Column("status",String(24),nullable=False),Column("purpose",Text,nullable=False),
    Column("comment",Text,nullable=False),Column("created_at",DateTime(timezone=True),nullable=False),
    Column("updated_at",DateTime(timezone=True),nullable=False))
payments=Table("nw_bank_payments",m,Column("id",Integer,primary_key=True),
    Column("loan_id",Integer,nullable=False),Column("operation_id",String(36),nullable=False,unique=True),
    Column("principal",BigInteger,nullable=False),Column("interest",BigInteger,nullable=False),
    Column("state",String(24),nullable=False),Column("created_at",DateTime(timezone=True),nullable=False))
PRODUCTS={
 "standard":{"name":"Стандартный","rate":3,"term":10},
 "investment":{"name":"Инвестиционный","rate":2,"term":15},
 "crisis":{"name":"Антикризисный","rate":5,"term":7},
 "preferential":{"name":"Льготный","rate":1,"term":20}}
OPEN=("active","overdue")
CAPITAL=50000
def ceildiv(a,b):return (a+b-1)//b
def quote(principal,rate,term,outstanding=None):
    balance=principal if outstanding is None else outstanding
    p=min(balance,ceildiv(principal,term))
    return p,ceildiv(balance*rate,100)
def schedule(principal,rate,term,outstanding=None,paid=0):
    balance=principal if outstanding is None else outstanding
    result=[]
    while balance:
        p,i=quote(principal,rate,term,balance)
        balance-=p;paid+=1
        result.append({"period":paid,"principal":p,"interest":i,"total":p+i,"remaining":balance})
    return result
def active_loan(c,cid):
    return c.execute(select(loans).where(loans.c.country_id==cid,loans.c.status.in_(OPEN))).mappings().one_or_none()
def guard_debt(c,co,new_debt):
    if new_debt!=co["debt"] and active_loan(c,co["id"]):
        w.fail("Долг по кредиту меняется только через международный банк")
def bank_fund(c,sid):
    from sqlalchemy.dialects.postgresql import insert
    c.execute(insert(funds).values(id=sid,cash=CAPITAL,capital=CAPITAL).on_conflict_do_nothing(index_elements=["id"]))
    return w.row(c,funds,sid)
def initialize(engine):
    m.create_all(engine)
    with engine.begin() as c:
        sid=c.execute(select(w.settings.c.active_season_id).where(w.settings.c.id==1).with_for_update()).scalar_one()
        if sid:bank_fund(c,sid)
        print("WORLD_BANK_READY "+w.pack({"season":sid,"capital":CAPITAL}),flush=True)
def repay(c,co,l,key,uid,automatic=False):
    key=str(key)
    if c.execute(select(payments.c.id).where(payments.c.operation_id==key)).first():return
    p,i=quote(l["principal"],l["rate"],l["term"],l["outstanding"])
    if co["debt"]<l["outstanding"]:w.fail("Несогласованность государственного долга; обратитесь к организатору")
    if co["budget"]<p+i:
        if not automatic:w.fail("Недостаточно средств для платежа")
        c.execute(loans.update().where(loans.c.id==l["id"]).values(status="overdue",missed=l["missed"]+1,updated_at=w.now()))
        c.execute(payments.insert().values(loan_id=l["id"],operation_id=key,principal=0,interest=0,state="missed",created_at=w.now()))
        w.notify(c,co["player_id"] or core.OWNER_TELEGRAM_ID,f"МЕЖДУНАРОДНЫЙ БАНК\n{co['name']}: просрочен платёж {p+i} GC по кредиту №{l['id']}. Средств недостаточно. Погасите платёж через банк; новые кредиты недоступны.")
        return
    fund=bank_fund(c,l["season_id"]);remaining=l["outstanding"]-p
    w.money(c,co,-(p+i),f"Международный банк: погашение кредита №{l['id']}",key,uid)
    debt=co["debt"]-p
    c.execute(w.countries.update().where(w.countries.c.id==co["id"]).values(debt=debt));co["debt"]=debt
    c.execute(funds.update().where(funds.c.id==l["season_id"]).values(cash=w.integer(fund["cash"]+p+i,"резерв банка",0)))
    c.execute(loans.update().where(loans.c.id==l["id"]).values(outstanding=remaining,paid=l["paid"]+1,status="closed" if not remaining else "active",updated_at=w.now()))
    c.execute(payments.insert().values(loan_id=l["id"],operation_id=key,principal=p,interest=i,state="paid",created_at=w.now()))
    w.notify(c,co["player_id"] or core.OWNER_TELEGRAM_ID,f"МЕЖДУНАРОДНЫЙ БАНК\n{co['name']}: платёж по кредиту №{l['id']} — {p+i} GC (основной долг {p}, проценты {i}). Остаток кредита: {remaining} GC. Казна: {co['budget']} GC."+("\nКредит полностью погашен." if not remaining else ""))
def cycle(c,co,key,uid):
    l=active_loan(c,co["id"])
    if l:repay(c,co,l,uuid5(UUID(key),"bank-cycle"),uid,True)
def handle(c,user,p):
    d=p.data;uid=int(user["id"]);kind=p.kind;admin=core.is_owner(uid)
    sid=c.execute(select(w.settings.c.active_season_id).where(w.settings.c.id==1)).scalar_one()
    if not sid or w.row(c,w.seasons,sid)["status"]!="active":w.fail("Банк работает только в активном сезоне")
    if kind=="bank_request":
        if set(d)!={"country_id","product","principal","term","purpose"}:w.fail("Некорректная заявка")
        co=w.row(c,w.countries,w.integer(d["country_id"],"страна",1))
        if co["season_id"]!=sid or co["player_id"]!=uid or co["frozen"]:w.fail("Недоступная страна",403)
        if c.execute(select(loans.c.id).where(loans.c.country_id==co["id"],loans.c.status.in_(("submitted",)+OPEN))).first():w.fail("У страны уже есть заявка или действующий кредит")
        product=PRODUCTS.get(d["product"]) if isinstance(d["product"],str) else None
        if not product:w.fail("Неизвестный кредит")
        principal=w.integer(d["principal"],"сумма кредита",500,10000)
        term=w.integer(d["term"],"срок",1,product["term"])
        purpose=w.string(d["purpose"],"цель",1000)
        lid=c.execute(loans.insert().values(season_id=sid,country_id=co["id"],author_id=uid,product=d["product"],principal=principal,outstanding=0,rate=product["rate"],term=term,paid=0,missed=0,status="submitted",purpose=purpose,comment="",created_at=w.now(),updated_at=w.now())).inserted_primary_key[0]
        w.notify(c,uid,f"МЕЖДУНАРОДНЫЙ БАНК\nЗаявка №{lid} от {co['name']} принята. {product['name']} кредит: {principal} GC, {product['rate']}% за период, срок {term}. Цель: {purpose}\nОжидайте решения организатора.")
        return
    lid=w.integer(d.get("id"),"кредит",1)
    l=w.row(c,loans,lid);co=w.row(c,w.countries,l["country_id"])
    if l["season_id"]!=sid or co["season_id"]!=sid:w.fail("Кредит другого сезона")
    if kind=="bank_review":
        w.owner(user)
        if set(d)!={"id","approve","comment"} or type(d["approve"]) is not bool:w.fail("Некорректное решение")
        if l["status"]!="submitted":w.fail("Заявка уже рассмотрена",409)
        comment=w.string(d["comment"],"комментарий",1000,not d["approve"])
        if not d["approve"]:
            c.execute(loans.update().where(loans.c.id==lid).values(status="rejected",comment=comment,updated_at=w.now()))
            w.notify(c,co["player_id"] or uid,f"МЕЖДУНАРОДНЫЙ БАНК\nЗаявка №{lid} ({co['name']}) отклонена. {comment}")
            return
        if not co["player_id"] or co["player_id"]!=l["author_id"] or co["frozen"] or active_loan(c,co["id"]):w.fail("Статус страны изменился")
        fund=bank_fund(c,sid);amount=l["principal"]
        if fund["cash"]<amount:w.fail("Недостаточно средств в резерве банка")
        debt=w.integer(co["debt"]+amount,"государственный долг",0)
        w.money(c,co,amount,f"Международный банк: выдача кредита №{lid}",str(p.operation_id),uid)
        c.execute(w.countries.update().where(w.countries.c.id==co["id"]).values(debt=debt))
        c.execute(funds.update().where(funds.c.id==sid).values(cash=fund["cash"]-amount))
        c.execute(loans.update().where(loans.c.id==lid).values(status="active",outstanding=amount,comment=comment,updated_at=w.now()))
        pp,ii=quote(amount,l["rate"],l["term"])
        w.notify(c,co["player_id"],f"МЕЖДУНАРОДНЫЙ БАНК\nКредит №{lid} одобрен и выдан: {amount} GC. Казна: {co['budget']} GC. Государственный долг: {debt} GC. Первый платёж: {pp+ii} GC. Срок: {l['term']} периодов. {comment}")
        return
    if kind=="bank_repay":
        if set(d)!={"id"} or (co["player_id"]!=uid and not admin):w.fail("Нет доступа к кредиту",403)
        if l["status"] not in OPEN:w.fail("Нет действующего кредита")
        repay(c,co,l,p.operation_id,uid);return
    if kind=="bank_cancel":
        if set(d)!={"id"} or co["player_id"]!=uid or l["author_id"]!=uid:w.fail("Нет доступа",403)
        if l["status"]!="submitted":w.fail("Заявка уже рассмотрена")
        c.execute(loans.update().where(loans.c.id==lid).values(status="cancelled",updated_at=w.now()))
        w.notify(c,uid,f"МЕЖДУНАРОДНЫЙ БАНК\nЗаявка №{lid} отозвана.")
        return
    w.fail("Неизвестное действие банка")
def state(c,user,sid):
    uid=int(user["id"]);admin=core.is_owner(uid)
    own=c.execute(select(w.countries).where(w.countries.c.season_id==sid,w.countries.c.player_id==uid)).mappings().first()
    f=c.execute(select(funds).where(funds.c.id==sid)).mappings().first()
    q=select(loans).where(loans.c.season_id==sid)
    if not admin:q=q.where(loans.c.country_id==own["id"] if own else loans.c.id==-1)
    names=dict(c.execute(select(w.countries.c.id,w.countries.c.name).where(w.countries.c.season_id==sid)).all())
    rows=[]
    for r in c.execute(q.order_by(loans.c.id.desc())).mappings():
        l=dict(r);l.pop("author_id");l["country"]=names.get(l["country_id"],"Страна")
        l["schedule"]=schedule(l["principal"],l["rate"],l["term"],l["principal"] if l["status"]=="submitted" else l["outstanding"],l["paid"])
        l["history"]=[dict(x) for x in c.execute(select(payments).where(payments.c.loan_id==l["id"]).order_by(payments.c.id.desc())).mappings()]
        rows.append(l)
    return {"season_id":sid,"active":bool(sid and w.row(c,w.seasons,sid)["status"]=="active"),"is_owner":admin,"reserve":f["cash"] if f else CAPITAL,"capital":f["capital"] if f else CAPITAL,"products":PRODUCTS,"min_amount":500,"max_amount":10000,"country":{k:own[k] for k in ("id","name","budget","debt","frozen")} if own else None,"loans":rows}
