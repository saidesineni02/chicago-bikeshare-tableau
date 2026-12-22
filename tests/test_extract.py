import pytest
import requests

from bikeflow import extract as module
from bikeflow.config import Settings


class FakeResponse:
    def __init__(self, status=200, body=b"data", etag="v1"):
        self.status_code, self.body, self.headers = status, body, {"ETag": etag}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))

    def iter_content(self, _size):
        yield self.body


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(module.time, "sleep", lambda _: None)


def test_second_run_downloads_nothing(tmp_path, monkeypatch):
    def server(url, headers, **_):
        return FakeResponse(304 if headers.get("If-None-Match") == "v1" else 200)

    monkeypatch.setattr(module.requests, "get", server)
    settings = Settings("2026-10", "2026-11", tmp_path)
    assert module.extract(settings) == ["trips/2026-10", "trips/2026-11", "weather"]
    assert module.extract(settings) == []


def test_retries_a_busy_server(tmp_path, monkeypatch):
    replies = [FakeResponse(503), FakeResponse(200)]
    monkeypatch.setattr(module.requests, "get", lambda *a, **k: replies.pop(0))
    assert module.fetch("http://x", tmp_path / "f.zip", None) == "v1"


def test_missing_file_fails_at_once(tmp_path, monkeypatch):
    replies = [FakeResponse(404)]
    monkeypatch.setattr(module.requests, "get", lambda *a, **k: replies.pop(0))
    with pytest.raises(requests.HTTPError):
        module.fetch("http://x", tmp_path / "f.zip", None)
    assert not (tmp_path / "f.zip").exists()


def test_months_cross_the_year_end(tmp_path):
    settings = Settings("2025-11", "2026-02", tmp_path)
    assert settings.months() == ["2025-11", "2025-12", "2026-01", "2026-02"]
    assert settings.end_date_exclusive.isoformat() == "2026-03-01"
