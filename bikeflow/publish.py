"""Write the two reporting tables to Tableau extract files, then read them back and compare."""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path

import duckdb
from tableauhyperapi import (
    Connection,
    CreateMode,
    HyperProcess,
    Inserter,
    Nullability,
    SqlType,
    TableDefinition,
    TableName,
    Telemetry,
)

from bikeflow.config import Settings

log = logging.getLogger(__name__)
EXTRACTS = {"trips_hourly": "mart_trips_hourly", "station_profile": "mart_station_profile"}
TABLE = TableName("Extract", "Extract")
HYPER_TYPES = {
    "VARCHAR": SqlType.text,
    "INTEGER": SqlType.int,
    "BIGINT": SqlType.big_int,
    "DOUBLE": SqlType.double,
    "DATE": SqlType.date,
}


def table_definition(columns: list[tuple[str, str]]) -> TableDefinition:
    return TableDefinition(
        TABLE,
        [
            TableDefinition.Column(name, HYPER_TYPES[kind](), Nullability.NULLABLE)
            for name, kind in columns
        ],
    )


def write_extract(db: duckdb.DuckDBPyConnection, model: str, target: Path, endpoint) -> int:
    # Hyper has no small integers or decimals here, so sums are read as DOUBLE.
    described = db.execute(f"describe {model}").fetchall()
    selects, columns = [], []
    for name, kind, *_ in described:
        final = kind if kind in HYPER_TYPES else "DOUBLE"
        selects.append(f'"{name}"::{final}')
        columns.append((name, final))
    rows = db.execute(f"select {', '.join(selects)} from {model}").fetchall()

    target.parent.mkdir(parents=True, exist_ok=True)
    with Connection(endpoint, str(target), CreateMode.CREATE_AND_REPLACE) as hyper:
        hyper.catalog.create_schema("Extract")
        definition = table_definition(columns)
        hyper.catalog.create_table(definition)
        with Inserter(hyper, definition) as inserter:
            inserter.add_rows(rows)
            inserter.execute()
        written = hyper.execute_scalar_query(f"select count(*) from {TABLE}")
    if written != len(rows):
        raise RuntimeError(f"{target.name}: wrote {written} of {len(rows)} rows")
    return written


def publish(settings: Settings) -> dict[str, int]:
    counts = {}
    with (
        tempfile.TemporaryDirectory() as logs,
        duckdb.connect(str(settings.warehouse), read_only=True) as db,
        HyperProcess(
            Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU, parameters={"log_dir": logs}
        ) as server,
    ):
        for name, model in EXTRACTS.items():
            target = settings.extracts / f"{name}.hyper"
            counts[name] = write_extract(db, model, target, server.endpoint)
            log.info("%s.hyper: %s rows, %.2f MB", name, f"{counts[name]:,}",
                     target.stat().st_size / 1e6)  # fmt: skip
    return counts
