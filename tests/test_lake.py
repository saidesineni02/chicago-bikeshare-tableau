import pytest
from conftest import OCTOBER, write_zip

from bikeflow.lake import TRIP_COLUMNS, SourceError, convert_trips


def test_wrong_month_is_refused(tmp_path):
    write_zip(tmp_path / "t.zip", OCTOBER)
    with pytest.raises(SourceError, match="ended in 2026-11"):
        convert_trips(tmp_path / "t.zip", "2026-11", tmp_path)
    assert not list(tmp_path.rglob("*.parquet"))


def test_changed_columns_are_refused(tmp_path):
    columns = ["trip_id", *TRIP_COLUMNS[1:]]
    write_zip(tmp_path / "t.zip", OCTOBER, columns=columns)
    with pytest.raises(SourceError, match="columns changed"):
        convert_trips(tmp_path / "t.zip", "2026-10", tmp_path)
