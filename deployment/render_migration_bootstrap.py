"""Temporary authenticated restore gateway for a NEW Render database only.

No wallet imports, startup grants, polling, or Telegram messages. Remove the
migration start command after the staged copy has been verified and cut over.
"""
import hashlib
import hmac
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
from urllib.parse import urlsplit

from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Request
import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

app = FastAPI(title="Nyan Wallet migration", docs_url=None, redoc_url=None, openapi_url=None)
lock = threading.Lock()
state = {"phase": "waiting_for_backup"}


def authorize(key):
    expected = os.environ.get("NYAN_MIGRATION_KEY", "")
    if len(expected) < 32 or not hmac.compare_digest(key or "", expected):
        raise HTTPException(403, "Forbidden")


def database():
    url = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://", 1)
    host = urlsplit(url).hostname
    target = os.environ.get("NYAN_TARGET_DB_HOST", "")
    if not target.startswith("dpg-") or host != target:
        raise RuntimeError("Refusing a non-target database")
    return url


def existing_marker(connection):
    if connection.execute("SELECT to_regclass('public.nyan_render_migration')").fetchone()[0]:
        row = connection.execute("SELECT dump_sha256,report FROM public.nyan_render_migration WHERE id=1").fetchone()
        accepted = {os.environ["NYAN_MIGRATION_DUMP_SHA256"]}
        if os.environ.get("NYAN_MIGRATION_FINAL_SYNC") == "1":
            previous = os.environ.get("NYAN_MIGRATION_PREVIOUS_SHA256", "")
            if len(previous) != 64:
                raise RuntimeError("Previous verified backup identity missing")
            accepted.add(previous)
        if row and row[0] in accepted:
            return json.loads(row[1])
        raise RuntimeError("Unexpected migration marker")
    return None


def restore(path):
    try:
        url = database()
        with psycopg.connect(url, autocommit=True, connect_timeout=15) as connection:
            if not connection.execute("SELECT pg_try_advisory_lock(72491202)").fetchone()[0]:
                raise RuntimeError("Another migration owns the database lock")
            old = existing_marker(connection)
            if old and old["verified_dump_sha256"] == os.environ["NYAN_MIGRATION_DUMP_SHA256"]:
                state.update(phase="verified", report=old)
                return
            final_sync = bool(old) and os.environ.get("NYAN_MIGRATION_FINAL_SYNC") == "1"
            if final_sync:
                previous_counts = json.loads(os.environ["NYAN_MIGRATION_PREVIOUS_COUNTS_JSON"])
                actual_tables = {a+"."+b for a,b in connection.execute("""SELECT schemaname,tablename FROM pg_tables
                    WHERE schemaname !~ '^pg_' AND schemaname<>'information_schema'
                    AND NOT (schemaname='public' AND tablename='nyan_render_migration')""").fetchall()}
                if actual_tables != set(previous_counts):
                    raise RuntimeError("Preview table set changed; final sync refused")
                for name, count in previous_counts.items():
                    schema, table = name.split(".",1)
                    actual = connection.execute(sql.SQL("SELECT count(*) FROM {}.{}").format(
                        sql.Identifier(schema),sql.Identifier(table))).fetchone()[0]
                    if actual != count:
                        raise RuntimeError("Preview data changed; final sync refused")
            names = connection.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'").fetchall()
            if names and not final_sync:
                raise RuntimeError("Destination is not empty; no restore attempted")
            params = conninfo_to_dict(url)
            env = {k:v for k,v in os.environ.items() if not k.startswith("PG")}
            mapping = {"host":"PGHOST", "port":"PGPORT", "dbname":"PGDATABASE",
                       "user":"PGUSER", "password":"PGPASSWORD", "sslmode":"PGSSLMODE"}
            if set(params)-set(mapping):
                raise RuntimeError("Unexpected connection parameters")
            env.update({mapping[k]:str(v) for k,v in params.items()})
            env["PGCONNECT_TIMEOUT"] = "15"
            package = importlib.util.find_spec("pgserver")
            binary = Path(package.origin).parent / "pginstall/bin/pg_restore"
            binary.chmod(0o700)
            state.update(phase="restoring")
            clean_flags = ["--clean", "--if-exists"] if final_sync else []
            result = subprocess.run([str(binary), "--no-owner", "--no-acl", "--single-transaction",
                "--exit-on-error", *clean_flags, "--dbname", params["dbname"], str(path)], env=env,
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=600)
            if result.returncode:
                # Do not log SQL rows, connection strings or credential values.
                state.update(phase="failed", error="pg_restore failed; no partial transaction committed")
                return
            expected = json.loads(os.environ["NYAN_MIGRATION_COUNTS_JSON"])
            actual_names = {a+"."+b for a,b in connection.execute("""SELECT schemaname,tablename FROM pg_tables
                WHERE schemaname !~ '^pg_' AND schemaname<>'information_schema'""").fetchall()}
            actual_names.discard("public.nyan_render_migration")
            if actual_names != set(expected):
                raise RuntimeError("Restored table set differs from manifest")
            mismatches = []
            for name,count in expected.items():
                schema, table = name.split(".",1)
                actual = connection.execute(sql.SQL("SELECT count(*) FROM {}.{}").format(
                    sql.Identifier(schema),sql.Identifier(table))).fetchone()[0]
                if actual != count:
                    mismatches.append(name)
            if mismatches:
                raise RuntimeError("Restored row counts differ: "+",".join(mismatches))
            report = {"tables":len(expected), "users":expected["public.users"],
                      "countries":expected["public.nw_countries"], "requests":expected["public.nw_requests"],
                      "verified_dump_sha256":os.environ["NYAN_MIGRATION_DUMP_SHA256"],
                      "source_unchanged":True, "wallet_started":False}
            with connection.transaction():
                connection.execute("""CREATE TABLE IF NOT EXISTS public.nyan_render_migration
                    (id integer PRIMARY KEY, dump_sha256 text NOT NULL, report text NOT NULL)""")
                connection.execute("""INSERT INTO public.nyan_render_migration VALUES(1,%s,%s)
                    ON CONFLICT(id) DO UPDATE SET dump_sha256=excluded.dump_sha256,report=excluded.report""",
                    (os.environ["NYAN_MIGRATION_DUMP_SHA256"], json.dumps(report)))
            state.update(phase="verified", report=report)
    except Exception as error:
        state.update(phase="failed", error=type(error).__name__)
    finally:
        Path(path).unlink(missing_ok=True)
        lock.release()


