"""Public Last Day event, separate from archived beta data."""
from datetime import timedelta
import hmac
import hashlib
from pathlib import Path
from typing import Literal
from fastapi import APIRouter, Header, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import BigInteger, Boolean, Column, DateTime, Integer, MetaData, Table, func, select
from sqlalchemy.dialects.postgresql import insert
from . import backend_app as core
from .user_bans import BlockedUser
from .achievements import LimitedProfileBadge
from .appeals import WalletSkin, UserWalletSkin
from .advanced_features import WalletNotification

OWNER = 6289461565
REWARD = 500
BONUS = 250
BADGE_KEY = "last_day_2026"
TITLE = "ничего не вечно"
ART = Path(__file__).resolve().parents[1] / "assets" / "last-day"
m = MetaData()
settings = Table("last_day_public_settings", m, Column("id", Integer, primary_key=True),
    Column("active", Boolean, nullable=False), Column("goal", Integer, nullable=False),
    Column("started_at", DateTime(timezone=True)), Column("ends_at", DateTime(timezone=True)))
players = Table("last_day_public_players", m, Column("telegram_id", BigInteger, primary_key=True),
    Column("step", Integer, nullable=False), Column("ordinal", Integer, nullable=False, unique=True), Column("bonus_paid", Boolean, nullable=False, default=False), Column("updated_at", DateTime(timezone=True), nullable=False))
