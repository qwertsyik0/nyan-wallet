from __future__ import annotations

import threading

from sqlalchemy import event

from server import backend_app as core
from server.extended_features import AdminAudit, send_telegram_message

_REGISTERED = False

# A reviewed daily task already creates its own ledger transaction. Avoid
# sending the owner a separate task-completion audit notification as well.
OWNER_SILENT_AUDIT_ACTIONS = frozenset({"task_approved"})

ACTION_LABELS = {
    "owner_grant": "Начисление нянкоинов",
    "owner_debit": "Списание нянкоинов",
    "promo_created": "Создан промокод",
    "promo_toggled": "Изменён статус промокода",
    "promo_limit_changed": "Изменён лимит промокода",
    "promo_deleted": "Удалён промокод",
    "reward_fulfilled": "Приз отмечен выданным",
}


def _send_async(chat_id: int | None, text: str) -> None:
    if not chat_id:
        return
    threading.Thread(
        target=send_telegram_message,
        args=(chat_id, text),
        daemon=True,
    ).start()


def _notify_owner_after_audit_insert(mapper, connection, target: AdminAudit) -> None:
    if not core.OWNER_TELEGRAM_ID or target.action in OWNER_SILENT_AUDIT_ACTIONS:
        return

    from .transaction_display import clean_text
    title = ACTION_LABELS.get(target.action, "Действие владельца")
    lines = ["🐾 Нян Валлет", title]

    if target.target_telegram_id:
        lines.append(f"Telegram ID: {target.target_telegram_id}")
    if target.details:
        lines.append(clean_text(target.details))

    from .telegram_relay import queue_audit_notice, relay_enabled
    if relay_enabled():
        # Financial actions have a canonical notice sourced from the ledger.
        if target.action not in {"owner_grant", "owner_debit", "mass_grant"}:
            queue_audit_notice(connection, target.id, "\n".join(lines))
        return
    _send_async(core.OWNER_TELEGRAM_ID, "\n".join(lines))


def register_instant_notifications() -> None:
    global _REGISTERED
    if _REGISTERED:
        return

    event.listen(AdminAudit, "after_insert", _notify_owner_after_audit_insert)
    _REGISTERED = True

