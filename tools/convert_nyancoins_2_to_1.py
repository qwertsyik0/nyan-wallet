#!/usr/bin/env python3
from pathlib import Path
from dotenv import dotenv_values
from sqlalchemy import create_engine, text

def main():
    cfg = dotenv_values(Path.home() / "nyan-wallet-private/site-preparation/.env")
    engine = create_engine(cfg["DATABASE_URL"])
    try:
        with engine.begin() as c:
            if c.execute(text("SELECT current_schema()")).scalar_one() != "nyan_schema_test":
                raise RuntimeError("Неожиданная схема. Изменений нет.")
            c.execute(text("SELECT pg_advisory_xact_lock(735104921)"))
            c.execute(text("LOCK TABLE users IN EXCLUSIVE MODE"))
            c.execute(text("CREATE TABLE IF NOT EXISTS nyan_currency_migrations (name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"))
            if c.execute(text("SELECT 1 FROM nyan_currency_migrations WHERE name='nyancoin_2_to_1'")).first():
                print("Уже выполнено. Балансы не изменены.")
                return
            if not c.execute(text("SELECT 1 FROM nyan_currency_migrations WHERE name='lapcoin_to_nyancoin_5_to_1'")).first():
                raise RuntimeError("Первая конвертация не отмечена. Изменений нет.")
            if c.execute(text("SELECT 1 FROM users WHERE balance IS NULL OR balance < 0 LIMIT 1")).first():
                raise RuntimeError("Есть отрицательные или пустые балансы. Изменений нет.")
            c.execute(text("CREATE TABLE nyan_balance_backup_2_to_1 AS SELECT telegram_id, balance AS old_balance FROM users"))
            before = c.execute(text("SELECT coalesce(sum(balance::numeric),0) FROM users")).scalar_one()
            c.execute(text("UPDATE users SET balance=ceil(balance::numeric / 2)::integer"))
            after = c.execute(text("SELECT coalesce(sum(balance::numeric),0) FROM users")).scalar_one()
            c.execute(text("INSERT INTO nyan_currency_migrations(name) VALUES ('nyancoin_2_to_1')"))
        print("ГОТОВО. Было:", before, "Стало:", after)
        print("Остатки округлены вверх. Резерв: nyan_balance_backup_2_to_1")
    finally:
        engine.dispose()

if __name__ == "__main__":
    main()
