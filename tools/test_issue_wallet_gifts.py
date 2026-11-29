import importlib.util
from pathlib import Path
import unittest
from sqlalchemy import create_engine, text

spec = importlib.util.spec_from_file_location(
    "gifts", Path(__file__).with_name("issue_wallet_gifts.py"))
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)


class Gifts(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        with self.engine.begin() as c:
            for sql in (
                "CREATE TABLE users (telegram_id BIGINT PRIMARY KEY, balance INTEGER NOT NULL)",
                "CREATE TABLE spend_requests (id INTEGER PRIMARY KEY, telegram_id BIGINT, reward_title TEXT, cost INTEGER, status TEXT, processed_at DATETIME)",
                "CREATE TABLE transactions (id INTEGER PRIMARY KEY, telegram_id BIGINT, amount INTEGER, operation_type TEXT, description TEXT, created_at DATETIME)",
                "CREATE TABLE spend_request_meta (request_id INTEGER PRIMARY KEY, owner_comment TEXT, updated_at DATETIME)",
                "CREATE TABLE wallet_notifications (id INTEGER PRIMARY KEY, telegram_id BIGINT, kind TEXT, title TEXT, body TEXT, is_read BOOLEAN, created_at DATETIME)",
                "CREATE TABLE admin_audit (id INTEGER PRIMARY KEY, action TEXT, target_telegram_id BIGINT, details TEXT, created_at DATETIME)",
                "CREATE TABLE telegram_relay_outbox (id INTEGER PRIMARY KEY, source_key TEXT UNIQUE, chat_id BIGINT, body TEXT, state TEXT, attempts INTEGER, created_at DATETIME)",
            ):
                c.execute(text(sql))
            c.execute(text("INSERT INTO users VALUES (11,100),(12,200)"))
            c.execute(text("INSERT INTO spend_requests VALUES (1,11,'🎁 Случайный подарок',450,'pending',NULL),(2,12,'🎁 Улучшенный подарок',800,'pending',NULL),(3,11,'🎁 Случайный подарок',450,'cancelled',NULL)"))
        g.metadata.create_all(self.engine)
        self.plan = [dict(id=1, uid=11, type="random", prize="coins250"),
                     dict(id=2, uid=12, type="improved", prize="discount30")]

    def tearDown(self):
        self.engine.dispose()

    def test_issue_repeat_and_queue_repeat(self):
        with self.engine.begin() as c:
            first = g.issue(c, self.plan, "test")
        with self.engine.begin() as c:
            second = g.issue(c, self.plan, "test")
            self.assertEqual(second[1]["code"], first[1]["code"])
            self.assertRegex(first[1]["code"], r"^[A-Z0-9]{7}$")
            self.assertEqual(c.execute(text("SELECT balance FROM users WHERE telegram_id=11")).scalar_one(), 350)
            self.assertEqual(c.execute(text("SELECT COUNT(*) FROM transactions")).scalar_one(), 1)
            self.assertEqual(c.execute(text("SELECT COUNT(*) FROM wallet_notifications")).scalar_one(), 2)
            self.assertEqual(c.execute(text("SELECT COUNT(*) FROM spend_request_meta")).scalar_one(), 2)
            self.assertEqual(c.execute(text("SELECT COUNT(*) FROM spend_requests WHERE status='fulfilled'")).scalar_one(), 2)
            g.queue(c, "test", 99)
            g.queue(c, "test", 99)
            self.assertEqual(c.execute(text("SELECT COUNT(*) FROM telegram_relay_outbox")).scalar_one(), 3)
            c.execute(text("UPDATE telegram_relay_outbox SET state='sent'"))
            self.assertTrue(all(row["state"] == "sent" for row in g.queue(c, "test", 99)))

    def test_invalid_plan_rolls_back_whole_batch(self):
        with self.assertRaises(ValueError):
            with self.engine.begin() as c:
                g.issue(c, [self.plan[0], dict(id=3, uid=11, type="random", prize="usa")], "test")
        with self.engine.connect() as c:
            self.assertEqual(c.execute(text("SELECT balance FROM users WHERE telegram_id=11")).scalar_one(), 100)
            self.assertEqual(c.execute(text("SELECT COUNT(*) FROM wallet_gift_grants")).scalar_one(), 0)

    def test_changed_plan_and_owner_rejected(self):
        with self.engine.begin() as c:
            g.issue(c, self.plan, "test")
        for plan in ([dict(id=1, uid=11, type="random", prize="usa")],
                     [dict(id=1, uid=12, type="random", prize="coins250")]):
            with self.assertRaises(ValueError):
                with self.engine.begin() as c:
                    g.issue(c, plan, "test")


if __name__ == "__main__":
    unittest.main()
