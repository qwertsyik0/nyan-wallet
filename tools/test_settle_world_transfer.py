import importlib.util
from pathlib import Path
import unittest
from sqlalchemy import create_engine, text

spec = importlib.util.spec_from_file_location("settlement", Path(__file__).with_name("settle_world_transfer.py"))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class Transfer(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        with self.engine.begin() as c:
            for sql in (
                "CREATE TABLE nw_settings(id INTEGER PRIMARY KEY,active_season_id INTEGER)",
                "CREATE TABLE nw_countries(id INTEGER PRIMARY KEY,season_id INTEGER,name TEXT,player_id BIGINT,budget BIGINT)",
                "CREATE TABLE nw_requests(id INTEGER PRIMARY KEY,season_id INTEGER,country_id INTEGER,author_id BIGINT,kind TEXT,title TEXT,body TEXT,status TEXT,revision INTEGER,comment TEXT,effects TEXT,due_at TEXT,created_at DATETIME,updated_at DATETIME)",
                "CREATE TABLE nw_request_history(id INTEGER PRIMARY KEY,request_id INTEGER,actor_id BIGINT,body TEXT,created_at DATETIME)",
                "CREATE TABLE nw_ledger(id INTEGER PRIMARY KEY,season_id INTEGER,country_id INTEGER,delta BIGINT,balance_after BIGINT,reason TEXT,group_key TEXT,reversal_of INTEGER,actor_id BIGINT,created_at DATETIME)",
                "CREATE TABLE nw_audit(id INTEGER PRIMARY KEY,operation_id TEXT UNIQUE,actor_id BIGINT,kind TEXT,payload TEXT,created_at DATETIME)",
                "CREATE TABLE nw_notices(id INTEGER PRIMARY KEY,user_id BIGINT,body TEXT,is_read INTEGER,created_at DATETIME)",
                "CREATE TABLE telegram_relay_outbox(id INTEGER PRIMARY KEY,source_key TEXT UNIQUE,chat_id BIGINT,body TEXT,state TEXT,attempts INTEGER,created_at DATETIME)",
            ):
                c.execute(text(sql))
            c.execute(text("INSERT INTO nw_settings VALUES(1,1)"))
            c.execute(text("INSERT INTO nw_countries VALUES(1,1,'A',11,1000),(2,1,'B',12,2000)"))

    def tearDown(self):
        self.engine.dispose()

    def test_conservation_author_history_notices_and_repeat(self):
        with self.engine.begin() as c:
            data, changed = module.settle(c, "A", "B", 600, "goods", "order1", 99)
        self.assertTrue(changed)
        with self.engine.begin() as c:
            repeated, changed = module.settle(c, "A", "B", 600, "goods", "order1", 99)
            self.assertFalse(changed)
            self.assertEqual(repeated, data)
            self.assertEqual(c.execute(text("SELECT sum(budget) FROM nw_countries")).scalar_one(), 3000)
            self.assertEqual(c.execute(text("SELECT budget FROM nw_countries WHERE id=1")).scalar_one(), 400)
            self.assertEqual(c.execute(text("SELECT sum(delta) FROM nw_ledger")).scalar_one(), 0)
            self.assertEqual(c.execute(text("SELECT author_id FROM nw_requests")).scalar_one(), 11)
            for table, count in (("nw_requests",1),("nw_request_history",1),("nw_ledger",2),("nw_notices",2),("telegram_relay_outbox",2)):
                self.assertEqual(c.execute(text("SELECT count(*) FROM " + table)).scalar_one(), count)
        with self.assertRaises(ValueError):
            with self.engine.begin() as c:
                module.settle(c, "A", "B", 500, "goods", "order1", 99)

    def test_insufficient_budget_has_no_side_effects(self):
        with self.assertRaises(ValueError):
            with self.engine.begin() as c:
                module.settle(c, "A", "B", 1001, "goods", "order2", 99)
        with self.engine.connect() as c:
            self.assertEqual(c.execute(text("SELECT count(*) FROM nw_requests")).scalar_one(), 0)
            self.assertEqual(c.execute(text("SELECT count(*) FROM nw_ledger")).scalar_one(), 0)


if __name__ == "__main__":
    unittest.main()
