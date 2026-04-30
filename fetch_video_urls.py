#!/usr/bin/env python3
"""
fetch_video_urls.py — one-time script to resolve archive.org video URLs
for every film in ~/macguffans/site/catalog.json.

For each film we search archive.org, pick the most-downloaded item whose
title matches, read that item's file list, pick the best playable h.264
MP4 under ~2 GB, and write `archive_id` + `video_url` back into the
catalog entry. Films that can't be resolved are left untouched so a
human can handle them.

Usage:
    python3 fetch_video_urls.py

Prints a per-film trace and a final summary.
"""

import json
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

CATALOG = Path.home() / "macguffans" / "site" / "catalog.json"
SEARCH_URL = "https://archive.org/advancedsearch.php"
METADATA_URL = "https://archive.org/metadata/{}"
USER_AGENT = "macguffans-catalog-bot/1.0 (hello@macguffans.com)"
MAX_FILE_SIZE = 5_000_000_000  # 5 GB — skip files bigger than this
MIN_FILE_SIZE = 5_000_000      # 5 MB — skip obvious thumbnails / previews
MAX_CANDIDATES = 5              # walk this many search hits looking for MP4
REQUEST_DELAY = 0.4             # polite pause between api calls
TIMEOUT = 60
DURATION_FRACTION = 0.80        # file duration must be ≥ this fraction of catalog runtime
DEFAULT_LANGUAGE = "english"    # default per-film language preference

# Language-filter vocabulary. Matched against ASCII-folded lowercased text from
# the archive.org item title and the file name.
#
# SUBSTRINGS are matched anywhere in the haystack — used for multi-letter words
# unlikely to appear inside unrelated English filenames after ASCII-folding.
# TOKENS are matched only as standalone tokens after splitting on non-alnum
# characters — used for short codes like "VF" or "ESP" that would otherwise
# false-match inside longer words.
FOREIGN_SUBSTRINGS = (
    "comedie",       # "comédie" after ASCII-fold
    "policiere",     # "policière" after ASCII-fold
    "francais",      # "français" after ASCII-fold
    "espanol",       # "español" after ASCII-fold
    "italiano",
    "deutsch",
    "portugues",     # "português" after ASCII-fold
    "spanish",
    "french",
    "italian",
    "german",
    "russian",
    "japanese",
    "chinese",
    "korean",
    "doblada",
    "doblado",
    "doppiato",
    "doublage",
    "vostfr",        # version originale sous-titrée français
    "untertitel",
    "sottotitoli",
    "synchronfassung",
)
FOREIGN_TOKENS = frozenset({
    "vf", "vff", "vfq",            # French dub markers
    "esp", "spa",                  # Spanish
    "ita",                         # Italian
    "ger", "deu",                  # German
    "fre", "fra",                  # French
    "por",                         # Portuguese
    "rus",                         # Russian
    "jpn", "jap",                  # Japanese
    "kor",                         # Korean
    "chi", "zho",                  # Chinese
    "dub", "dubbed",               # generic dub markers
})

ENGLISH_SUBSTRINGS = ("english",)
ENGLISH_TOKENS = frozenset({"eng"})

_TOKEN_SPLIT_RE = re.compile(r"[^a-z0-9]+")


def ascii_safe(s: str) -> str:
    """Strip diacritics so 'Häxan' becomes 'Haxan' for archive.org search."""
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")


def _fold_text(text: str) -> tuple[str, set[str]]:
    """Lowercased ASCII-folded text plus its non-empty alnum tokens."""
    if not text:
        return "", set()
    folded = ascii_safe(text).lower()
    tokens = {t for t in _TOKEN_SPLIT_RE.split(folded) if t}
    return folded, tokens


def has_foreign_markers(text: str) -> bool:
    """True if `text` contains any foreign-language indicator."""
    folded, tokens = _fold_text(text)
    if not folded:
        return False
    if any(s in folded for s in FOREIGN_SUBSTRINGS):
        return True
    return bool(tokens & FOREIGN_TOKENS)


def has_english_markers(text: str) -> bool:
    """True if `text` contains any explicit English-language indicator."""
    folded, tokens = _fold_text(text)
    if not folded:
        return False
    if any(s in folded for s in ENGLISH_SUBSTRINGS):
        return True
    return bool(tokens & ENGLISH_TOKENS)


