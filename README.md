# Chicago bike share: from trip files to Tableau

A data pipeline and Tableau workbook that show a bike share operations team which stations run out
of bikes, which fill up, and how weather changes demand. It processes 6.4 million public trips from
December 2025 to November 2026.

![Station balance dashboard](docs/images/station-balance.jpg)

## What the data shows

- **Bikes drain from homes to offices every workday morning.** Of 849 active stations, 129 lose at
  least 3 bikes between 6 and 10 AM and 96 gain at least 3. Franklin St & Monroe St gains 32.5 on an
  average workday. Clark St & Elm St loses 13.8.
- **Temperature matters more than rain.** Dry days with a high of 80°F or more average 28,848 trips.
  Dry days below freezing average 3,878. On days of 65 to 79°F, rain goes with 32% fewer trips.
- **Casual riders are the weather-sensitive group.** From days below freezing to days of 80°F or
  more, casual trips rise about 18 times and member trips about 5 times.

| Overview | Weather |
|---|---|
| ![Overview dashboard](docs/images/overview.jpg) | ![Weather dashboard](docs/images/weather.jpg) |

Open [`tableau/chicago_bikeshare.twbx`](tableau/chicago_bikeshare.twbx) in Tableau Public (free) or
Tableau Desktop. It was checked in Tableau Public 2023.3. On the Station balance dashboard, click a
station to see its average day.

## How it works

```mermaid
flowchart LR
    A[Divvy monthly zips] --> C[Landing files]
    B[NOAA daily weather] --> C
    C --> D[Parquet by month]
    D --> E[dbt on DuckDB<br/>staging, facts, dimensions]
    E --> F[Data tests]
    F --> G[Tableau Hyper extracts]
    G --> H[Tableau workbook]
```

| Step | Command | What it does |
|---|---|---|
| Extract | `bikeflow extract` | Downloads files. Skips any whose ETag has not changed. |
| Lake | `bikeflow lake` | Checks columns and dates, then writes Parquet, one folder per month. |
| Model | `bikeflow model` | Builds and tests the star schema with dbt. Reloads only changed months. |
| Publish | `bikeflow publish` | Writes two `.hyper` files and checks their row counts. |
| Workbook | `bikeflow workbook` | Generates the `.twbx` from [`workbook.py`](bikeflow/workbook.py). |

The tables, their grain and the measures are described in [docs/data-model.md](docs/data-model.md).

## Run it

You need Python 3.11 to 3.13 and about 2 GB of free disk space. No accounts or keys are needed.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
bikeflow run                     # all steps
pytest                           # tests on a small made-up sample
```

To use other months, set `BIKEFLOW_FIRST_MONTH` and `BIKEFLOW_LAST_MONTH` (for example `2026-01`).
If the window reaches past 2026, add that year's dates to `dbt/seeds/federal_holidays.csv`.

## Problems in the source data

| Problem | Size | What the pipeline does |
|---|---|---|
| The January 2026 zip holds a file named `202501-...csv` | 137,787 rows | Ignores the name and checks the dates inside |
| Trips shorter than 1 minute | 158,382 rows | Rejects them. Divvy says such trips may be false starts |
| Trips of 24 hours or more | 5,046 rows | Rejects them as likely lost or badly docked bikes |
| The same trip in two monthly files | 35 rows | Keeps one copy |
| Trips that "end before they start" when clocks go back | 249 rows | Adds the missing hour |
| A replaced station gets a new id | 44 places | Joins ids with the same name within 250 m |

Of 6,386,317 source rows, 6,222,845 (97.4%) are loaded. A dbt test fails if any row is neither
loaded nor rejected for a stated reason.

## Limits

- The files do not say how many bikes were docked, or when trucks moved bikes. The station numbers
  show pressure from riders, not empty docks.
- About 20% of trips have no start station, all of them on electric bikes, which can be parked away from a dock. They
  count in the totals but not in the station figures.
- Rain and trips are compared within temperature ranges. That is a comparison, not proof of cause.
- Weather is for O'Hare airport, not for each station.

## Data

Trips are from [Divvy](https://divvybikes.com/system-data) under its data license. Weather is from
[NOAA GHCN-Daily](https://registry.opendata.aws/noaa-ghcn/). This repository holds code and
summary tables only, not the trip files. This project is not affiliated with Divvy or Lyft.