@app.get("/")
@app.get("/api/health")
def health():
    return {"ok":True, "service":"Nyan Wallet migration", "wallet_started":False}


@app.get("/internal/migration/status")
def status(x_nyan_migration_key: str = Header(default="")):
    authorize(x_nyan_migration_key)
    if state["phase"] == "waiting_for_backup":
        with psycopg.connect(database(), autocommit=True, connect_timeout=15) as connection:
            old = existing_marker(connection)
            if old:
                state.update(phase="verified", report=old)
    return dict(state)


@app.post("/internal/migration/restore", status_code=202)
async def upload(request: Request, background_tasks: BackgroundTasks,
                 x_nyan_migration_key: str = Header(default="")):
    authorize(x_nyan_migration_key)
    if not lock.acquire(blocking=False):
        raise HTTPException(409,"Restore already running")
    path = None
    try:
        size = 0
        expected_size = int(os.environ["NYAN_MIGRATION_DUMP_BYTES"])
        if not 0 < expected_size <= 200*1024*1024:
            raise HTTPException(503,"Invalid expected dump size")
        digest = hashlib.sha256()
        with tempfile.NamedTemporaryFile(prefix="nyan-migration-", suffix=".dump", delete=False) as output:
            path = Path(output.name)
            async for chunk in request.stream():
                size += len(chunk)
                if size > expected_size:
                    raise HTTPException(413,"Dump larger than verified backup")
                digest.update(chunk)
                output.write(chunk)
        if size != expected_size or digest.hexdigest() != os.environ["NYAN_MIGRATION_DUMP_SHA256"]:
            raise HTTPException(400,"Dump checksum/size differs from verified backup")
        database()  # Reject any old/remote source DB configuration before scheduling.
        state.clear()
        state.update(phase="queued")
        background_tasks.add_task(restore,path)
        return {"accepted":True,"phase":"queued"}
    except BaseException:
        if path:
            path.unlink(missing_ok=True)
        lock.release()
        raise


if os.environ.get("NYAN_RUNTIME_MODE") == "world":
    from deployment.world_runtime import app
elif os.environ.get("NYAN_RUNTIME_MODE") == "wallet":
    from deployment.wallet_runtime import app