def is_foreign_language(text: str) -> bool:
    """Reject when foreign markers are present and English markers are absent.

    Used to filter out French-dub / Spanish-dub / etc. archive.org items at
    both item-title and file-name granularity. Items that are silent on
    language entirely (most American uploads) return False — the filter only
    fires when a foreign marker is explicitly present.
    """
    return has_foreign_markers(text) and not has_english_markers(text)


def parse_length(value) -> float | None:
    """Parse an archive.org file 'length' field into seconds.

    archive.org reports lengths in two formats:
      - bare seconds as a string, e.g. "6524.6" or "108"
      - HH:MM:SS or MM:SS strings, e.g. "01:48:44" or "3:14"
    Returns None if value is missing or unparseable so the caller can fall
    back to best-effort behavior.
    """
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    if ":" in s:
        parts = s.split(":")
        try:
            nums = [float(p) for p in parts]
        except ValueError:
            return None
        if len(nums) == 3:
            h, m, sec = nums
            return h * 3600 + m * 60 + sec
        if len(nums) == 2:
            m, sec = nums
            return m * 60 + sec
        return None
    try:
        return float(s)
    except ValueError:
        return None


def http_get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return json.load(resp)


def search_identifiers(title: str, year: int) -> list[str]:
    """Return an ordered list of candidate archive.org item ids.

    We prefer title-phrase + year matches first, then fall back to title-only,
    then free text. Within each tier we sort by downloads so popular rips
    surface first. The caller walks the list and picks the first item that
    actually has a playable MP4 — necessary because the top result sometimes
    has only .flv or .mkv files.
    """
    safe_title = ascii_safe(title).replace('"', "")
    tiers = [
        f'title:("{safe_title}") AND year:{year} AND mediatype:movies',
        f'title:("{safe_title}") AND mediatype:movies',
        f'"{safe_title}" {year} mediatype:movies',
    ]
    seen: set[str] = set()
    ordered: list[str] = []
    for query in tiers:
        params = {
            "q": query,
            "fl[]": ["identifier"],
            "rows": str(MAX_CANDIDATES),
            "page": "1",
            "output": "json",
            "sort[]": "downloads desc",
        }
        url = SEARCH_URL + "?" + urllib.parse.urlencode(params, doseq=True)
        try:
            data = http_get_json(url)
        except Exception:
            continue
        for doc in data.get("response", {}).get("docs", []):
            ident = doc.get("identifier")
            if ident and ident not in seen:
                seen.add(ident)
                ordered.append(ident)
        if len(ordered) >= MAX_CANDIDATES:
            break
    return ordered[:MAX_CANDIDATES]


def pick_best_mp4(
    files: list,
    min_duration_seconds: float | None = None,
    language_pref: str | None = DEFAULT_LANGUAGE,
) -> str | None:
    """From an archive.org metadata file list, pick the best playable MP4.

    Criteria: .mp4 extension, h.264-ish format, no sample/thumb/preview in the
    name, size between 5 MB and 2 GB. If `min_duration_seconds` is provided,
    files whose archive.org "length" field parses to a value below that
    threshold are rejected — this catches trailers and clips that would
    otherwise pass the size check. Files with a missing or unparseable length
    field are accepted (best-effort, since most full uploads have it).

    If `language_pref` is "english", filenames containing foreign-language
    indicators (without English markers) are rejected. Pass `None` to disable
    the language filter for this call.

    Largest surviving candidate wins.
    """
    apply_english_filter = (language_pref or "").lower() == "english"
    candidates = []
    for f in files:
        name = f.get("name", "") or ""
        fmt = (f.get("format") or "").lower()
        size_str = f.get("size") or "0"
        try:
            size = int(size_str)
        except (ValueError, TypeError):
            size = 0

        lower = name.lower()
        if not lower.endswith(".mp4"):
            continue
        if any(tag in lower for tag in ("sample", "thumb", "preview")):
            continue
        # format has to be h.264 or generic mpeg4 — reject e.g. "Matroska"
        if "h.264" not in fmt and "mpeg4" not in fmt and "mp4" not in fmt:
            continue
        if size < MIN_FILE_SIZE or size > MAX_FILE_SIZE:
            continue
        if min_duration_seconds is not None:
            duration = parse_length(f.get("length"))
            if duration is not None and duration < min_duration_seconds:
                continue
        if apply_english_filter and is_foreign_language(name):
            continue
        candidates.append((size, name, fmt))

    if not candidates:
        return None
    # Prefer "h.264 ia" / "h.264" derivatives over generic mpeg4 originals,
    # then largest.
    def sort_key(c):
        size, name, fmt = c
        h264_score = 1 if "h.264" in fmt else 0
        return (h264_score, size)

    candidates.sort(key=sort_key, reverse=True)
    return candidates[0][1]


