"""Ingest signed sandbox partner files into a persistent quarantine snapshot."""

import argparse
import json
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from tools.synthetic_readiness import initialize_partner_store, intake


def ingest_file(database, partner, key, path, signature):
    if not re.fullmatch(r"DEMO-[A-Z]{1,20}", partner):
        raise ValueError("The sandbox requires a DEMO partner identifier")
    if len(key) < 32 or not re.fullmatch(r"[a-f0-9]{64}", signature):
        raise ValueError("A key of at least 32 bytes and a SHA256 signature are required")
    with path.open("rb") as file:
        body = file.read(250_001)
    return intake(database, partner, key, body, signature)


def feed_status(database, stale_seconds):
    return [
        {"partner": partner, "last_received_utc": timestamp, "stale": age > stale_seconds,
         "facilities": facilities, "unknown_capacity": unknown}
        for partner, timestamp, age, facilities, unknown in database.execute(
            "SELECT r.partner, r.received_at, unixepoch('now') - unixepoch(r.received_at), "
            "count(c.facility), sum(c.available IS NULL) "
            "FROM receipts r JOIN capacity c ON r.partner = c.partner GROUP BY r.partner ORDER BY r.partner"
        )
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    actions = parser.add_subparsers(dest="action", required=True)
    ingest = actions.add_parser("ingest")
    ingest.add_argument("partner")
    ingest.add_argument("batch", type=Path)
    ingest.add_argument("signature")
    status = actions.add_parser("status")
    status.add_argument("--stale-seconds", type=int, default=3600)
    args = parser.parse_args()
    with closing(sqlite3.connect(args.database)) as database:
        initialize_partner_store(database)
        if args.action == "status":
            if args.stale_seconds < 1:
                parser.error("The freshness threshold must be positive")
            print(json.dumps(feed_status(database, args.stale_seconds)))
            return
        try:
            key = bytes.fromhex(os.environ.get("SASTHOSETU_PARTNER_KEY_HEX", ""))
            result = ingest_file(database, args.partner, key, args.batch, args.signature)
        except ValueError as error:
            parser.error(str(error))
        print(json.dumps({"partner": args.partner, "result": result}))
        if result not in {"applied", "replay"}:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
