"""Read-only, private migration backup of the running wallet VPS.

Does not import server/, change the database, or contact Render.
Services are paused only with explicit --pause-source for final cutover.
The archive contains secrets: keep it private and never commit/upload it publicly.
"""
import hashlib
import argparse
import json
import os
import re
import shutil
import subprocess
import tarfile
import uuid
from contextlib import contextmanager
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


def backup_connection(url, parameters, local_postgres=False):
    import psycopg
    if not local_postgres:
        return (psycopg.connect(url, connect_timeout=10, autocommit=True),
                libpq_environment(parameters), [])
    # Never redirect a remote database to an unrelated local cluster.
    host = parameters.get("host", "")
    if host not in ("", "localhost", "127.0.0.1", "::1", "/var/run/postgresql", "/run/postgresql", "/tmp"):
        raise BackupError("Local-postgres mode requires a local source database")
    fingerprint_sql = ("SELECT current_database(), "
        "(SELECT oid FROM pg_database WHERE datname=current_database()), "
        "pg_postmaster_start_time()")
    with psycopg.connect(url, connect_timeout=10, autocommit=True) as source:
        fingerprint = source.execute(fingerprint_sql).fetchone()
        port = source.execute("SELECT inet_server_port()").fetchone()[0] or source.info.port
        version = source.info.server_version
    socket = next((p for p in ("/var/run/postgresql", "/run/postgresql", "/tmp")
                   if Path(p, ".s.PGSQL." + str(port)).exists()), None)
    if not socket:
        raise BackupError("Source PostgreSQL Unix socket not found")
    import pwd
    try:
        account = pwd.getpwnam("postgres")
    except KeyError:
        raise BackupError("System postgres account not found") from None
    runuser = shutil.which("runuser")
    if not runuser:
        raise BackupError("runuser executable not found")
    connection_args = {"host": socket, "port": str(port), "dbname": fingerprint[0],
                       "user": "postgres", "sslmode": "disable", "passfile": "/dev/null"}
    original_uid, original_gid = os.geteuid(), os.getegid()
    connection = None
    try:
        # Peer-authenticate only the backup connection as the OS postgres user.
        # Restore root immediately so private files remain readable only by root.
        os.setegid(account.pw_gid)
        os.seteuid(account.pw_uid)
        connection = psycopg.connect(**connection_args, connect_timeout=10, autocommit=True)
    finally:
        os.seteuid(original_uid)
        os.setegid(original_gid)
    try:
        if (connection.info.server_version != version or
                connection.execute(fingerprint_sql).fetchone() != fingerprint):
            raise BackupError("Local PostgreSQL does not match the running app's database")
    except Exception:
        connection.close()
        raise
    return connection, libpq_environment(connection_args), [runuser, "-u", "postgres", "--"]


@contextmanager
def pause_source(enabled):
    if not enabled:
        yield
        return
    stopped = False
    try:
        # Configuration was captured from the running process before entering.
        stopped = True
        subprocess.run(["systemctl", "stop", "nyan-wallet"], check=True)
        state = subprocess.check_output(
            ["systemctl", "show", "nyan-wallet", "-p", "ActiveState", "--value"],
            text=True).strip()
        if state != "inactive":
            raise BackupError("Source did not stop cleanly")
        print("SOURCE PAUSED. It remains stopped after a successful final backup.", flush=True)
        yield
    except BaseException:
        # A failed backup must not strand the live service in maintenance.
        if stopped:
            subprocess.run(["systemctl", "start", "nyan-wallet"], check=True)
            print("Source restarted because final backup did not finish.", flush=True)
        raise


def main(local_postgres=False, pause=False):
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
    with pause_source(pause):
        return build_backup(cfg, root, service, local_postgres, pause)


def build_backup(cfg, root, service, local_postgres, pause):
    from psycopg import sql
    from psycopg.conninfo import conninfo_to_dict
    url = cfg.get("DATABASE_URL", "").replace("postgresql+psycopg://", "postgresql://", 1)
    if not url.startswith(("postgres://", "postgresql://")):
        raise BackupError("PostgreSQL DATABASE_URL missing")
    conn_parameters = conninfo_to_dict(url)
    folder = Path("/root") / ("nyan-render-backup-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
                              + "-" + uuid.uuid4().hex[:6])
    folder.mkdir(mode=0o700)
    print("Preparing private backup:", folder, flush=True)
    connection, env, dump_prefix = backup_connection(url, conn_parameters, local_postgres)
    with connection as conn:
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
        # Root opens the private archive. The postgres child writes only to the
        # inherited descriptor and never needs access to the private directory.
        with archive.open("wb") as output, (folder / "pg_dump.stderr").open("wb") as log:
            result = subprocess.run(dump_prefix + [dump, "--format=custom", "--no-owner", "--no-acl",
                "--snapshot=" + snapshot], env=env, cwd="/tmp", stdout=output, stderr=log)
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
                "live_server_unchanged": not pause,
                "source_paused_for_cutover": pause,
                "backup_role": "postgres via local peer authentication" if local_postgres else "application role",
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
              "archive_checks": "passed", "restore_test": "not yet run",
              "source_paused_for_cutover": pause}
    private_json(folder / "report.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print("DONE. The archive/settings contain secrets; keep them private.")
    if pause:
        print("SOURCE REMAINS PAUSED. Rollback before cutover: systemctl start nyan-wallet")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--local-postgres", action="store_true",
                        help="Read the verified local database as system postgres; do not change app grants")
    parser.add_argument("--pause-source", action="store_true",
                        help="Stop source API for final cutover; restart automatically if backup fails")
    args = parser.parse_args()
    try:
        main(local_postgres=args.local_postgres, pause=args.pause_source)
    except BackupError as error:
        raise SystemExit("BACKUP STOPPED: " + str(error))
    except Exception as error:
        raise SystemExit("BACKUP STOPPED: " + type(error).__name__ +
                         ". Backup did not finish; check source service status.")
