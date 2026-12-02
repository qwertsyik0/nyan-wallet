from __future__ import annotations

from datetime import date, datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Integer, String, UniqueConstraint, func, inspect, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from . import backend_app as core
from .advanced_features import Referral, WalletNotification, settings
from .extended_features import SpendRequest, send_telegram_message

router = APIRouter()
_REGISTERED = False


class AchievementUnlock(core.Base):
    __tablename__ = "achievement_unlocks"
    __table_args__ = (UniqueConstraint("telegram_id", "achievement_key", name="uq_achievement_user_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    telegram_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.telegram_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    achievement_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    reward_amount: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unlocked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AchievementBadge(core.Base):
    __tablename__ = "achievement_badges"

    telegram_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.telegram_id", ondelete="CASCADE"),
        primary_key=True,
    )
    achievement_key: Mapped[str] = mapped_column(String(64), nullable=False)
    selected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PurchasedNameBadge(core.Base):
    """Paid cosmetic displayed beside a wallet nickname; unrelated to achievements."""
    __tablename__ = "purchased_name_badges"

    telegram_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.telegram_id", ondelete="CASCADE"), primary_key=True
    )
    symbol: Mapped[str] = mapped_column(String(12), nullable=False)
    title: Mapped[str] = mapped_column(String(40), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class LimitedProfileBadge(core.Base):
    """Event-exclusive badges, stored separately from purchased name cosmetics."""
    __tablename__ = "limited_profile_badges"
    __table_args__ = (UniqueConstraint("badge_key", "edition", name="uq_limited_badge_edition"),)

    telegram_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.telegram_id", ondelete="CASCADE"), primary_key=True
    )
    badge_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(80), nullable=False)
    edition: Mapped[int] = mapped_column(Integer, nullable=False)
    acquired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class WalletActivityDay(core.Base):
    __tablename__ = "wallet_activity_days"
    __table_args__ = (UniqueConstraint("telegram_id", "activity_date", name="uq_wallet_activity_day"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    telegram_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.telegram_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    activity_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class BadgePayload(BaseModel):
    key: str | None = Field(default=None, max_length=64)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# reward=0 means the achievement is collectible only and does not mint лапкоины.
ACHIEVEMENTS = [
    {"key": "first_step", "title": "Первый шаг", "description": "Открыть Nyan Wallet впервые", "icon": "paw", "rarity": "common", "reward": 5, "metric": "first_step", "target": 1},
    {"key": "first_coins", "title": "Первые лапкоины", "description": "Получить первые лапкоины", "icon": "coin", "rarity": "common", "reward": 0, "metric": "positive_tx", "target": 1},
    {"key": "hundred", "title": "Соточка", "description": "Заработать суммарно 100 🐾", "icon": "bag", "rarity": "common", "reward": 10, "metric": "earned", "target": 100},
    {"key": "piggybank", "title": "Копилка", "description": "Заработать суммарно 500 🐾", "icon": "piggy", "rarity": "rare", "reward": 20, "metric": "earned", "target": 500},
    {"key": "thousand", "title": "Тысяча", "description": "Заработать суммарно 1 000 🐾", "icon": "star", "rarity": "rare", "reward": 30, "metric": "earned", "target": 1000},
    {"key": "collector", "title": "Коллекционер", "description": "Заработать суммарно 5 000 🐾", "icon": "gem", "rarity": "epic", "reward": 0, "metric": "earned", "target": 5000},
    {"key": "ten_thousand", "title": "Лапочный магнат", "description": "Заработать суммарно 10 000 🐾", "icon": "crown", "rarity": "legendary", "reward": 150, "metric": "earned", "target": 10000},

    {"key": "first_reward", "title": "Первая награда", "description": "Впервые заказать приз", "icon": "gift", "rarity": "common", "reward": 10, "metric": "requests", "target": 1},
    {"key": "reward_hunter", "title": "Охотник за наградами", "description": "Получить 5 выданных наград", "icon": "gift_star", "rarity": "rare", "reward": 25, "metric": "fulfilled", "target": 5},
    {"key": "reward_collector", "title": "Постоянный клиент", "description": "Получить 10 выданных наград", "icon": "gift_star", "rarity": "epic", "reward": 60, "metric": "fulfilled", "target": 10},

    {"key": "promocoder", "title": "Промокодер", "description": "Активировать первый промокод", "icon": "ticket", "rarity": "common", "reward": 0, "metric": "promos", "target": 1},
    {"key": "lucky", "title": "Удачливый", "description": "Активировать 5 разных промокодов", "icon": "clover", "rarity": "rare", "reward": 15, "metric": "promos", "target": 5},
    {"key": "promo_hunter", "title": "Охотник за кодами", "description": "Активировать 10 разных промокодов", "icon": "ticket", "rarity": "rare", "reward": 40, "metric": "promos", "target": 10},
    {"key": "promo_master", "title": "Мастер промокодов", "description": "Активировать 20 разных промокодов", "icon": "clover", "rarity": "epic", "reward": 80, "metric": "promos", "target": 20},

    {"key": "first_friend", "title": "Первый друг", "description": "Пригласить 1 пользователя", "icon": "friend", "rarity": "common", "reward": 10, "metric": "invited", "target": 1},
    {"key": "company", "title": "Компания", "description": "Пригласить 5 пользователей", "icon": "group", "rarity": "rare", "reward": 25, "metric": "invited", "target": 5},
    {"key": "own_pack", "title": "Своя стая", "description": "Пригласить 10 пользователей", "icon": "crown", "rarity": "epic", "reward": 0, "metric": "invited", "target": 10},

    {"key": "regular", "title": "Постоянный", "description": "Пользоваться Wallet 7 разных дней", "icon": "calendar", "rarity": "rare", "reward": 15, "metric": "active_days", "target": 7},
    {"key": "long_time", "title": "С нами давно", "description": "Пользоваться Wallet 30 разных дней", "icon": "medal", "rarity": "epic", "reward": 30, "metric": "active_days", "target": 30},
    {"key": "veteran", "title": "Ветеран Nyan", "description": "Пользоваться Wallet 90 разных дней", "icon": "medal", "rarity": "legendary", "reward": 150, "metric": "active_days", "target": 90},
    {"key": "nyan_legend", "title": "Нян Легенда", "description": "Достичь уровня «Легенда»", "icon": "legend", "rarity": "legendary", "reward": 0, "metric": "legend", "target": 1},

    {"key": "achievement_hunter", "title": "Охотник за ачивками", "description": "Открыть 10 достижений", "icon": "star", "rarity": "epic", "reward": 50, "metric": "achievements", "target": 10},
    {"key": "achievement_master", "title": "Коллекционер достижений", "description": "Открыть 20 достижений", "icon": "gem", "rarity": "legendary", "reward": 125, "metric": "achievements", "target": 20},

    {"key": "secret_zero", "title": "По нулям", "description": "Оставить на балансе ровно 0 🐾", "icon": "mystery", "rarity": "rare", "reward": 10, "metric": "balance", "target": 0, "comparison": "eq", "secret": True},
    {"key": "secret_777", "title": "Счастливые лапки", "description": "Оставить на балансе ровно 777 🐾", "icon": "mystery", "rarity": "epic", "reward": 25, "metric": "balance", "target": 777, "comparison": "eq", "secret": True},
    {"key": "secret_1000", "title": "Ровный счёт", "description": "Оставить на балансе ровно 1 000 🐾", "icon": "mystery", "rarity": "epic", "reward": 20, "metric": "balance", "target": 1000, "comparison": "eq", "secret": True},

    {"key": "completionist", "title": "100% Nyan", "description": "Открыть все несекретные достижения", "icon": "legend", "rarity": "mythic", "reward": 300, "metric": "public_achievements", "target": 1},
]
ACHIEVEMENT_BY_KEY = {item["key"]: item for item in ACHIEVEMENTS}


def _record_activity(session: Session, telegram_id: int, timestamp: datetime) -> None:
    today = timestamp.date()
    exists = session.scalar(
        select(WalletActivityDay.id).where(
            WalletActivityDay.telegram_id == telegram_id,
            WalletActivityDay.activity_date == today,
        )
    )
    if exists is None:
        session.add(
            WalletActivityDay(
                telegram_id=telegram_id,
                activity_date=today,
                first_seen_at=timestamp,
            )
        )
        session.flush()


def _stats(session: Session, telegram_id: int) -> dict[str, int]:
    # Achievement bonuses are deliberately excluded from lifetime earning milestones,
    # otherwise one unlocked achievement could recursively unlock the next one.
    earned = session.scalar(
        select(func.coalesce(func.sum(core.Transaction.amount), 0)).where(
            core.Transaction.telegram_id == telegram_id,
            core.Transaction.amount > 0,
            core.Transaction.operation_type != "achievement",
            ~core.Transaction.operation_type.in_((
                "reward_refund",
                "giveaway_refund",
                "giveaway_manual_refund",
                "transfer_in",
            )),
        )
    ) or 0
    positive_tx = session.scalar(
        select(func.count()).select_from(core.Transaction).where(
            core.Transaction.telegram_id == telegram_id,
            core.Transaction.amount > 0,
            core.Transaction.operation_type != "achievement",
            ~core.Transaction.operation_type.in_(("reward_refund", "giveaway_refund", "giveaway_manual_refund")),
        )
    ) or 0
    requests = session.scalar(
        select(func.count()).select_from(SpendRequest).where(SpendRequest.telegram_id == telegram_id)
    ) or 0
    fulfilled = session.scalar(
        select(func.count()).select_from(SpendRequest).where(
            SpendRequest.telegram_id == telegram_id,
            SpendRequest.status == "fulfilled",
        )
    ) or 0
    promos = session.scalar(
        select(func.count()).select_from(core.PromoRedemption).where(
            core.PromoRedemption.telegram_id == telegram_id
        )
    ) or 0
    invited = session.scalar(
        select(func.count()).select_from(Referral).where(Referral.inviter_id == telegram_id)
    ) or 0
    active_days = session.scalar(
        select(func.count()).select_from(WalletActivityDay).where(
            WalletActivityDay.telegram_id == telegram_id
        )
    ) or 0
    current_balance = session.scalar(
        select(core.User.balance).where(core.User.telegram_id == telegram_id)
    )
    cfg = settings(session)
    return {
        "first_step": 1,
        "earned": int(earned),
        "positive_tx": int(positive_tx),
        "requests": int(requests),
        "fulfilled": int(fulfilled),
        "promos": int(promos),
        "invited": int(invited),
        "active_days": int(active_days),
        "balance": int(current_balance or 0),
        "legend": 1 if int(earned) >= int(cfg.get("level_legend", 5000)) else 0,
    }


def _achievement_target(item: dict) -> int:
    if item["metric"] == "public_achievements":
        return sum(
            1
            for candidate in ACHIEVEMENTS
            if candidate["key"] != item["key"] and not candidate.get("secret", False)
        )
    return int(item["target"])


def _achievement_current(item: dict, stats: dict[str, int], existing: set[str]) -> int:
    metric = item["metric"]
    if metric == "achievements":
        return len(existing)
    if metric == "public_achievements":
        return sum(
            1
            for key in existing
            if key in ACHIEVEMENT_BY_KEY
            and key != item["key"]
            and not ACHIEVEMENT_BY_KEY[key].get("secret", False)
        )
    return int(stats.get(metric, 0))


def _achievement_met(item: dict, current: int, target: int) -> bool:
    if item.get("comparison") == "eq":
        return current == target
    return current >= target


def _unlock_new(session: Session, user: core.User, stats: dict[str, int], timestamp: datetime) -> list[dict]:
    existing = {
        row.achievement_key
        for row in session.scalars(
            select(AchievementUnlock).where(AchievementUnlock.telegram_id == user.telegram_id)
        ).all()
    }
    unlocked: list[dict] = []

    for item in ACHIEVEMENTS:
        key = item["key"]
        target = _achievement_target(item)
        current = _achievement_current(item, stats, existing)
        if key in existing or not _achievement_met(item, current, target):
            continue

        reward = int(item["reward"])
        session.add(
            AchievementUnlock(
                telegram_id=user.telegram_id,
                achievement_key=key,
                reward_amount=reward,
                unlocked_at=timestamp,
            )
        )
        if reward:
            user.balance += reward
            session.add(
                core.Transaction(
                    telegram_id=user.telegram_id,
                    amount=reward,
                    operation_type="achievement",
                    description=f"Достижение: {item['title']}",
                    created_at=timestamp,
                )
            )
        body = f"Открыто достижение «{item['title']}»."
        if reward:
            body += f" Награда +{reward} 🐾."
        session.add(
            WalletNotification(
                telegram_id=user.telegram_id,
                kind="achievement",
                title="Новое достижение",
                body=body,
                is_read=False,
                created_at=timestamp,
            )
        )
        existing.add(key)
        unlocked.append(item)

    return unlocked


def _owned_event_badges(session: Session, telegram_id: int) -> tuple[list[dict], list[dict], list[dict]]:
    """Collect earned cosmetic badges without equipping any of them automatically."""
    limited = session.scalars(
        select(LimitedProfileBadge)
        .where(LimitedProfileBadge.telegram_id == telegram_id)
        .order_by(LimitedProfileBadge.acquired_at, LimitedProfileBadge.badge_key)
    ).all()
    special = [
        {
            "key": row.badge_key,
            "title": row.title,
            "description": f"Лимитированный экземпляр №{row.edition}",
            "rarity": "limited",
            "edition": row.edition,
            "icon": "medal",
            "image": {
                "last_day_2026": "https://nyan-wallet-bridge.qwertsyik.workers.dev/api/last-day/badge",
                "nyan_game_unmasker": "./assets/badges/nyan-game-unmasker.webp",
                "takeover_2026_resident": "./assets/nyan-takeover/badge-resident.png",
                "takeover_2026_founding": "./assets/nyan-takeover/badge-founding-resident.png",
                "takeover_2026_market_pioneer": "./assets/nyan-takeover/badge-market-pioneer.png",
                "takeover_2026_takeover_limited": "./assets/nyan-takeover/badge-takeover-limited.png",
                "takeover_2026_economist": "./assets/nyan-takeover/badge-economist.png",
                "takeover_2026_auction_winner": "./assets/nyan-takeover/badge-auction-winner.png",
                "takeover_2026_economy_founder": "./assets/nyan-takeover/badge-founding-resident.png",
                "takeover_2026_wallet_explorer": "./assets/nyan-takeover/badge-wallet-explorer.png",
            }.get(row.badge_key),
            "unlocked": True,
        }
        for row in limited
    ]

    from .halloween_2026 import HalloweenRoom, first_witness_id
    sixth_room = session.get(HalloweenRoom, (telegram_id, 6))
    finale_completed = bool(sixth_room and sixth_room.solved_at)
    first_witness = finale_completed and (
        core.is_owner(telegram_id) or first_witness_id(session) == telegram_id
    )
    halloween_rewards = []
    if finale_completed:
        halloween_rewards.append({
            "key": "halloween_keeper_2026", "title": "Хранитель тайны", "symbol": "▣",
            "description": "Раскрыть тайну последней комнаты", "rarity": "legendary",
            "awarded_at": sixth_room.solved_at.isoformat(),
        })
    if first_witness:
        halloween_rewards.append({
            "key": "halloween_first_witness_2026", "title": "Первый свидетель", "symbol": "◉",
            "description": "Первым раскрыть шестую комнату", "rarity": "mythic",
            "awarded_at": sixth_room.solved_at.isoformat(),
        })
    halloween_images = {
        "halloween_keeper_2026": "./assets/badges/halloween-keeper-2026.webp",
        "halloween_first_witness_2026": "./assets/badges/halloween-first-witness-2026.webp",
    }
    for reward in halloween_rewards:
        special.append({
            **reward, "icon": "medal", "image": halloween_images[reward["key"]],
            "unlocked": True,
        })

    # The archive module is deployed separately on FirstVDS. Its badge is visible
    # here only after a real, persisted completion; no request to it is needed.
    try:
        from .nyan_archive_2026 import ArchiveCompletion
    except ModuleNotFoundError as exc:
        if exc.name != f"{__package__}.nyan_archive_2026":
            raise
    else:
        if inspect(session.get_bind()).has_table(ArchiveCompletion.__tablename__):
            completed = session.get(ArchiveCompletion, telegram_id)
            if completed and completed.solved_at:
                special.append({
                    "key": "nyan_archive_watcher_2026", "title": "Тот, кто смотрел",
                    "description": "Разгадать «Няник · Дело №0»",
                    "rarity": "secret", "icon": "mystery",
                    "image": "./assets/badges/nyan-archive-watcher-2026.webp",
                    "unlocked": True, "awarded_at": completed.solved_at.isoformat(),
                })

    limited_payload = [
        {"key": row.badge_key, "title": row.title, "edition": row.edition}
        for row in limited
    ]
    return special, limited_payload, halloween_rewards


def _serialize(session: Session, telegram_id: int, stats: dict[str, int]) -> dict:
    unlock_rows = session.scalars(
        select(AchievementUnlock).where(AchievementUnlock.telegram_id == telegram_id)
    ).all()
    unlock_map = {row.achievement_key: row for row in unlock_rows}
    owner_access = core.is_owner(telegram_id)
    badge = session.get(AchievementBadge, telegram_id)
    items = []
    existing = set(unlock_map)
    for item in ACHIEVEMENTS:
        row = unlock_map.get(item["key"])
        unlocked = owner_access or row is not None
        current = _achievement_current(item, stats, existing)
        target = _achievement_target(item)
        secret_locked = bool(item.get("secret", False) and not unlocked)

        payload = {
            **item,
            "unlocked": unlocked,
            "unlocked_at": row.unlocked_at.isoformat() if row else None,
            "current": min(current, target) if item.get("comparison") != "eq" else current,
            "target": target,
            "progress": (
                100
                if unlocked
                else min(100, round(current * 100 / max(1, target)))
                if item.get("comparison") != "eq"
                else 0
            ),
            "selected": badge is not None and badge.achievement_key == item["key"],
        }

        if secret_locked:
            payload.update(
                {
                    "title": "???",
                    "description": "Секретное достижение",
                    "icon": "mystery",
                    "reward": 0,
                    "current": 0,
                    "target": 1,
                    "progress": 0,
                }
            )

        items.append(payload)

    special, limited_payload, halloween_rewards = _owned_event_badges(session, telegram_id)
    selected = None
    if badge:
        source = ACHIEVEMENT_BY_KEY.get(badge.achievement_key)
        if source and (owner_access or badge.achievement_key in unlock_map):
            selected = {
                "key": source["key"], "title": source["title"],
                "icon": source["icon"], "rarity": source["rarity"], "kind": "standard",
            }
        else:
            selected = next((
                {**item, "kind": "event"} for item in special
                if item["key"] == badge.achievement_key
            ), None)
    for item in special:
        item["selected"] = bool(selected and selected["key"] == item["key"])
    purchased = session.get(PurchasedNameBadge, telegram_id)
    return {
        "items": items,
        "unlocked_count": len(ACHIEVEMENTS) if owner_access else len(unlock_map),
        "total": len(ACHIEVEMENTS),
        "selected_badge": selected,
        "purchased_badge": (
            {"symbol": purchased.symbol, "title": purchased.title}
            if purchased else None
        ),
        "limited_badges": limited_payload,
        "halloween_rewards": halloween_rewards,
        "special_badges": special,
    }


@router.get("/api/achievements")
async def achievements(
    background_tasks: BackgroundTasks,
    x_telegram_init_data: str | None = Header(default=None, alias="X-Telegram-Init-Data"),
):
    tg = core.verify_init_data(x_telegram_init_data or "")
    core.get_or_create_user(tg)
    timestamp = utcnow()

    with core.SessionLocal() as session:
        with session.begin():
            user = session.scalar(
                select(core.User).where(core.User.telegram_id == tg["id"]).with_for_update()
            )
            if user is None:
                raise HTTPException(status_code=404, detail="Пользователь не найден")
            _record_activity(session, user.telegram_id, timestamp)
            stats = _stats(session, user.telegram_id)
            newly_unlocked = _unlock_new(session, user, stats, timestamp)
            balance = int(user.balance)
        stats = _stats(session, tg["id"])
        payload = _serialize(session, tg["id"], stats)

    if newly_unlocked:
        lines = [f"• {item['title']}" + (f"  +{item['reward']} 🐾" if item["reward"] else "") for item in newly_unlocked]
        background_tasks.add_task(
            send_telegram_message,
            tg["id"],
            "Новые достижения Nyan Wallet:\n" + "\n".join(lines),
        )

    return {"ok": True, "balance": balance, "newly_unlocked": [item["key"] for item in newly_unlocked], **payload}


@router.post("/api/achievements/badge")
async def select_badge(
    payload: BadgePayload,
    x_telegram_init_data: str | None = Header(default=None, alias="X-Telegram-Init-Data"),
):
    tg = core.verify_init_data(x_telegram_init_data or "")
    core.get_or_create_user(tg)
    key = (payload.key or "").strip() or None

    with core.SessionLocal() as session:
        with session.begin():
            row = session.get(AchievementBadge, tg["id"])
            if key is None:
                if row:
                    session.delete(row)
                return {"ok": True, "selected_badge": None}

            source = ACHIEVEMENT_BY_KEY.get(key)
            if source:
                if not core.is_owner(int(tg["id"])):
                    unlocked = session.scalar(
                        select(AchievementUnlock.id).where(
                            AchievementUnlock.telegram_id == tg["id"],
                            AchievementUnlock.achievement_key == key,
                        )
                    )
                    if unlocked is None:
                        raise HTTPException(status_code=409, detail="Сначала откройте это достижение")
                selected = {
                    "key": key, "title": source["title"], "icon": source["icon"],
                    "rarity": source["rarity"], "kind": "standard",
                }
            else:
                special, _, _ = _owned_event_badges(session, tg["id"])
                earned = next((item for item in special if item["key"] == key), None)
                if earned is None:
                    raise HTTPException(status_code=409, detail="Этот значок ещё не получен")
                selected = {**earned, "kind": "event", "selected": True}

            if row is None:
                row = AchievementBadge(
                    telegram_id=tg["id"],
                    achievement_key=key,
                    selected_at=utcnow(),
                )
                session.add(row)
            else:
                row.achievement_key = key
                row.selected_at = utcnow()

    return {
        "ok": True,
        "selected_badge": selected,
    }


def register_achievements(app) -> None:
    global _REGISTERED
    if _REGISTERED:
        return
    core.Base.metadata.create_all(core.engine)
    app.include_router(router)
    _REGISTERED = True
