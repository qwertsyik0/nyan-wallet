from sqlalchemy import text

LEVELS = (
    ("Искра", 0), ("Новичок", 100), ("Постоянник", 300),
    ("Исследователь", 700), ("Знаток", 1500), ("Хранитель", 3000),
    ("Мастер", 7000), ("Легенда", 15000), ("Миф Няна", 30000),
)

def seasonal_level(session, telegram_id):
    if not session.execute(text("SELECT to_regclass('nyan_level_season')")).scalar_one():
        return None
    earned = session.execute(text("""
        SELECT coalesce(sum(t.amount), 0)
        FROM transactions t CROSS JOIN nyan_level_season s
        WHERE s.id = 1 AND t.telegram_id = :uid AND t.created_at >= s.started_at
          AND t.amount > 0
          AND t.operation_type NOT IN ('reward_refund', 'giveaway_refund', 'giveaway_manual_refund')
    """), {"uid": telegram_id}).scalar_one()
    earned = int(earned)
    index = max(i for i, (_, threshold) in enumerate(LEVELS) if earned >= threshold)
    from . import backend_app as core
    if core.is_owner(telegram_id):
        index = len(LEVELS) - 1
    name, threshold = LEVELS[index]
    following = LEVELS[index+1] if index+1 < len(LEVELS) else None
    return {
        "name": name, "number": index+1, "season_earned": earned,
        "lifetime_earned": earned,
        "progress": min(100, round((earned-threshold)*100/(following[1]-threshold))) if following else 100,
        "next_name": following[0] if following else None,
        "remaining": max(0, following[1]-earned) if following else 0,
    }
