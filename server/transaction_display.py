"""Russian display labels for wallet transactions and Telegram notices."""
import re

LABELS = {
    "promo": "Промокод", "owner_grant": "Начисление", "owner_debit": "Списание",
    "mass_grant": "Начисление", "transfer_out": "Перевод", "transfer_in": "Перевод",
    "daily_v3_reward": "Нян Дейли", "daily_task": "Ежедневное задание",
    "start_bonus": "Серия активности", "achievement": "Достижение",
    "referral_inviter": "Приглашение", "referral_invitee": "Приглашение",
    "reward_refund": "Возврат", "reward_request": "Награда",
    "collectible_purchase": "Коллекционный подарок", "gift_purchase": "Подарок",
    "fortune_spin": "Удача", "shop_cashback": "Возврат части стоимости",
    "promo_subscription_penalty": "Списание", "promo_delayed_fee": "Списание",
    "suggestion_reward": "Предложение", "wallet_survey_reward": "Опрос",
    "nyan_lavka_purchase": "Покупка", "final_lavka_purchase": "Покупка",
    "black_market_purchase": "Покупка", "nyanik_skin_purchase": "Покупка",
    "giveaway_ticket": "Билет розыгрыша", "giveaway_manual_refund": "Возврат",
    "lottery_prize": "Выигрыш", "lottery_ticket": "Билет", "lottery_refund": "Возврат",
    "interactive_activity_reward": "Награда", "interactive_idea_reward": "Предложение",
    "halloween_2026_reward": "Награда", "halloween_boot_choice_2026": "Награда",
    "takeover_mission": "Задание", "takeover_start": "Награда",
    "takeover_purchase": "Покупка", "takeover_bid_refund": "Возврат ставки",
    "takeover_bid_hold": "Ставка", "takeover_drop": "Награда",
    "nyan_future_vote_reward": "Голосование", "quote_reflection_reward": "Награда",
    "world_intro_reward": "Награда", "vip_weekly_bonus": "Бонус",
    "vip_manual_gift": "Подарок", "nyan_archive_first": "Награда",
}

def clean_text(value):
    s = str(value or "").strip()
    for old, new in (("Nyan Daily", "Нян Дейли"), ("NYAN TAKEOVER", "Нян Тейковер"),
                     ("Nyan Shop", "Нян Шоп"), ("Nyan Wallet", "Нян Валлет")):
        s = re.sub(re.escape(old), new, s, flags=re.I)
    s = re.sub(r"[·•]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:500]

def display_transaction(operation, description, amount=0):
    operation = str(operation or "")
    title = LABELS.get(operation, "Начисление" if amount > 0 else "Списание" if amount < 0 else "Операция")
    if operation == "daily_v3_reward":
        return {"display_title": title, "display_description": ""}
    detail = clean_text(description)
    if detail.casefold() == title.casefold() or re.fullmatch(r"[a-zA-Z0-9_ ]+", detail or ""):
        detail = ""
    return {"display_title": title, "display_description": detail}

def clean_pending_notice(body):
    # Keep structured gift and invitation envelopes intact.
    if not isinstance(body, str) or body.startswith("NYAN_"):
        return body
    if not body.startswith(("Вам начислено", "С вашего баланса списано", "🐾 Nyan Wallet", "🐾 Нян Валлет")):
        return body
    lines = []
    for line in body.splitlines():
        if line.startswith("Операция: "):
            key = line[len("Операция: "):].strip()
            line = LABELS.get(key, "Операция")
        elif re.search(r"Nyan Daily|Нян Дейли", line, re.I):
            line = re.sub(r"(Nyan Daily|Нян Дейли).*", "Нян Дейли", line, flags=re.I)
        lines.append(clean_text(line))
    return "\n".join(lines)
