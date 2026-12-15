"""Restore a trusted custom-format backup on a disposable local PostgreSQL instance."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import time
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


def rehearse(archive, expected_sha256, output, max_restore_seconds):
    if output.exists() or max_restore_seconds <= 0:
        raise ValueError("Choose a new report path and a positive restore budget")
    if not re.fullmatch(r"[a-fA-F0-9]{64}", expected_sha256):
        raise ValueError("Provide the SHA256 from the trusted backup inventory")
    with archive.open("rb") as stream:
        if stream.read(5) != b"PGDMP":
            raise ValueError("A PostgreSQL custom-format archive is required")
        stream.seek(0)
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != expected_sha256.lower():
        raise ValueError("Archive checksum differs from the backup inventory")

    url = make_url(os.environ.get("SASTHOSETU_RESTORE_DATABASE_URL", ""))
    if (url.get_backend_name() != "postgresql" or url.host not in {"127.0.0.1", "::1", "localhost"}
            or url.database != "sasthosetu_restore_rehearsal" or url.query):
        raise ValueError("Use a local, disposable sasthosetu_restore_rehearsal PostgreSQL database")
    env = {key: value for key, value in os.environ.items() if not key.startswith("PG")}
    env.update(PGHOST=url.host, PGPORT=str(url.port or 5432), PGDATABASE=url.database,
               PGUSER=url.username or "postgres", PGPASSWORD=url.password or "")
    restore = str(Path(os.environ.get("PG_BIN", "")) / "pg_restore")
    engine = create_engine(url)
    inventory = text("""
        SELECT count(*) FROM pg_class c JOIN pg_namespace n ON c.relnamespace = n.oid
        WHERE c.relkind IN ('r', 'p', 'm', 'f') AND n.nspname NOT IN ('pg_catalog', 'information_schema')
          AND n.nspname NOT LIKE 'pg_toast%' AND n.nspname NOT LIKE 'pg_temp%'
    """)
    try:
        with engine.connect() as connection:
            lock = connection.execute(text("SELECT pg_try_advisory_lock(74392831892503715)")).scalar_one()
            if not lock or connection.execute(inventory).scalar_one():
                raise ValueError("The rehearsal database is in use or already contains data")
            started = time.perf_counter()
            result = subprocess.run(
                [restore, "--no-password", "--exit-on-error", "--single-transaction",
                 "--no-owner", "--no-acl", "--no-tablespaces", "--dbname", url.database, str(archive.resolve())],
                env=env, capture_output=True, timeout=max(300, max_restore_seconds * 2),
            )
            elapsed = time.perf_counter() - started
            tables = connection.execute(inventory).scalar_one()
            report = {
                "archive_sha256": digest,
                "restore_seconds": round(elapsed, 3),
                "budget_seconds": max_restore_seconds,
                "restore_succeeded": result.returncode == 0,
                "tables_restored": tables,
                "passed": result.returncode == 0 and tables > 0 and elapsed <= max_restore_seconds,
            }
            connection.execute(text("SELECT pg_advisory_unlock(74392831892503715)"))
        with output.open("x", encoding="utf-8") as file:
            json.dump(report, file, indent=2)
        return report
    finally:
        engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--max-restore-seconds", type=int, required=True)
    args = parser.parse_args()
    report = rehearse(args.archive, args.sha256, args.output, args.max_restore_seconds)
    print(json.dumps(report))
    if not report["passed"]:
        raise SystemExit(1)
