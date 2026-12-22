"""Convert landed files to Parquet, one folder per source month."""

from __future__ import annotations

import logging
import os
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from bikeflow.config import Settings
from bikeflow.extract import load_manifest, save_manifest

log = logging.getLogger(__name__)

TRIP_COLUMNS = [
    "ride_id", "rideable_type", "started_at", "ended_at",
    "start_station_name", "start_station_id", "end_station_name", "end_station_id",
    "start_lat", "start_lng", "end_lat", "end_lng", "member_casual",
]  # fmt: skip


class SourceError(RuntimeError):
    """The source file is not what the pipeline expects, so nothing was loaded from it."""


def csv_member(archive: zipfile.ZipFile) -> zipfile.ZipInfo:
    """Pick the one data file. The name inside is ignored because the publisher gets it wrong:
    the January 2026 archive holds a file called 202501-divvy-tripdata.csv."""
    members = [
        info
        for info in archive.infolist()
        if info.filename.endswith(".csv") and not info.filename.startswith("__MACOSX")
    ]
    if len(members) != 1:
        raise SourceError(f"{archive.filename}: expected 1 csv, found {len(members)}")
    return members[0]


def sql_text(value: object) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def convert_trips(zip_path: Path, month: str, lake: Path) -> int:
    """Write one month to Parquet as text columns, after checking that it is that month's data."""
    target = lake / "trips" / f"file_month={month}" / "trips.parquet"
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder, duckdb.connect() as db:
        with zipfile.ZipFile(zip_path) as archive:
            member = csv_member(archive)
            # Extract to a fixed name so a path inside the archive can never choose the location.
            csv_path = Path(folder) / "trips.csv"
            with archive.open(member) as source, csv_path.open("wb") as sink:
                while chunk := source.read(1 << 20):
                    sink.write(chunk)
        db.execute(
            f"create view src as select * from read_csv({sql_text(csv_path)}, "
            "header = true, all_varchar = true)"
        )
        columns = [row[0] for row in db.execute("describe src").fetchall()]
        if columns != TRIP_COLUMNS:
            raise SourceError(f"{zip_path.name}: columns changed to {columns}")

        # Files are cut by the date a trip ended, apart from a few trips around midnight.
        rows, share = db.execute(
            "select count(*), avg((ended_at[:7] = ?)::int) from src", [month]
        ).fetchone()
        if not rows or share < 0.95:
            raise SourceError(f"{zip_path.name}: {share or 0:.1%} of trips ended in {month}")

        part = target.with_suffix(".part")
        loaded_at = datetime.now(UTC).replace(tzinfo=None).isoformat()
        db.execute(
            f"copy (select *, {sql_text(member.filename)} as source_file, "
            f"timestamp {sql_text(loaded_at)} as loaded_at from src) "
            f"to {sql_text(part)} (format parquet, compression zstd)"
        )
    os.replace(part, target)
    return rows


def convert_weather(csv_path: Path, lake: Path) -> int:
    target = lake / "weather" / "weather.parquet"
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(".part")
    with duckdb.connect() as db:
        db.execute(
            f"copy (select * from read_csv({sql_text(csv_path)}, header = true, "
            f"all_varchar = true)) to {sql_text(part)} (format parquet, compression zstd)"
        )
        rows = db.execute(f"select count(*) from read_parquet({sql_text(part)})").fetchone()[0]
    os.replace(part, target)
    return rows


def build_lake(settings: Settings) -> dict[str, int]:
    """Convert every landed file that is still pending. Returns rows written per source."""
    manifest, written = load_manifest(settings.manifest), {}
    for name, entry in sorted(manifest.items()):
        if not entry.get("pending"):
            continue
        if name == "weather":
            rows = convert_weather(settings.landing / "weather.csv", settings.lake)
        else:
            month = name.removeprefix("trips/")
            rows = convert_trips(settings.landing / f"trips-{month}.zip", month, settings.lake)
        entry.update(pending=False, rows=rows)
        save_manifest(settings.manifest, manifest)
        written[name] = rows
        log.info("%s converted, %s rows", name, f"{rows:,}")
    return written
