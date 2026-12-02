"""Verified wallet copy; read-only owner preview until explicit cutover."""
import hmac
import importlib
import json
import os
import importlib.util
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from sqlalchemy import event
from starlette.background import BackgroundTask

STAGING = os.environ.get("NYAN_MIGRATION_STAGING") == "1"
if STAGING:
    os.environ["NYAN_RESTORE_SCHEMA_ONLY"] = "1"
else:
    os.environ.pop("NYAN_RESTORE_SCHEMA_ONLY", None)
if not os.environ.get("NYAN_AWARDS_BALLOT_JSON"):
    raise RuntimeError("Private ballot configuration missing")
url = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://", 1)
if urlsplit(url).hostname != os.environ["NYAN_TARGET_DB_HOST"]:
    raise RuntimeError("Wrong migration database")
with psycopg.connect(url, autocommit=True, connect_timeout=15) as check:
    marker = check.execute("SELECT dump_sha256,report FROM public.nyan_render_migration WHERE id=1").fetchone()
    if not marker or marker[0] != os.environ["NYAN_MIGRATION_DUMP_SHA256"]:
        raise RuntimeError("Verified restore marker missing")
    REPORT = json.loads(marker[1])

from server import backend_app as core

if STAGING:
    # This applies to every pooled connection used by the preview, not just HTTP
    # middleware. Accidental writes from a GET handler are rejected by Postgres.
    @event.listens_for(core.engine, "checkout")
    def make_read_only(connection, record, proxy):
        before = connection.autocommit
        connection.autocommit = True
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET default_transaction_read_only = on")
        finally:
            connection.autocommit = before

    # Include the existing routes without invoking startup seed/grant/reminder
    # registrars. Imports above load all models but staging guards skip DDL.
    for module_name in ("nyan_world", "world_hub", "world_news"):
        module = importlib.import_module("server." + module_name)
        core.app.include_router(module.router)

app = core.app


class PreviewGuard:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not STAGING:
            return await self.app(scope, receive, send)
        path = scope["path"]
        if scope["method"] not in ("GET", "HEAD", "OPTIONS"):
            return await JSONResponse({"detail":"Migration preview is read-only"}, status_code=503)(scope,receive,send)
        if path.startswith("/api/") and path != "/api/health" and scope["method"] != "OPTIONS":
            headers = dict(scope["headers"])
            raw = headers.get(b"x-telegram-init-data", b"").decode()
            try:
                user = core.verify_init_data(raw)
                if not core.is_owner(user["id"]):
                    raise ValueError()
            except Exception:
                return await JSONResponse({"detail":"Owner preview only"}, status_code=403)(scope,receive,send)
        return await self.app(scope,receive,send)


app.add_middleware(PreviewGuard)


@app.get("/internal/migration/export")
def export_migration_copy(request: Request):
    expected = os.environ.get("NYAN_MIGRATION_KEY", "")
    if not STAGING or len(expected) < 32 or not hmac.compare_digest(request.headers.get("X-Nyan-Migration-Key", ""), expected):
        raise HTTPException(403, "Forbidden")
    from psycopg.conninfo import conninfo_to_dict
    params = conninfo_to_dict(url)
    mapping = {"host":"PGHOST", "port":"PGPORT", "dbname":"PGDATABASE", "user":"PGUSER", "password":"PGPASSWORD", "sslmode":"PGSSLMODE"}
    if set(params)-set(mapping):
        raise HTTPException(503, "Unexpected database connection options")
    env = {k:v for k,v in os.environ.items() if not k.startswith("PG")}
    env.update({mapping[k]:str(v) for k,v in params.items()})
    package = importlib.util.find_spec("pgserver")
    binary = Path(package.origin).parent / "pginstall/bin/pg_dump"
    binary.chmod(0o700)
    descriptor, filename = tempfile.mkstemp(prefix="nyan-recovery-", suffix=".dump")
    try:
        with os.fdopen(descriptor, "wb") as stream:
            result = subprocess.run([str(binary), "--format=custom", "--no-owner", "--no-acl", "--dbname", params["dbname"]],
                                    env=env, stdout=stream, stderr=subprocess.PIPE, timeout=300)
        if result.returncode:
            raise HTTPException(503, "Recovery snapshot failed")
        return FileResponse(filename, filename="render-recovery.dump", background=BackgroundTask(Path(filename).unlink, missing_ok=True))
    except BaseException:
        Path(filename).unlink(missing_ok=True)
        raise


@app.get("/internal/migration/status")
def migration_status(request: Request):
    expected = os.environ.get("NYAN_MIGRATION_KEY", "")
    if len(expected)<32 or not hmac.compare_digest(request.headers.get("X-Nyan-Migration-Key", ""), expected):
        raise HTTPException(403,"Forbidden")
    with core.engine.connect() as connection:
        from sqlalchemy import text
        readonly = connection.execute(text("SHOW default_transaction_read_only")).scalar_one()
    return {"phase":"owner_preview" if STAGING else "active", "restore":REPORT,
            "read_only":readonly, "legacy_startup_tasks_disabled":os.environ.get("NYAN_SKIP_LEGACY_STARTUP_TASKS")=="1"}


ROOT = Path(__file__).resolve().parents[1]
ORIGINS = ("https://nyan-wallet-bridge.qwertsyik.workers.dev",
           "https://nyan-wallet-api.onrender.com",
           "https://nyan-wallet.tail327bb6.ts.net",
           "https://nyan-wallet-qwert.duckdns.org",
           "https://nyan-wallet-153-76-175-145.sslip.io")

# The old VPS exposes a readiness response at '/'. On the combined Render
# service the same path must open the wallet; '/api/health' remains available.
app.router.routes[:] = [route for route in app.router.routes if getattr(route, "path", None) != "/"]


@app.get("/")
def home():
    return public_asset("index.html")


@app.get("/{asset_path:path}")
def public_asset(asset_path: str):
    # Never serve the repository root as an unrestricted StaticFiles mount:
    # backend code, private settings and migration scripts must remain private.
    relative = Path(asset_path)
    if relative.is_absolute() or any(p in ("..", ".") or p.startswith(".") for p in relative.parts):
        raise HTTPException(404)
    suffix = relative.suffix.lower()
    if len(relative.parts)==1 and suffix in (".html", ".css", ".js"):
        target = ROOT / relative
        if not target.is_file():
            raise HTTPException(404)
        if suffix in (".html", ".js"):
            body = target.read_text(encoding="utf-8")
            for origin in ORIGINS:
                body = body.replace(origin, "")
            return Response(body, media_type="text/html" if suffix==".html" else "application/javascript",
                            headers={"Cache-Control":"no-store"})
        return FileResponse(target)
    if relative.parts and relative.parts[0] == "assets" and suffix in (".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif", ".woff", ".woff2", ".ttf", ".otf", ".mp4", ".html", ".css", ".js"):
        target = (ROOT / relative).resolve()
        if (ROOT / "assets").resolve() not in target.parents or not target.is_file():
            raise HTTPException(404)
        if suffix in (".html", ".js"):
            body = target.read_text(encoding="utf-8")
            for origin in ORIGINS:
                body = body.replace(origin, "")
            return Response(body, media_type="text/html" if suffix==".html" else "application/javascript",
                            headers={"Cache-Control":"no-store"})
        return FileResponse(target)
    raise HTTPException(404)
