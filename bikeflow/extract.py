"""Download source files, skipping any file whose ETag has not changed since the last run."""

from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path

import requests

from bikeflow.config import OHARE, TRIPS_URL, WEATHER_URL, Settings

log = logging.getLogger(__name__)
RETRY_STATUS = {429, 500, 502, 503, 504}


def load_manifest(path: Path) -> dict:
    return json.loads(path.read_text()) if path.exists() else {}


def save_manifest(path: Path, manifest: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(manifest, indent=2, sort_keys=True))
    os.replace(tmp, path)


def fetch(url: str, target: Path, etag: str | None, attempts: int = 4) -> str | None:
    """Download url to target. Returns the new ETag, or None when the file is unchanged."""
    headers = {"If-None-Match": etag} if etag and target.exists() else {}
    for attempt in range(1, attempts + 1):
        try:
            with requests.get(url, headers=headers, stream=True, timeout=60) as response:
                if response.status_code == 304:
                    return None
                if response.status_code in RETRY_STATUS:
                    raise requests.ConnectionError(f"HTTP {response.status_code} from {url}")
                response.raise_for_status()
                target.parent.mkdir(parents=True, exist_ok=True)
                part = target.with_suffix(target.suffix + ".part")
                with part.open("wb") as handle:
                    for chunk in response.iter_content(1 << 20):
                        handle.write(chunk)
                # Rename only after a full download, so a crash never leaves half a file behind.
                os.replace(part, target)
                return response.headers.get("ETag", "")
        except (requests.ConnectionError, requests.Timeout) as error:
            if attempt == attempts:
                raise
            wait = 2**attempt
            log.warning("%s; retrying in %ss", error, wait)
            time.sleep(wait)
    raise AssertionError("unreachable")


def extract(settings: Settings) -> list[str]:
    """Fetch every source in the window. Returns the names of the sources that changed."""
    sources = {
        f"trips/{month}": (
            TRIPS_URL.format(ym=month.replace("-", "")),
            settings.landing / f"trips-{month}.zip",
        )
        for month in settings.months()
    }
    sources["weather"] = (WEATHER_URL.format(station=OHARE), settings.landing / "weather.csv")

    manifest, changed = load_manifest(settings.manifest), []
    for name, (url, target) in sources.items():
        etag = fetch(url, target, manifest.get(name, {}).get("etag"))
        if etag is None:
            log.info("%s unchanged", name)
            continue
        # The lake step clears "pending" once the file is safely converted.
        manifest[name] = {"etag": etag, "url": url, "bytes": target.stat().st_size, "pending": True}
        save_manifest(settings.manifest, manifest)
        changed.append(name)
        log.info("%s downloaded (%.1f MB)", name, target.stat().st_size / 1e6)
    return changed
