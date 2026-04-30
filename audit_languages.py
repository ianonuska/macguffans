#!/usr/bin/env python3
"""Audit pass: walk every film in catalog.json that already has a video_url,
fetch the archive.org metadata for its archive_id, and run the same language
filter the new fetch_video_urls.py uses against the item title, the language
metadata field, and the chosen filename.

Reports — does not modify catalog.json. Use the same audit_durations.py
pattern: read-only diagnostic.
"""

import json
import sys
import time
import urllib.parse
from pathlib import Path

import fetch_video_urls as fvu

CATALOG = Path.home() / "macguffans" / "site" / "catalog.json"


def filename_from_url(url: str, identifier: str) -> str | None:
    prefix = f"https://archive.org/download/{identifier}/"
    if not url.startswith(prefix):
        return None
    return urllib.parse.unquote(url[len(prefix):])


def main() -> int:
    data = json.loads(CATALOG.read_text())
    films = data.get("films", [])

    flagged = []
    unverifiable = []
    ok = []
    no_url = []

    for i, film in enumerate(films, start=1):
        slug = film["slug"]
        archive_id = film.get("archive_id")
        url = film.get("video_url")
        language_pref = film.get("language_pref", fvu.DEFAULT_LANGUAGE)

        prefix = f"[{i:2d}/{len(films)}] {slug:32s}"

        if not url or not archive_id:
            print(f"{prefix} — no video_url, skipping")
            no_url.append(slug)
            continue

        if not language_pref:
            print(f"{prefix} — language_pref disabled, skipping")
            ok.append(slug)
            continue

        target_name = filename_from_url(url, archive_id)
        if target_name is None:
            print(f"{prefix} — url doesn't match archive_id pattern: {url}")
            unverifiable.append((slug, "url/archive_id mismatch"))
            continue

        try:
            meta = fvu.http_get_json(fvu.METADATA_URL.format(archive_id))
        except Exception as e:
            print(f"{prefix} — metadata fetch failed: {e}")
            unverifiable.append((slug, f"metadata fetch failed: {e}"))
            time.sleep(fvu.REQUEST_DELAY)
            continue

        item_title = (meta.get("metadata") or {}).get("title", "") or ""
        item_lang = (meta.get("metadata") or {}).get("language", "") or ""
        if isinstance(item_lang, list):
            item_lang = ", ".join(str(x) for x in item_lang)

        title_foreign = fvu.is_foreign_language(item_title)
        file_foreign = fvu.is_foreign_language(target_name)

        # archive.org's own language metadata field — strong signal when present
        lang_str = str(item_lang).strip().lower()
        archive_lang_foreign = False
        archive_lang_english = False
        if lang_str:
            # Common formats: "eng", "English", "fre", "French", "ita", "spa", etc.
            if lang_str in ("eng", "english", "en") or "english" in lang_str:
                archive_lang_english = True
            elif lang_str in ("fre", "french", "fra", "fr", "spa", "spanish",
                              "es", "ita", "italian", "it", "ger", "german",
                              "deu", "de", "por", "portuguese", "pt", "rus",
                              "russian", "ru", "jpn", "japanese", "ja"):
                archive_lang_foreign = True

        flags = []
        if title_foreign:
            flags.append(f"item title looks foreign ({item_title!r})")
        if file_foreign:
            flags.append(f"filename looks foreign ({target_name!r})")
        if archive_lang_foreign:
            flags.append(f"archive.org language={lang_str!r}")

        if flags:
            verdict = "FLAG"
            marker = "✗"
        else:
            verdict = "OK"
            marker = "✓"

        lang_display = f"lang={lang_str!r}" if lang_str else "lang=?"
        print(f"{prefix} — {marker} {verdict:4s} {lang_display}")
        if verdict == "FLAG":
            for flag in flags:
                print(f"      ! {flag}")
            flagged.append((slug, archive_id, target_name, item_title, lang_str, flags))
        else:
            ok.append(slug)

        time.sleep(fvu.REQUEST_DELAY)

    print()
    print("=" * 70)
    print(f"OK:           {len(ok):3d}")
    print(f"FLAGGED:      {len(flagged):3d}")
    print(f"Unverifiable: {len(unverifiable):3d}")
    print(f"No URL set:   {len(no_url):3d}")

    if flagged:
        print()
        print("FLAGGED — possible foreign-language file:")
        for slug, archive_id, fn, title, lang, flags in flagged:
            print(f"  - {slug}")
            print(f"      archive_id: {archive_id}")
            print(f"      filename:   {fn}")
            print(f"      item title: {title!r}")
            print(f"      lang field: {lang!r}")
            for flag in flags:
                print(f"      ! {flag}")

    if unverifiable:
        print()
        print("Unverifiable (manual check recommended):")
        for slug, reason in unverifiable:
            print(f"  - {slug}: {reason}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
