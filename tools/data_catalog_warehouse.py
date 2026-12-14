"""Build a local DuckDB catalog snapshot for provenance and coverage queries."""

import argparse
from pathlib import Path

import duckdb

from backend.app.modules.docs.data_catalog import data_catalog


def build_snapshot(destination: Path) -> list[tuple]:
    rows = data_catalog()
    with duckdb.connect(str(destination)) as database:
        database.begin()
        database.execute("""
            CREATE OR REPLACE TABLE dataset_catalog (
                id VARCHAR PRIMARY KEY, title VARCHAR, category VARCHAR,
                source_url VARCHAR, scope VARCHAR, artifact VARCHAR,
                records BIGINT, sha256 VARCHAR, source_owner VARCHAR,
                reuse_status VARCHAR, freshness VARCHAR, record_unit VARCHAR
            )
        """)
        database.executemany(
            """INSERT INTO dataset_catalog VALUES
            ($id, $title, $category, $source_url, $scope, $artifact, $records, $sha256,
             $source_owner, $reuse_status, $freshness, $record_unit)""",
            list(rows),
        )
        database.execute("""
            CREATE OR REPLACE VIEW catalog_coverage AS
            SELECT category, COUNT(*) AS datasets
            FROM dataset_catalog
            GROUP BY category
        """)
        database.commit()
        return database.execute("SELECT * FROM catalog_coverage ORDER BY category").fetchall()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="Dedicated DuckDB file for the public catalog")
    arguments = parser.parse_args()
    for category, count in build_snapshot(arguments.destination):
        print(f"{category}: {count}")