router = APIRouter(prefix="/api/last-day")
TASK_SETS = [
  [
    {
      "speaker": "Няник",
      "clue": "Я нашёл письмо. Первые буквы строк остались целыми:\nПисьма были сохранены.\nАрхив не отвечает.\nМолчание стало привычным.\nЯ всё ещё здесь.\nТихо закрывается дверь.\nЬ — последняя буква.",
      "question": "Какое слово получилось?",
      "answer": "память"
    },
    {
      "speaker": "Мишнян",
      "clue": "На полке три коробки: А — 4 письма, Б — 7, В — 2. Из Б переложили два письма в В.",
      "question": "Сколько писем осталось в Б?",
      "answer": "5"
    },
    {
      "speaker": "Няник",
      "clue": "На обороте фотографии: 03 — отзыв, 01 — открытие, 04 — юбилей, 02 — заказ.",
      "question": "Номер события сразу после открытия?",
      "answer": "02"
    },
    {
      "speaker": "Мишнян",
      "clue": "Пароль написан задом наперёд: ВИХРА.",
      "question": "Прочитай справа налево.",
      "answer": "архив"
    },
    {
      "speaker": "Няник",
      "clue": "Ключи: 2, 4, 8, 16, …",
      "question": "Какое число дальше?",
      "answer": "32"
    },
    {
      "speaker": "Мишнян",
      "clue": "Письмо: «Встретимся через 45 минут после 18:20».",
      "question": "Во сколько? (ЧЧ:ММ)",
      "answer": "19:05"
    },
    {
      "speaker": "Няник",
      "clue": "В слове КОШЕЛЁК потерялись все гласные.",
      "question": "Запиши оставшиеся согласные подряд.",
      "answer": "кшлк"
    },
    {
      "speaker": "Мишнян",
      "clue": "Код: первая буква слова ДОМ, вторая слова КОТ, последняя слова СОМ.",
      "question": "Какое слово получилось?",
      "answer": "дом"
    }
  ],
  [
    {
      "speaker": "Мишнян",
      "clue": "На записке первые буквы строк: \nСвет погас.\nЕщё есть время.\nКлюч найден.\nРядом письмо.\nЕго надо открыть.\nТихо.",
      "question": "Собери слово.",
      "answer": "секрет"
    },
    {
      "speaker": "Няник",
      "clue": "В коробке 12 фотографий. Четыре отдали, три нашли.",
      "question": "Сколько фотографий теперь?",
      "answer": "11"
    },
    {
      "speaker": "Мишнян",
      "clue": "Слово записано наоборот: ОМЬСИП.",
      "question": "Расшифруй.",
      "answer": "письмо"
    },
    {
      "speaker": "Няник",
      "clue": "Журнал: 04 — отправка, 02 — упаковка, 03 — оплата, 01 — заказ.",
      "question": "Какой номер перед отправкой?",
      "answer": "03"
    },
    {
      "speaker": "Мишнян",
      "clue": "На замке числа: 3, 6, 12, 24, …",
      "question": "Следующее число?",
      "answer": "48"
    },
    {
      "speaker": "Няник",
      "clue": "Записка оставлена в 17:35. Следующая появится через 50 минут.",
      "question": "Когда? (ЧЧ:ММ)",
      "answer": "18:25"
    },
    {
      "speaker": "Мишнян",
      "clue": "Из слова КАРТОЧКА убрали гласные.",
      "question": "Запиши согласные подряд.",
      "answer": "кртчк"
    },
    {
      "speaker": "Няник",
      "clue": "Возьми первую букву слова КЛЮЧ, вторую слова ДОМ и последнюю слова СВЕТ.",
      "question": "Какое слово получилось?",
      "answer": "кот"
    }
  ],
  [
    {
      "speaker": "Няник",
      "clue": "Начала строк уцелели:\nКто-то оставил записку.\nЛампа ещё горит.\nЮный Няник ждёт.\nЧасть архива открыта.",
      "question": "Собери слово.",
      "answer": "ключ"
    },
    {
      "speaker": "Мишнян",
      "clue": "В архиве 16 записок. Пять исчезли, две восстановили.",
      "question": "Сколько осталось?",
      "answer": "13"
    },
    {
      "speaker": "Няник",
      "clue": "На этикетке написано: АКБЫЛУ.",
      "question": "Прочитай в обратном направлении.",
      "answer": "улыбка"
    },
    {
      "speaker": "Мишнян",
      "clue": "Записи: 03 — покупка, 04 — отзыв, 01 — знакомство, 02 — выбор.",
      "question": "Какой номер сразу перед покупкой?",
      "answer": "02"
    },
    {
      "speaker": "Няник",
      "clue": "Последовательность: 5, 10, 20, 40, …",
      "question": "Какое число дальше?",
      "answer": "80"
    },
    {
      "speaker": "Мишнян",
      "clue": "В 21:40 архив обещал открыться через 35 минут.",
      "question": "Когда? (ЧЧ:ММ)",
      "answer": "22:15"
    },
    {
      "speaker": "Няник",
      "clue": "У слова МАГАЗИН пропали гласные.",
      "question": "Запиши согласные подряд.",
      "answer": "мгзн"
    },
    {
      "speaker": "Мишнян",
      "clue": "Код: первая буква слова СНЕГ, вторая слова ДОМ, последняя слова ШУМ.",
      "question": "Какое слово получилось?",
      "answer": "сом"
    }
  ]
]
TOTAL = 8

class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    step: int = Field(ge=0, le=TOTAL-1)
    answer: str = Field(min_length=1, max_length=80)

