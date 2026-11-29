import importlib.util
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch
from urllib.parse import quote
import uuid

spec=importlib.util.spec_from_file_location("events",Path(__file__).with_name("world_events_20261129.py"))
events=importlib.util.module_from_spec(spec)
spec.loader.exec_module(events)

class EventLogic(unittest.TestCase):
    def test_verified_aliases_and_no_invented_values(self):
        base={"стабильность":75,"Стабильность":77,"экономика":60,"Экономика":64,
              "энергетика":75,"инфраструктура":65,"Инфраструктура":73}
        result=events.normalize("Казахстан",base)
        self.assertEqual(result,{"стабильность":77,"экономика":64,"энергетика":75,"инфраструктура":73})
        self.assertIn("Стабильность",base)
        base["Инфраструктура"]=74
        with self.assertRaises(ValueError):
            events.normalize("Казахстан",base)

    def test_effects_use_current_values(self):
        co={"name":"Россия","income":2000,"expense":1400,
            "indicators":{"стабильность":79,"экономика":78,"энергетика":95,"инфраструктура":75}}
        after,actual=events.calculate(co)
        self.assertEqual(after["income"],1900)
        self.assertEqual(after["expense"],1400)
        self.assertEqual(after["indicators"]["инфраструктура"],74)
        self.assertEqual(actual,{"инфраструктура":-1})
        self.assertEqual(co["income"],2000)
        self.assertEqual(co["indicators"]["инфраструктура"],75)

    def test_public_jobs_and_size(self):
        jobs=events.public_jobs()
        embassy=[j for j in jobs if j["topic"]!=5]
        self.assertEqual(len(embassy),16)
        self.assertEqual(len({j["topic"] for j in embassy}),16)
        self.assertEqual(len({j["key"] for j in jobs}),len(jobs))
        self.assertTrue(all(len(j["text"])<3500 for j in jobs))
        self.assertTrue(all(j["chat_id"]==-1006074926414 for j in jobs))
        news="\n".join(j["text"] for j in jobs if j["topic"]==5)
        for name in events.EVENTS:
            self.assertIn(events.EVENTS[name][1],news)

    def test_insufficient_income_rejected(self):
        with self.assertRaises(ValueError):
            events.calculate({"name":"Россия","income":0,"expense":100,
                "indicators":{"stability":50,"economy":50,"energy":50,"infrastructure":50}})

@unittest.skipUnless(os.getenv("WORLD_EVENTS_TEST_DATABASE_URL"),"PostgreSQL integration is opt-in")
class EventTransactions(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import create_engine,MetaData,Table,Column,Integer,BigInteger,String,Text,DateTime,text
        self.sa=__import__("sqlalchemy")
        url=os.environ["WORLD_EVENTS_TEST_DATABASE_URL"]
        self.admin=create_engine(url)
        self.schema="test_events_"+uuid.uuid4().hex
        with self.admin.begin() as c:
            c.execute(text("CREATE SCHEMA "+self.schema))
        self.engine=create_engine(url,connect_args={"options":"-csearch_path="+self.schema})
        m=MetaData()
        Table("nw_settings",m,Column("id",Integer,primary_key=True),Column("active_season_id",Integer))
        Table("nw_countries",m,Column("id",Integer,primary_key=True),Column("season_id",Integer),
            Column("name",String),Column("player_id",BigInteger),Column("budget",BigInteger),
            Column("income",BigInteger),Column("expense",BigInteger),Column("frozen",Integer),
            Column("indicators",Text))
        Table("nw_audit",m,Column("id",Integer,primary_key=True),Column("operation_id",String,unique=True),
            Column("actor_id",BigInteger),Column("kind",String),Column("payload",Text),Column("created_at",DateTime(timezone=True)))
        Table("nw_notices",m,Column("id",Integer,primary_key=True),Column("user_id",BigInteger),
            Column("body",Text),Column("is_read",Integer),Column("created_at",DateTime(timezone=True)))
        Table("telegram_relay_outbox",m,Column("id",Integer,primary_key=True),
            Column("source_key",String,unique=True),Column("chat_id",BigInteger),
            Column("body",Text),Column("state",String),Column("attempts",Integer),
            Column("created_at",DateTime(timezone=True)))
        m.create_all(self.engine)
        self.tables=m.tables
        with self.engine.begin() as c:
            c.execute(m.tables["nw_settings"].insert().values(id=1,active_season_id=1))
            for i,name in enumerate(events.EVENTS,1):
                indicators={"стабильность":70,"экономика":60,"энергетика":65,"инфраструктура":75}
                for label,(old,value) in events.VERIFIED.get(name,{}).items():
                    indicators.pop(label)
                    indicators.update(old)
                c.execute(m.tables["nw_countries"].insert().values(
                    id=i,season_id=1,name=name,player_id=None if name=="Польша" else 999 if name=="Россия" else 1000+i,
                    budget=10000,income=2000,expense=1000,frozen=int(name=="Польша"),
                    indicators=json.dumps(indicators)))
        self.config={"DATABASE_URL":url,"NYAN_TELEGRAM_RELAY_SECRET":"test-secret",
                     "OWNER_TELEGRAM_ID":"999"}

    def run_apply(self):
        with patch("subprocess.check_output",return_value=str(os.getpid())),patch(
                "dotenv.dotenv_values",return_value=self.config),patch(
                "sqlalchemy.create_engine",return_value=self.engine):
            events.apply()

    def tearDown(self):
        self.engine.dispose()
        with self.admin.begin() as c:
            c.execute(self.sa.text("DROP SCHEMA "+self.schema+" CASCADE"))
        self.admin.dispose()

    def test_commit_and_idempotency(self):
        self.run_apply()
        self.run_apply()
        with self.engine.connect() as c:
            self.assertEqual(c.execute(self.sa.text("SELECT count(*) FROM nw_audit")).scalar_one(),17)
            self.assertEqual(c.execute(self.sa.text("SELECT count(*) FROM nw_notices")).scalar_one(),30)
            self.assertEqual(c.execute(self.sa.text("SELECT count(*) FROM telegram_relay_outbox")).scalar_one(),30)
            self.assertEqual(c.execute(self.sa.text("SELECT sum(budget) FROM nw_countries")).scalar_one(),160000)
            ru=c.execute(self.sa.text("SELECT income,indicators FROM nw_countries WHERE name='Россия'")).one()
            self.assertEqual(ru.income,1900)
            self.assertEqual(json.loads(ru.indicators)["инфраструктура"],74)

    def test_unknown_country_rolls_back(self):
        with self.engine.begin() as c:
            c.execute(self.tables["nw_countries"].insert().values(id=100,season_id=1,name="Unknown",
                player_id=5000,budget=10000,income=1000,expense=100,indicators="{}"))
        with self.assertRaises(ValueError):
            self.run_apply()
        with self.engine.connect() as c:
            self.assertEqual(c.execute(self.sa.text("SELECT count(*) FROM nw_audit")).scalar_one(),0)
            self.assertEqual(c.execute(self.sa.text("SELECT count(*) FROM nw_notices")).scalar_one(),0)
            self.assertEqual(c.execute(self.sa.text("SELECT income FROM nw_countries WHERE name='Россия'")).scalar_one(),2000)

if __name__=="__main__":
    unittest.main()
