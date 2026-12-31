#!/usr/bin/env python3
"""One-time conversion of wallet balances, 5 old units to 1 nyancoin."""
from pathlib import Path
from dotenv import dotenv_values
from sqlalchemy import create_engine, text

app = Path.home() / "nyan-wallet-private/site-preparation"

def main():
    cfg = dotenv_values(app / ".env")
    engine = create_engine(cfg["DATABASE_URL"])
    try:
        with engine.begin() as c:
            schema = c.execute(text("SELECT current_schema()")).scalar_one()
            if schema != "nyan_schema_test":
                raise RuntimeError("Неожиданная схема. Конвертация отменена.")
            c.execute(text("SELECT pg_advisory_xact_lock(735104921)"))
            c.execute(text("LOCK TABLE users IN EXCLUSIVE MODE"))
            c.execute(text("CREATE TABLE IF NOT EXISTS nyan_currency_migrations (name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"))
            if c.execute(text("SELECT 1 FROM nyan_currency_migrations WHERE name='lapcoin_to_nyancoin_5_to_1'")).first():
                print("Уже конвертировано. Повторного списания нет.")
                return
            if c.execute(text("SELECT 1 FROM users WHERE balance IS NULL LIMIT 1")).first():
                raise RuntimeError("Обнаружены некорректные балансы. Изменений нет.")
            c.execute(text("CREATE TABLE nyan_balance_backup_5_to_1 AS SELECT telegram_id, balance AS old_balance FROM users"))
            stats = c.execute(text("SELECT count(*), coalesce(sum(balance::numeric),0) FROM users")).one()
            negative = c.execute(text("SELECT count(*) FROM users WHERE balance < 0")).scalar_one()
            c.execute(text("UPDATE users SET balance = ceil(greatest(balance, 0)::numeric / 5)::integer"))
            total = c.execute(text("SELECT coalesce(sum(balance::numeric),0) FROM users")).scalar_one()
            c.execute(text("INSERT INTO nyan_currency_migrations(name) VALUES ('lapcoin_to_nyancoin_5_to_1')"))
        print("ГОТОВО. Пользователей:", stats[0], "Было:", stats[1], "Стало:", total)
        print("Минус обнулён у пользователей:", negative)
        print("Дробные нянкоины округлены вверх. Старые балансы сохранены в nyan_balance_backup_5_to_1.")
    finally:
        engine.dispose()

if __name__ == "__main__":
    main()
