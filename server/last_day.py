"""First chapter of the closed-by-default Last Day story event."""
from datetime import timedelta
import hmac
from typing import Literal
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import BigInteger, Boolean, Column, DateTime, Integer, MetaData, Table, func, select
from sqlalchemy.dialects.postgresql import insert
from . import backend_app as core
from .user_bans import BlockedUser

BETA_IDS = frozenset({6289461565, 8482859806, 8587776155})
BETA_OWNER = 6289461565
m = MetaData()
settings = Table("last_day_beta_settings", m, Column("id", Integer, primary_key=True),
    Column("active", Boolean, nullable=False), Column("goal", Integer, nullable=False),
    Column("started_at", DateTime(timezone=True)), Column("ends_at", DateTime(timezone=True)))
players = Table("last_day_beta_players", m, Column("telegram_id", BigInteger, primary_key=True),
    Column("step", Integer, nullable=False), Column("updated_at", DateTime(timezone=True), nullable=False))
router = APIRouter(prefix="/api/last-day")
TASKS = (
    {"title": "Фрагмент 01 · Последняя запись", "clue": "Всё, что осталось от письма, — первые буквы строк:\nПисьма были сохранены.\nАрхив не отвечает.\nМолчание стало привычным.\nЯ всё ещё здесь.\nТихо закрывается дверь.\nЬ — последняя буква.",
     "question": "Собери слово из первых букв.", "answer": "память"},
    {"title": "Фрагмент 02 · Порядок событий", "clue": "Журнал событий перемешан:\n03 — первый отзыв\n01 — открытие магазина\n04 — тысячи покупок\n02 — первый заказ",
     "question": "Что произошло сразу после открытия? Введи номер записи из двух цифр.", "answer": "02"},
    {"title": "Фрагмент 03 · Восстановление", "clue": "В архиве осталось три слова: магазин, история, люди.\nМагазин может измениться. История может исчезнуть. Но именно ___ сохраняют воспоминания.",
     "question": "Вставь пропущенное слово.", "answer": "люди"},
)

class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    step: int = Field(ge=0, le=2)
    answer: str = Field(min_length=1, max_length=80)

class Control(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["start","pause","resume","goal"]
    goal: int = Field(default=3, ge=1, le=3)

def identity(raw):
    tg = core.verify_init_data(raw or "")
    uid = int(tg["id"])
    if uid not in BETA_IDS:
        raise HTTPException(403, "Закрытое тестирование")
    with core.SessionLocal() as session:
        if session.get(BlockedUser, uid) is not None:
            raise HTTPException(403, "Участие недоступно")
    return tg, uid

def snapshot(conn, uid, owner):
    cfg = conn.execute(select(settings)).mappings().one()
    visible = bool(cfg["active"] and cfg["ends_at"] and cfg["ends_at"] > core.now_utc())
    result = {"ok": True, "visible": visible, "owner": owner, "beta": True}
    if not visible and not owner:
        return result
    row = conn.execute(select(players).where(players.c.telegram_id == uid)).mappings().first()
    step = int(row["step"]) if row else 0
    total = conn.scalar(select(func.count()).select_from(players).where(players.c.step == len(TASKS)))
    result.update(step=step, total=int(total), goal=cfg["goal"], ends_at=cfg["ends_at"],
        started_at=cfg["started_at"], active=cfg["active"], chapter=1, completed=step == len(TASKS),
        task={k:v for k,v in TASKS[step].items() if k != "answer"} if step < len(TASKS) else None)
    return result

@router.get("/status")
def status(x_telegram_init_data: str = Header(default="")):
    _, uid = identity(x_telegram_init_data)
    with core.engine.connect() as conn:
        return snapshot(conn, uid, uid == BETA_OWNER)

@router.post("/answer")
def answer(payload: Answer, x_telegram_init_data: str = Header(default="")):
    _, uid = identity(x_telegram_init_data)
    owner = core.is_owner(uid)
    with core.engine.begin() as conn:
        cfg = conn.execute(select(settings).with_for_update()).mappings().one()
        if not cfg["active"] or not cfg["ends_at"] or cfg["ends_at"] <= core.now_utc():
            raise HTTPException(409, "Глава пока недоступна")
        conn.execute(insert(players).values(telegram_id=uid, step=0, updated_at=core.now_utc())
            .on_conflict_do_nothing(index_elements=["telegram_id"]))
        row = conn.execute(select(players).where(players.c.telegram_id == uid).with_for_update()).mappings().one()
        step = row["step"]
        if payload.step < step:
            return snapshot(conn, uid, owner)
        if payload.step != step or step >= len(TASKS):
            raise HTTPException(409, "Сначала пройди предыдущий фрагмент")
        if not hmac.compare_digest(payload.answer.strip().casefold().encode(), TASKS[step]["answer"].encode()):
            raise HTTPException(400, "Код не подходит. Прочитай запись ещё раз.")
        conn.execute(players.update().where(players.c.telegram_id == uid).values(step=step+1, updated_at=core.now_utc()))
        return snapshot(conn, uid, owner)

@router.post("/control")
def control(payload: Control, x_telegram_init_data: str = Header(default="")):
    tg, uid = identity(x_telegram_init_data)
    if uid != BETA_OWNER:
        raise HTTPException(403, "Только владелец бета-теста")
    with core.engine.begin() as conn:
        cfg = conn.execute(select(settings).with_for_update()).mappings().one()
        values = {}
        if payload.action == "start":
            if cfg["started_at"]:
                raise HTTPException(409, "Событие уже запускалось")
            now = core.now_utc()
            values = dict(active=True, started_at=now, ends_at=now+timedelta(days=3), goal=payload.goal)
        elif payload.action == "pause":
            values = dict(active=False)
        elif payload.action == "resume":
            if not cfg["ends_at"] or cfg["ends_at"] <= core.now_utc():
                raise HTTPException(409, "Срок события истёк или оно ещё не началось")
            values = dict(active=True)
        else:
            values = dict(goal=payload.goal)
        conn.execute(settings.update().where(settings.c.id == 1).values(**values))
        return snapshot(conn, uid, True)

def register_last_day(app):
    m.create_all(core.engine)
    with core.engine.begin() as conn:
        conn.execute(insert(settings).values(id=1, active=False, goal=3)
            .on_conflict_do_nothing(index_elements=["id"]))
    app.include_router(router)
