from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, text
from server import backend_app as core

router = APIRouter(prefix="/api/nyan-daily")
MSK = timezone(timedelta(hours=3))
TASKS = (
    ("wallet", "Доброе утро", "Открой кошелёк сегодня.", 2, 1),
    ("checkin", "На связи", "Отметься сегодня и продолжи серию.", 3, 2),
    ("question", "Вопрос дня", "Ответь на вопрос дня.", 4, 3),
    ("quiz", "Знаток Няна", "Реши короткую викторину.", 5, 4),
)
QUESTIONS = (
    ("Сколько будет 7 × 8?", ("54", "56", "64"), 1),
    ("Какая планета ближе всего к Солнцу?", ("Венера", "Земля", "Меркурий"), 2),
    ("Сколько сторон у шестиугольника?", ("6", "5", "8"), 0),
    ("Какой океан самый большой?", ("Атлантический", "Тихий", "Индийский"), 1),
    ("Сколько минут в двух часах?", ("100", "120", "160"), 1),
    ("Какой цвет получится из синего и жёлтого при смешивании красок?", ("Зелёный", "Красный", "Белый"), 0),
    ("Сколько будет 144 ÷ 12?", ("14", "12", "16"), 1),
)
QUIZ = (
    ("Как называется спутник Земли?", ("Луна", "Марс", "Венера"), 0),
    ("Сколько байт в одном килобайте при двоичном подсчёте?", ("100", "1024", "512"), 1),
    ("Какой орган перекачивает кровь?", ("Лёгкие", "Сердце", "Печень"), 1),
    ("Сколько букв в русском алфавите?", ("32", "33", "34"), 1),
    ("Какой материк самый большой?", ("Африка", "Евразия", "Австралия"), 1),
    ("Сколько градусов в прямом угле?", ("45", "90", "180"), 1),
    ("Из чего в основном состоит атмосфера Земли?", ("Кислород", "Азот", "Водород"), 1),
)
MILESTONES = {3:5, 7:15, 14:30, 30:60}

class Claim(BaseModel):
    key: str
    answer: int | None = None

def today():
    return datetime.now(MSK).date()

def question(day, key):
    bank = QUESTIONS if key == "question" else QUIZ
    return bank[day.toordinal() % len(bank)]

def claims(session, uid, day):
    return set(session.execute(text("SELECT task_key FROM nyan_daily_v3_claims WHERE telegram_id=:u AND day=:d"), {"u":uid,"d":day}).scalars())

def streak(session, uid, day):
    days = set(session.execute(text("""
        SELECT day FROM nyan_daily_v3_claims
        WHERE telegram_id=:u AND task_key='checkin' AND day <= :d
        ORDER BY day DESC LIMIT 3660
    """), {"u":uid,"d":day}).scalars())
    cursor = day if day in days else day - timedelta(days=1)
    count = 0
    while cursor in days:
        count += 1
        cursor -= timedelta(days=1)
    return count

def authenticated(raw):
    tg = core.verify_init_data(raw or "")
    core.get_or_create_user(tg)
    return tg["id"]

@router.get("")
def state(init: str | None = Header(default=None, alias="X-Telegram-Init-Data")):
    uid, day = authenticated(init), today()
    with core.SessionLocal() as session:
        done = claims(session, uid, day)
        tasks = []
        for key, title, description, reward, icon in TASKS:
            item = dict(key=key,title=title,description=description,reward=reward,icon=icon,claimed=key in done)
            if key in ("question","quiz"):
                q, choices, _ = question(day,key)
                item.update(question=q, choices=choices)
            tasks.append(item)
        return dict(tasks=tasks, streak=streak(session,uid,day), secret="secret" in done,
                    bonus="complete" in done, complete=all(t[0] in done for t in TASKS),
                    next_reset=datetime.combine(day+timedelta(days=1), datetime.min.time(), MSK).isoformat(),
                    milestones=MILESTONES)

@router.post("/claim")
def claim(payload: Claim, init: str | None = Header(default=None, alias="X-Telegram-Init-Data")):
    uid, day = authenticated(init), today()
    rewards = {t[0]:t[3] for t in TASKS}
    rewards.update(secret=5, complete=3)
    if payload.key not in rewards:
        raise HTTPException(400,"Неизвестное задание")
    with core.SessionLocal() as session:
        with session.begin():
            user = session.scalar(select(core.User).where(core.User.telegram_id==uid).with_for_update())
            if not user:
                raise HTTPException(404,"Пользователь не найден")
            done = claims(session,uid,day)
            if payload.key in done:
                raise HTTPException(409,"Награда уже получена")
            if payload.key in ("question","quiz") and payload.answer != question(day,payload.key)[2]:
                raise HTTPException(400,"Ответ неверный. Попробуй ещё раз.")
            if payload.key == "complete" and not all(t[0] in done for t in TASKS):
                raise HTTPException(400,"Сначала выполни четыре задания")
            session.execute(text("INSERT INTO nyan_daily_v3_claims(telegram_id, day, task_key) VALUES (:u,:d,:k)"),
                            {"u":uid,"d":day,"k":payload.key})
            amount = rewards[payload.key]
            if payload.key == "checkin":
                count = streak(session,uid,day)
                amount += MILESTONES.get(count,0)
            user.balance += amount
            session.add(core.Transaction(telegram_id=uid, amount=amount, operation_type="daily_v3_reward",
                         description="Nyan Daily · " + payload.key, created_at=core.now_utc()))
            balance = user.balance
    return dict(ok=True, reward=amount, balance=balance)

def register_daily_v3(app):
    with core.engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS nyan_daily_v3_claims (
              telegram_id bigint NOT NULL, day date NOT NULL, task_key text NOT NULL,
              PRIMARY KEY (telegram_id, day, task_key)
            )
        """))
    app.include_router(router)
