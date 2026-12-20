"""Create a private, compressed PostgreSQL backup without exposing the password in argv."""
from __future__ import annotations

import os
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy.engine import make_url


def _query_value(value: object) -> str | None:
    if isinstance(value, (tuple, list)):
        value = value[0] if value else None
    return str(value) if value is not None else None


def main() -> int:
    raw_url = os.environ.get("DATABASE_URL", "").strip()
    if not raw_url:
        raise RuntimeError("DATABASE_URL is required for PostgreSQL backups")

    url = make_url(raw_url)
    if url.get_backend_name() != "postgresql":
        raise RuntimeError("DATABASE_URL must point to PostgreSQL")

    pg_dump = shutil.which("pg_dump")
    if not pg_dump:
        raise RuntimeError("pg_dump is missing; install a PostgreSQL client matching the server major version")

    if not url.database:
        raise RuntimeError("DATABASE_URL does not contain a database name")

    backup_dir = Path(os.environ.get("BACKUP_DIR", "/var/backups/cobalt-realty"))
    backup_dir.mkdir(parents=True, exist_ok=True)

    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    destination = backup_dir / f"cobalt-realty-{stamp}.dump"
    temporary = backup_dir / f"cobalt-realty-{stamp}.dump.partial"

    env = os.environ.copy()
    env["PGCONNECT_TIMEOUT"] = "15"
    if url.password is not None:
        env["PGPASSWORD"] = url.password

    for query_key, env_key in (
        ("sslmode", "PGSSLMODE"),
        ("sslrootcert", "PGSSLROOTCERT"),
        ("sslcert", "PGSSLCERT"),
        ("sslkey", "PGSSLKEY"),
    ):
        value = _query_value(url.query.get(query_key))
        if value:
            env[env_key] = value

    args = [
        pg_dump,
        "--format=custom",
        "--no-owner",
        "--no-acl",
        "--no-password",
        "--file",
        str(temporary),
        "--dbname",
        url.database,
    ]
    if url.host:
        args.extend(["--host", url.host])
    if url.port:
        args.extend(["--port", str(url.port)])
    if url.username:
        args.extend(["--username", url.username])

    try:
        subprocess.run(args, check=True, env=env)
        if not temporary.is_file() or temporary.stat().st_size == 0:
            raise RuntimeError("pg_dump produced an empty backup")
        os.replace(temporary, destination)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise

    retention_days = int(os.environ.get("BACKUP_RETENTION_DAYS", "14"))
    if retention_days < 1:
        raise ValueError("BACKUP_RETENTION_DAYS must be at least 1")
    cutoff = now - timedelta(days=retention_days)
    for old_backup in backup_dir.glob("cobalt-realty-*.dump"):
        modified = datetime.fromtimestamp(old_backup.stat().st_mtime, timezone.utc)
        if modified < cutoff:
            old_backup.unlink(missing_ok=True)

    print(f"PostgreSQL backup created: {destination} ({destination.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
