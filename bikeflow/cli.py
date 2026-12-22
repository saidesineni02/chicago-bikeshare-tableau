"""Command line entry point: bikeflow run, or one step at a time."""

from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path

from bikeflow.config import ROOT, Settings


def run_dbt(settings: Settings, full_refresh: bool = False) -> None:
    """Seed, build and test the models."""
    dbt = Path(sysconfig.get_path("scripts")) / "dbt"
    command = [
        str(dbt if dbt.exists() else shutil.which("dbt") or "dbt"),
        "build",
        "--project-dir", str(ROOT / "dbt"),
        "--profiles-dir", str(ROOT / "dbt"),
        "--vars",
        json.dumps(
            {
                "start_date": settings.start_date.isoformat(),
                "end_date_exclusive": settings.end_date_exclusive.isoformat(),
            }
        ),
    ]  # fmt: skip
    if full_refresh:
        command.append("--full-refresh")
    env = os.environ | {
        "BIKEFLOW_LAKE": settings.lake.as_posix(),
        "BIKEFLOW_WAREHOUSE": settings.warehouse.as_posix(),
    }
    subprocess.run(command, check=True, env=env)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bikeflow", description=__doc__)
    parser.add_argument("step", choices=["extract", "lake", "model", "publish", "workbook", "run"])
    parser.add_argument("--full-refresh", action="store_true", help="rebuild every month")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = Settings()

    from bikeflow.extract import extract
    from bikeflow.lake import build_lake

    if args.step in ("extract", "run"):
        extract(settings)
    if args.step in ("lake", "run"):
        build_lake(settings)
    if args.step in ("model", "run"):
        run_dbt(settings, args.full_refresh)
    if args.step in ("publish", "run"):
        from bikeflow.publish import publish

        publish(settings)
    if args.step in ("workbook", "run"):
        from bikeflow.workbook import build_workbook

        build_workbook(settings)
    return 0


if __name__ == "__main__":
    sys.exit(main())
