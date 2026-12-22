"""A tiny fake source: two stations, two months, and one of each problem found in the real files."""

import json
import zipfile
from datetime import date, timedelta

import pytest

from bikeflow.config import Settings
from bikeflow.lake import TRIP_COLUMNS

DOWNTOWN = ("Main St & Office Ave", "CHI1", "41.88", "-87.63")
HOME = ("Oak St & Home Ave", "CHI2", "41.92", "-87.65")


def trip(ride_id, start, end, origin=HOME, target=DOWNTOWN, rider="member", bike="classic_bike"):
    return [ride_id, bike, start, end, *origin[:2], *target[:2], *origin[2:], *target[2:], rider]


def write_zip(path, rows, member="trips.csv", columns=TRIP_COLUMNS):
    lines = [columns, *rows]
    text = "\n".join(",".join(f'"{v}"' if v else "" for v in line) for line in lines) + "\n"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(member, text)
        archive.writestr("__MACOSX/._" + member, "junk")


def commutes(month, days, prefix):
    """One trip downtown at 8:00 and one home at 17:00 on each day."""
    rows = []
    for day in days:
        when = f"{month}-{day:02d}"
        rows.append(trip(f"{prefix}{day}a", f"{when} 08:00:00.000", f"{when} 08:20:00.000"))
        rows.append(
            trip(f"{prefix}{day}b", f"{when} 17:00:00.000", f"{when} 17:20:00.000", DOWNTOWN, HOME)
        )
    return rows


OCTOBER = commutes("2026-10", range(1, 32), "o") + [
    trip("shared", "2026-10-31 23:50:00.000", "2026-10-31 23:58:00.000"),
    trip("short", "2026-10-05 09:00:00.000", "2026-10-05 09:00:30.000"),
    trip("lost", "2026-10-05 09:00:00.000", "2026-10-07 09:00:00.000"),
    trip("early", "2026-09-30 23:55:00.000", "2026-10-01 00:05:00.000"),
    trip("nodock", "2026-10-06 09:00:00.000", "2026-10-06 09:30:00.000",
         ("", "", "41.90", "-87.60"), rider="casual", bike="electric_bike"),
]  # fmt: skip
NOVEMBER = commutes("2026-11", range(1, 31), "n") + [
    trip("shared", "2026-10-31 23:50:00.000", "2026-10-31 23:58:00.000"),
    # Clocks went back at 2:00 on 1 November 2026, so this 20 minute trip "ends" 40 minutes early.
    trip("clock", "2026-11-01 01:50:00.000", "2026-11-01 01:10:00.000"),
    trip("renamed", "2026-11-02 12:00:00.000", "2026-11-02 12:10:00.000",
         ("Main St & Office Ave*", "CHI9", "41.8801", "-87.63"), HOME),
]  # fmt: skip


def write_weather(path):
    lines, day = ["ID,DATE,ELEMENT,DATA_VALUE,M_FLAG,Q_FLAG,S_FLAG,OBS_TIME"], date(2026, 10, 1)
    while day < date(2026, 12, 1):
        for element, value in {"TMAX": 200, "TMIN": 100, "PRCP": 0, "SNOW": 0, "AWND": 40}.items():
            lines.append(f"X,{day:%Y%m%d},{element},{value},,,0,")
        day += timedelta(days=1)
    lines.append("X,20261001,TMAX,9999,,X,0,")  # rejected by NOAA's own checks
    path.write_text("\n".join(lines) + "\n")


@pytest.fixture(scope="session")
def landed(tmp_path_factory):
    """Settings for a data folder where every source has been downloaded but not converted."""
    settings = Settings("2026-10", "2026-11", tmp_path_factory.mktemp("data"))
    settings.landing.mkdir()
    # The November archive holds a wrongly named file, as the real January 2026 one does.
    write_zip(settings.landing / "trips-2026-10.zip", OCTOBER)
    write_zip(settings.landing / "trips-2026-11.zip", NOVEMBER, member="202511-trips.csv")
    write_weather(settings.landing / "weather.csv")
    names = ["trips/2026-10", "trips/2026-11", "weather"]
    settings.manifest.write_text(json.dumps({n: {"etag": "1", "pending": True} for n in names}))
    return settings
