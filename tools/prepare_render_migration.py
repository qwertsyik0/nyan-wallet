"""Read-only, private migration backup of the running wallet VPS.

Does not import server/, stop services, change the database, or contact Render.
The archive contains secrets: keep it private and never commit/upload it publicly.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import uuid
from datetime import datetime, timezone
from pathlib import Path


class BackupError(Exception):
    pass


def digest(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def code_filter(info):
    excluded = {".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache"}
    return None if excluded.intersection(Path(info.name).parts) else info


def find_client(name, server_major):
    candidates = list(Path("/usr/lib/postgresql").glob("*/bin/" + name))
    found = shutil.which(name)
    if found:
        candidates.append(Path(found))
    versions = []
    for candidate in set(candidates):
        result = subprocess.run([str(candidate), "--version"], capture_output=True, text=True)
        match = re.search(r"PostgreSQL\)?\s+(\d+)", result.stdout)
        if result.returncode == 0 and match and int(match[1]) >= server_major:
            versions.append((int(match[1]), str(candidate)))
    if not versions:
        raise BackupError(f"Install PostgreSQL client {server_major} or newer: {name} missing")
    return min(versions)[1]


def private_json(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    Path(path).chmod(0o600)


def libpq_environment(parameters):
    names = {"host":"PGHOST", "hostaddr":"PGHOSTADDR", "port":"PGPORT",
             "dbname":"PGDATABASE", "user":"PGUSER", "password":"PGPASSWORD",
             "sslmode":"PGSSLMODE", "sslrootcert":"PGSSLROOTCERT", "sslcert":"PGSSLCERT",
             "sslkey":"PGSSLKEY", "sslpassword":"PGSSLPASSWORD", "options":"PGOPTIONS",
             "connect_timeout":"PGCONNECT_TIMEOUT", "application_name":"PGAPPNAME",
             "target_session_attrs":"PGTARGETSESSIONATTRS", "channel_binding":"PGCHANNELBINDING",
             "passfile":"PGPASSFILE", "service":"PGSERVICE", "sslcrl":"PGSSLCRL"}
    unknown = set(parameters) - set(names)
    if unknown:
        raise BackupError("Unsupported connection options: " + ", ".join(sorted(unknown)))
    env = {k:v for k,v in os.environ.items() if not k.startswith("PG")}
    env.update({names[k]: str(v) for k,v in parameters.items()})
    env.setdefault("PGCONNECT_TIMEOUT", "10")
    return env


def main():
    if os.geteuid() != 0:
        raise BackupError("Run on root@qwertsyik, not the MJ Drive bot host")
    os.umask(0o077)
    def service(key):
        return subprocess.check_output(["systemctl", "show", "nyan-wallet", "-p", key,
                                         "--value"], text=True).strip()
    pid = service("MainPID")
    root = Path(service("WorkingDirectory"))
    if pid in ("", "0") or not root.is_absolute() or not (root / "server").is_dir():
        raise BackupError("Running nyan-wallet service or its working directory not found")
    from dotenv import dotenv_values
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import conninfo_to_dict
    runtime = dict(item.decode().split("=", 1) for item in
        Path("/proc", pid, "environ").read_bytes().split(b"\0") if b"=" in item)
    cfg = {**dotenv_values(root / ".env"), **runtime}
    url = cfg.get("DATABASE_URL", "").replace("postgresql+psycopg://", "postgresql://", 1)
    if not url.startswith(("postgres://", "postgresql://")):
        raise BackupError("PostgreSQL DATABASE_URL missing")
    conn_parameters = conninfo_to_dict(url)
    env = libpq_environment(conn_parameters)
    folder = Path("/root") / ("nyan-render-backup-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
                              + "-" + uuid.uuid4().hex[:6])
    folder.mkdir(mode=0o700)
    print("Preparing private backup:", folder, flush=True)
    with psycopg.connect(url, connect_timeout=10, autocommit=True) as conn:
        conn.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
        major = conn.info.server_version // 10000
        dump = find_client("pg_dump", major)
        restore = find_client("pg_restore", major)
        snapshot = conn.execute("SELECT pg_export_snapshot()").fetchone()[0]
        database_bytes = conn.execute("SELECT pg_database_size(current_database())").fetchone()[0]
        tables = conn.execute("""SELECT schemaname,tablename FROM pg_tables
            WHERE schemaname !~ '^pg_' AND schemaname <> 'information_schema'
            ORDER BY schemaname,tablename""").fetchall()
        names = {name for schema,name in tables if schema == "public"}
        if not {"users", "nw_countries", "nw_requests"}.issubset(names):
            raise BackupError("Expected wallet/World tables missing; check source database")
        counts = {}
        for schema,name in tables:
            counts[schema + "." + name] = conn.execute(sql.SQL("SELECT count(*) FROM {}.{}").format(
                sql.Identifier(schema), sql.Identifier(name))).fetchone()[0]
        archive = folder / "database.dump"
        with (folder / "pg_dump.stderr").open("wb") as log:
            result = subprocess.run([dump, "--format=custom", "--no-owner", "--no-acl",
                "--snapshot=" + snapshot, "--file=" + str(archive)], env=env,
                stdout=subprocess.DEVNULL, stderr=log)
        if result.returncode != 0 or not archive.is_file() or archive.stat().st_size == 0:
            raise BackupError("pg_dump failed; private diagnostic log saved in " + str(folder))
        result = subprocess.run([restore, "--list", str(archive)], capture_output=True)
        if result.returncode != 0:
            raise BackupError("pg_restore cannot read the dump; do not use this backup")
        (folder / "database-toc.txt").write_bytes(result.stdout)
        conn.execute("COMMIT")
    print("Database snapshot copied. Archiving code and settings...", flush=True)
    private_json(folder / "effective-settings.private.json", cfg)
    unit = subprocess.run(["systemctl", "cat", "nyan-wallet"], capture_output=True)
    if unit.returncode != 0:
        raise BackupError("Could not capture service configuration")
    (folder / "nyan-wallet.service.private.txt").write_bytes(unit.stdout)
    code = folder / "wallet-files.tar.gz"
    with tarfile.open(code, "w:gz", dereference=False) as tar:
        tar.add(root, arcname="nyan-wallet", filter=code_filter)
    payloads = ["database.dump", "database-toc.txt", "wallet-files.tar.gz",
                "effective-settings.private.json", "nyan-wallet.service.private.txt"]
    manifest = {"created_at": datetime.now(timezone.utc).isoformat(),
                "service": "nyan-wallet", "postgres_major": major,
                "source_database_bytes": database_bytes, "table_counts": counts,
                "files": {name: {"bytes": (folder/name).stat().st_size,
                                  "sha256": digest(folder/name)} for name in payloads},
                "live_server_unchanged": True,
                "restore_test": "pending: must restore to an empty destination before cutover",
                "scope": "Wallet VPS database, working directory and effective service settings; MJ Drive files require a separate backup"}
    private_json(folder / "manifest.json", manifest)
    bundle = folder / "nyan-wallet-migration.tar"
    with tarfile.open(bundle, "w") as tar:
        for name in payloads + ["manifest.json"]:
            tar.add(folder/name, arcname=name, recursive=False)
    with tarfile.open(bundle, "r") as tar:
        if set(tar.getnames()) != set(payloads + ["manifest.json"]):
            raise BackupError("Bundle member verification failed")
        for name in payloads:
            value = hashlib.sha256()
            stream = tar.extractfile(name)
            for block in iter(lambda: stream.read(1024*1024), b""):
                value.update(block)
            if value.hexdigest() != manifest["files"][name]["sha256"]:
                raise BackupError("Bundle checksum verification failed")
    report = {"backup": str(bundle), "bundle_sha256": digest(bundle),
              "bundle_bytes": bundle.stat().st_size, "postgres_major": major,
              "database_bytes": database_bytes, "tables": len(counts),
              "users": counts["public.users"], "countries": counts["public.nw_countries"],
              "requests": counts["public.nw_requests"], "source_server_running": service("MainPID") not in ("", "0"),
              "archive_checks": "passed", "restore_test": "not yet run"}
    private_json(folder / "report.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print("DONE. Share only this report; the archive/settings contain secrets.")


if __name__ == "__main__":
    try:
        main()
    except BackupError as error:
        raise SystemExit("BACKUP STOPPED: " + str(error))
    except Exception as error:
        raise SystemExit("BACKUP STOPPED: " + type(error).__name__ +
                         ". Source service/database were not modified.")
