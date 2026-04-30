#!/usr/bin/env python3
"""Audit pass: walk every film in catalog.json that already has a video_url,
fetch the archive.org metadata for its archive_id, look up the specific file
the URL points to, parse its 'length' field, and flag any whose duration is
less than 80% of the catalog's runtime_minutes.

This does NOT re-resolve anything. It only reports.
"""

import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import fetch_video_urls as fvu

CATALOG = Path.home() / "macguffans" / "site" / "catalog.json"


def filename_from_url(url: str, identifier: str) -> str | None:
    """Pull the filename out of an archive.org download URL and percent-decode."""
    prefix = f"https://archive.org/download/{identifier}/"
    if not url.startswith(prefix):
        return None
    return urllib.parse.unquote(url[len(prefix):])


def find_file_record(files: list, target_name: str) -> dict | None:
    for f in files:
        if f.get("name") == target_name:
            return f
    return None


def main() -> int:
    data = json.loads(CATALOG.read_text())
    films = data.get("films", [])

    bad = []
    unverifiable = []
    ok = []
    no_url = []

    for i, film in enumerate(films, start=1):
        slug = film["slug"]
        title = film["title"]
        runtime = film.get("runtime_minutes")
        archive_id = film.get("archive_id")
        url = film.get("video_url")

        prefix = f"[{i:2d}/{len(films)}] {slug:30s}"
        if not url or not archive_id:
            print(f"{prefix} — no video_url, skipping")
            no_url.append(slug)
            continue

        if not runtime:
            print(f"{prefix} — no runtime_minutes in catalog, skipping")
            unverifiable.append((slug, "no runtime in catalog"))
            continue

        threshold = runtime * 60 * fvu.DURATION_FRACTION

        target_name = filename_from_url(url, archive_id)
        if target_name is None:
            print(f"{prefix} — url doesn't match archive_id pattern: {url}")
            unverifiable.append((slug, f"url/archive_id mismatch"))
            continue

        try:
            meta = fvu.http_get_json(fvu.METADATA_URL.format(archive_id))
        except Exception as e:
            print(f"{prefix} — metadata fetch failed: {e}")
            unverifiable.append((slug, f"metadata fetch failed: {e}"))
            time.sleep(fvu.REQUEST_DELAY)
            continue

        files = meta.get("files", [])
        rec = find_file_record(files, target_name)
        if rec is None:
            print(f"{prefix} — file not in item: {target_name}")
            unverifiable.append((slug, f"file not in item: {target_name}"))
            time.sleep(fvu.REQUEST_DELAY)
            continue

        length_raw = rec.get("length")
        duration = fvu.parse_length(length_raw)
        if duration is None:
            print(f"{prefix} — runtime {runtime}m, file length unknown ({length_raw!r})  ?")
            unverifiable.append((slug, f"file has no parseable length"))
            time.sleep(fvu.REQUEST_DELAY)
            continue

        dur_min = duration / 60
        ratio = duration / (runtime * 60)
        verdict = "OK" if duration >= threshold else "BAD"
        marker = "✓" if verdict == "OK" else "✗"
        print(
            f"{prefix} — runtime {runtime:>3}m, file {dur_min:6.1f}m "
            f"({ratio*100:5.1f}%)  {marker} {verdict}"
        )
        if verdict == "OK":
            ok.append(slug)
        else:
            bad.append((slug, runtime, dur_min, ratio, archive_id, target_name))

        time.sleep(fvu.REQUEST_DELAY)

    print()
    print("=" * 70)
    print(f"OK:           {len(ok):3d}")
    print(f"BAD:          {len(bad):3d}")
    print(f"Unverifiable: {len(unverifiable):3d}")
    print(f"No URL set:   {len(no_url):3d}")

    if bad:
        print()
        print("BAD — file duration < 80% of catalog runtime:")
        for slug, runtime, dur_min, ratio, archive_id, fn in bad:
            print(f"  - {slug}: catalog={runtime}m  file={dur_min:.1f}m ({ratio*100:.1f}%)")
            print(f"      archive_id={archive_id}")
            print(f"      file={fn}")

    if unverifiable:
        print()
        print("Unverifiable (manual check recommended):")
        for slug, reason in unverifiable:
            print(f"  - {slug}: {reason}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
