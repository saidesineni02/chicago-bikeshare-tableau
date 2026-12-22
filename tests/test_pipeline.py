"""Runs the real dbt project and Hyper export on the small fixture."""

import json

import duckdb
import pytest
from conftest import OCTOBER, trip, write_zip
from tableauhyperapi import Connection, HyperProcess, Telemetry

from bikeflow.cli import run_dbt
from bikeflow.lake import build_lake
from bikeflow.publish import publish


def query(settings, sql):
    with duckdb.connect(str(settings.warehouse), read_only=True) as db:
        return db.execute(sql).fetchall()


@pytest.fixture(scope="module")
def built(landed):
    build_lake(landed)
    run_dbt(landed)
    return landed


def test_each_rejected_row_has_a_reason(built):
    outcome = dict(query(built, "select outcome, source_rows from mart_row_accounting"))
    assert outcome == {
        "loaded": 126,  # 61 days of 2 commutes, plus shared, nodock, clock and renamed
        "shorter than 1 minute": 1,
        "longer than 24 hours": 1,
        "repeated in another file": 1,
        "starts outside the window": 1,
    }


def test_clock_change_trip_gets_its_hour_back(built):
    rows = query(
        built, "select duration_min, is_clock_change_fixed from fct_trips where ride_id = 'clock'"
    )
    assert rows == [(20.0, True)]


def test_replaced_station_becomes_one_place(built):
    assert query(built, "select count(*) from dim_station") == [(2,)]
    assert query(
        built, "select station_ids from dim_station where station_name = 'Main St & Office Ave'"
    ) == [(2,)]


def test_morning_flow_is_opposite_at_home_and_downtown(built):
    flow = dict(
        query(
            built,
            "select station_name, any_value(morning_net_bikes) from mart_station_profile "
            "where day_type = 'Workday' group by 1",
        )
    )
    assert flow["Oak St & Home Ave"] == pytest.approx(-1)
    assert flow["Main St & Office Ave"] > 0.9


def test_holiday_is_not_a_workday(built):
    rows = query(built, "select day_type from dim_date where date_day = '2026-11-26'")
    assert rows == [("Weekend or holiday",)]


def test_extracts_match_the_warehouse(built):
    counts = publish(built)
    with (
        HyperProcess(Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU) as server,
        Connection(server.endpoint, str(built.extracts / "trips_hourly.hyper")) as hyper,
    ):
        total = hyper.execute_scalar_query('select sum(trips) from "Extract"."Extract"')
    assert total == 126
    # Two stations, 24 hours. The fixture has too few weekend days for a weekend profile.
    assert counts["station_profile"] == 24 * 2


def test_reloading_a_corrected_month_does_not_double_count(built):
    corrected = [*OCTOBER, trip("extra", "2026-10-10 10:00:00.000", "2026-10-10 10:15:00.000")]
    write_zip(built.landing / "trips-2026-10.zip", corrected)
    manifest = json.loads(built.manifest.read_text())
    manifest["trips/2026-10"]["pending"] = True
    built.manifest.write_text(json.dumps(manifest))

    assert list(build_lake(built)) == ["trips/2026-10"]
    run_dbt(built)
    run_dbt(built)  # running again with nothing new must change nothing
    assert query(built, "select count(*) from fct_trips") == [(127,)]
