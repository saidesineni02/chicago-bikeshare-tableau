"""Paths, sources and the reporting window. Everything can be overridden by environment variable."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRIPS_URL = "https://divvy-tripdata.s3.amazonaws.com/{ym}-divvy-tripdata.zip"
WEATHER_URL = "https://noaa-ghcn-pds.s3.amazonaws.com/csv/by_station/{station}.csv"
OHARE = "USW00094846"


@dataclass(frozen=True)
class Settings:
    first_month: str = field(default_factory=lambda: os.getenv("BIKEFLOW_FIRST_MONTH", "2025-12"))
    last_month: str = field(default_factory=lambda: os.getenv("BIKEFLOW_LAST_MONTH", "2026-11"))
    data_dir: Path = field(
        default_factory=lambda: Path(os.getenv("BIKEFLOW_DATA_DIR", ROOT / "data")).resolve()
    )

    @property
    def landing(self) -> Path:
        return self.data_dir / "landing"

    @property
    def lake(self) -> Path:
        return self.data_dir / "lake"

    @property
    def warehouse(self) -> Path:
        return self.data_dir / "warehouse.duckdb"

    @property
    def extracts(self) -> Path:
        return self.data_dir / "extracts"

    @property
    def manifest(self) -> Path:
        return self.data_dir / "manifest.json"

    @property
    def start_date(self) -> date:
        return date.fromisoformat(self.first_month + "-01")

    @property
    def end_date_exclusive(self) -> date:
        """The first day after the reporting window."""
        return next_month(date.fromisoformat(self.last_month + "-01"))

    def months(self) -> list[str]:
        """Every month in the window, as YYYY-MM."""
        month, result = self.start_date, []
        while month < self.end_date_exclusive:
            result.append(month.strftime("%Y-%m"))
            month = next_month(month)
        if not result:
            raise ValueError(f"{self.first_month} is after {self.last_month}")
        return result


def next_month(day: date) -> date:
    return date(day.year + day.month // 12, day.month % 12 + 1, 1)