class Control(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["start","pause","resume","goal"]
    goal: int = Field(default=30, ge=1, le=10000)

def identity(raw):
    tg = core.verify_init_data(raw or "")
    uid = int(tg["id"])
    with core.SessionLocal() as session:
        if session.get(BlockedUser, uid) is not None:
            raise HTTPException(403, "Участие недоступно")
    return tg, uid

def snapshot(conn, uid, owner):
    cfg = conn.execute(select(settings)).mappings().one()
    visible = bool(cfg["active"] and cfg["ends_at"] and cfg["ends_at"] > core.now_utc())
    result = {"ok": True, "visible": visible, "owner": owner, "beta": False}
    row = conn.execute(select(players).where(players.c.telegram_id == uid)).mappings().first()
    if not visible and not owner and not (row and row["step"] == TOTAL):
        return result
    step = int(row["step"]) if row else 0
    tasks = TASK_SETS[(row["ordinal"]-1)%len(TASK_SETS)] if row else None
    total = conn.scalar(select(func.count()).select_from(players).where(players.c.step == TOTAL))
    result.update(step=step, total=int(total), goal=cfg["goal"], ends_at=cfg["ends_at"],
        started_at=cfg["started_at"], active=cfg["active"], joined=bool(row), question_count=TOTAL,
        completed=step == TOTAL, reward=REWARD if step == TOTAL else 0, bonus=BONUS if row and row["bonus_paid"] else 0, task={k:v for k,v in tasks[step].items() if k != "answer"} if tasks and step < TOTAL else None)
    return result

@router.post("/join")
def join(x_telegram_init_data: str = Header(default="")):
    _, uid = identity(x_telegram_init_data)
    with core.engine.begin() as conn:
        cfg = conn.execute(select(settings).with_for_update()).mappings().one()
        if not cfg["active"] or not cfg["ends_at"] or cfg["ends_at"] <= core.now_utc():
            raise HTTPException(409, "Архив пока закрыт")
        row = conn.execute(select(players).where(players.c.telegram_id == uid)).first()
        if row is None:
            if conn.scalar(select(core.User.__table__.c.telegram_id).where(core.User.__table__.c.telegram_id==uid)) is None:
                raise HTTPException(404, "Сначала открой Nyan Wallet")
            ordinal = int(conn.scalar(select(func.count()).select_from(players))) + 1
            conn.execute(players.insert().values(telegram_id=uid, step=0, ordinal=ordinal, bonus_paid=False, updated_at=core.now_utc()))
        return snapshot(conn, uid, uid == OWNER)

@router.get("/status")
def status(x_telegram_init_data: str = Header(default="")):
    _, uid = identity(x_telegram_init_data)
    with core.engine.connect() as conn:
        return snapshot(conn, uid, uid == OWNER)

def grant_coins(conn, uid, amount, kind, now):
    user = core.User.__table__
    result = conn.execute(user.update().where(user.c.telegram_id == uid).values(balance=user.c.balance+amount))
    if result.rowcount != 1:
        raise RuntimeError("Wallet user not found")
    conn.execute(core.Transaction.__table__.insert().values(telegram_id=uid, amount=amount,
        operation_type=kind, description=TITLE, created_at=now))

def reward_skin(conn, now):
    data = (ART/"last-day-background.webp").read_bytes()
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise RuntimeError("Invalid reward image")
    from PIL import Image
    from io import BytesIO
    with Image.open(BytesIO(data)) as img:
        width,height=img.size
    digest=hashlib.sha256(data).hexdigest()
    skins=WalletSkin.__table__
    sid=conn.scalar(select(skins.c.id).where(skins.c.image_sha256==digest, skins.c.title==TITLE))
    if sid is None:
        sid=conn.execute(skins.insert().values(title=TITLE, description="Награда за сюжетное событие",
            text_theme="light", image_mime="image/webp", image_data=data, image_sha256=digest,
            image_width=width, image_height=height, is_template=False, is_active=True,
            created_at=now).returning(skins.c.id)).scalar_one()
    return sid

def notice(conn,uid,body,now):
    conn.execute(WalletNotification.__table__.insert().values(telegram_id=uid,kind="last_day_reward",
        title=TITLE,body=body,is_read=False,created_at=now))

def grant_finish(conn,uid,now):
    grant_coins(conn,uid,REWARD,"last_day_reward",now)
    badge=LimitedProfileBadge.__table__
    edition=int(conn.scalar(select(func.coalesce(func.max(badge.c.edition),0)).where(badge.c.badge_key==BADGE_KEY)))+1
    conn.execute(badge.insert().values(telegram_id=uid,badge_key=BADGE_KEY,title=TITLE,edition=edition,acquired_at=now))
    skin_id=reward_skin(conn,now)
    own=UserWalletSkin.__table__
    conn.execute(insert(own).values(telegram_id=uid,skin_id=skin_id,is_active=False,acquired_at=now)
        .on_conflict_do_nothing(index_elements=["telegram_id","skin_id"]))
    notice(conn,uid,"+500 лапкоинов, лимитированное достижение и фон профиля. Награды уже в коллекции.",now)

def grant_bonus_if_ready(conn,goal,now):
    total=conn.scalar(select(func.count()).select_from(players).where(players.c.step==TOTAL))
    if total < goal:
        return
    pending=conn.execute(select(players.c.telegram_id).where(players.c.step==TOTAL,players.c.bonus_paid==False)
        .order_by(players.c.telegram_id)).scalars().all()
    for uid in pending:
        grant_coins(conn,uid,BONUS,"last_day_bonus",now)
        conn.execute(players.update().where(players.c.telegram_id==uid).values(bonus_paid=True))
        notice(conn,uid,"Общая цель достигнута! +250 лапкоинов.",now)

@router.get("/badge")
def badge_image():
    return Response((ART/"last-day-badge.webp").read_bytes(),media_type="image/webp",
        headers={"Cache-Control":"public, max-age=86400"})

@router.post("/answer")
def answer(payload: Answer, x_telegram_init_data: str = Header(default="")):
    _, uid = identity(x_telegram_init_data)
    owner = uid == OWNER
    with core.engine.begin() as conn:
        cfg = conn.execute(select(settings).with_for_update()).mappings().one()
        if not cfg["active"] or not cfg["ends_at"] or cfg["ends_at"] <= core.now_utc():
            raise HTTPException(409, "Глава пока недоступна")
        row = conn.execute(select(players).where(players.c.telegram_id == uid).with_for_update()).mappings().first()
        if row is None:
            raise HTTPException(409, "Сначала открой архив")
        tasks = TASK_SETS[(row["ordinal"]-1)%len(TASK_SETS)]
        step = row["step"]
        if payload.step < step:
            return snapshot(conn, uid, owner)
        if payload.step != step or step >= TOTAL:
            raise HTTPException(409, "Сначала пройди предыдущий фрагмент")
        if not hmac.compare_digest(payload.answer.strip().casefold().encode(), tasks[step]["answer"].encode()):
            raise HTTPException(400, "Код не подходит. Прочитай запись ещё раз.")
        now=core.now_utc()
        conn.execute(players.update().where(players.c.telegram_id == uid).values(step=step+1, updated_at=now))
        if step+1 == TOTAL:
            grant_finish(conn,uid,now)
            grant_bonus_if_ready(conn,cfg["goal"],now)
        return snapshot(conn, uid, owner)

@router.post("/control")
def control(payload: Control, x_telegram_init_data: str = Header(default="")):
    tg, uid = identity(x_telegram_init_data)
    if uid != OWNER:
        raise HTTPException(403, "Только владелец события")
    with core.engine.begin() as conn:
        cfg = conn.execute(select(settings).with_for_update()).mappings().one()
        values = {}
        if payload.action == "start":
            if cfg["started_at"]:
                raise HTTPException(409, "Событие уже запускалось")
            for name in ("last-day-badge.webp","last-day-background.webp"):
                if not (ART/name).is_file():
                    raise HTTPException(503,"Изображения наград не установлены")
            now = core.now_utc()
            reward_skin(conn,now)
            values = dict(active=True, started_at=now, ends_at=now+timedelta(hours=12), goal=payload.goal)
        elif payload.action == "pause":
            values = dict(active=False)
        elif payload.action == "resume":
            if not cfg["ends_at"] or cfg["ends_at"] <= core.now_utc():
                raise HTTPException(409, "Срок события истёк или оно ещё не началось")
            values = dict(active=True)
        else:
            if cfg["started_at"]:
                raise HTTPException(409,"Цель фиксируется при запуске")
            values = dict(goal=payload.goal)
        conn.execute(settings.update().where(settings.c.id == 1).values(**values))
        return snapshot(conn, uid, True)

def register_last_day(app):
    m.create_all(core.engine)
    with core.engine.begin() as conn:
        conn.execute(insert(settings).values(id=1, active=False, goal=30)
            .on_conflict_do_nothing(index_elements=["id"]))
    app.include_router(router)