def build_video_url(identifier: str, filename: str) -> str:
    # archive.org handles spaces + most specials, but quote to be safe
    return f"https://archive.org/download/{identifier}/{urllib.parse.quote(filename)}"


def resolve_film(film: dict) -> tuple[str | None, str | None, str | None]:
    """Return (identifier, video_url, error). error is None on success.

    Walks up to MAX_CANDIDATES search results and returns the first one whose
    item has a playable MP4 in its file list. Two filters apply:

      - duration: if the catalog entry has a runtime_minutes field, files
        whose duration is less than DURATION_FRACTION of that runtime are
        rejected. Catches trailers and clips.
      - language: if `language_pref` (default "english") is set, items whose
        title indicates a foreign-language version (without an English marker)
        are skipped entirely, and individual files within accepted items are
        also filtered. Films can opt out by setting "language_pref": null in
        the catalog entry.
    """
    title = film["title"]
    year = film["year"]
    runtime_minutes = film.get("runtime_minutes")
    if runtime_minutes:
        min_duration_seconds = runtime_minutes * 60 * DURATION_FRACTION
    else:
        min_duration_seconds = None
    language_pref = film.get("language_pref", DEFAULT_LANGUAGE)
    apply_english_filter = (language_pref or "").lower() == "english"
    try:
        candidates = search_identifiers(title, year)
    except Exception as e:
        return None, None, f"search failed: {e}"
    if not candidates:
        return None, None, "no search result"

    last_identifier = None
    last_error = "no suitable mp4 in any candidate"
    for identifier in candidates:
        last_identifier = identifier
        time.sleep(REQUEST_DELAY)
        try:
            meta = http_get_json(METADATA_URL.format(identifier))
        except Exception as e:
            last_error = f"metadata fetch failed: {e}"
            continue
        if apply_english_filter:
            item_title = (meta.get("metadata") or {}).get("title", "")
            if is_foreign_language(item_title):
                last_error = f"item title indicates foreign language: {item_title!r}"
                continue
        files = meta.get("files", [])
        if not files:
            last_error = "no files in item metadata"
            continue
        filename = pick_best_mp4(
            files,
            min_duration_seconds=min_duration_seconds,
            language_pref=language_pref,
        )
        if filename:
            return identifier, build_video_url(identifier, filename), None
    return last_identifier, None, last_error


def main() -> int:
    if not CATALOG.exists():
        print(f"catalog not found at {CATALOG}", file=sys.stderr)
        return 1

    with CATALOG.open() as f:
        data = json.load(f)

    films = data.get("films", [])
    resolved = []
    failed = []

    for i, film in enumerate(films, start=1):
        slug = film["slug"]
        title = film["title"]
        year = film["year"]
        print(f"[{i:2d}/{len(films)}] {slug}  —  {title} ({year})")
        identifier, video_url, err = resolve_film(film)
        if identifier and video_url:
            film["archive_id"] = identifier
            film["video_url"] = video_url
            resolved.append((slug, identifier, video_url))
            print(f"           ✓ {identifier}")
            print(f"           → {video_url}")
        else:
            hint = f" (found item: {identifier})" if identifier else ""
            failed.append((slug, identifier, err))
            print(f"           ✗ {err}{hint}")
        time.sleep(REQUEST_DELAY)

    with CATALOG.open("w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")

    print()
    print("=" * 60)
    print(f"Resolved:            {len(resolved):3d} / {len(films)}")
    print(f"Needs manual lookup: {len(failed):3d} / {len(films)}")
    if failed:
        print()
        print("Unresolved films:")
        for slug, identifier, err in failed:
            marker = f" [found {identifier}]" if identifier else ""
            print(f"  - {slug}: {err}{marker}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
