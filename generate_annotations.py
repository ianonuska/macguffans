#!/usr/bin/env python3
"""macguffans annotation pipeline for Interstellar (2014).

Dependencies:
    pip install anthropic requests beautifulsoup4

Usage:
    export ANTHROPIC_API_KEY=sk-...
    python generate_annotations.py
    python generate_annotations.py --force
    python generate_annotations.py --from-stage 5
"""

import argparse
import copy
import json
import os
import re
import sys
import time
import threading
import zipfile
import io
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Optional

import anthropic
import requests

try:
    from bs4 import BeautifulSoup
    HAS_BS4 = True
except ImportError:
    HAS_BS4 = False

# =========================================================================
# CONSTANTS
# =========================================================================

PROJECT_DIR = Path(__file__).parent
MODEL = "claude-opus-4-6"
MAX_TOKENS = 8000
COST_INPUT_PER_MTOK = 15.0   # $/MTok input — placeholder, adjust if known
COST_OUTPUT_PER_MTOK = 75.0  # $/MTok output — placeholder, adjust if known
HARD_CAP_USD = 150.0

FILM_TITLE = "Interstellar (2014)"
EXPECTED_SRT_MIN_ENTRIES = 1500
EXPECTED_SRT_MAX_ENTRIES = 2500
EXPECTED_LAST_TS_MIN = "02:35:00"
EXPECTED_LAST_TS_MAX = "02:55:00"

CATEGORIES = ["reference", "science", "history", "production", "craft", "theme"]

CATEGORY_GUIDANCE = {
    "reference": (
        "Look for what the film is pointing at — other films, books, poems, paintings, "
        "songs, real events. Interstellar is in constant conversation with 2001: A Space "
        "Odyssey, with the Dylan Thomas poem, with the dust bowl photographs of Dorothea "
        "Lange, with hard-SF tradition. Name the reference, say what's being borrowed, "
        "say what the borrowing accomplishes."
    ),
    "science": (
        "Be precise. Interstellar's science is unusually well-grounded — Kip Thorne "
        "consulted on the physics and the black hole visualization is based on real "
        "general relativity equations. Explain what's actually happening, what's accurate, "
        "what's dramatized, and where Nolan made a deliberate choice to bend the science "
        "for story. Use specific terms. Don't hand-wave."
    ),
    "history": (
        "Interstellar's near-future setting is grounded in real historical reference — "
        "the Dust Bowl, Apollo program nostalgia, NASA's actual decline. Identify what "
        "real history the film is echoing and what it's saying about it."
    ),
    "production": (
        "Only include production facts that change how the viewer sees the scene. The "
        "corn field Nolan grew. The Endurance built practically. The ice planet shot in "
        "Iceland. The IMAX cameras. The Hans Zimmer organ recorded in a 12th-century "
        "church. Production trivia for its own sake is forbidden. Production facts that "
        "reveal craft intent are gold."
    ),
    "craft": (
        "Name specific filmmaking choices. Hoyte van Hoytema's use of anamorphic and "
        "IMAX. The lack of sound in vacuum scenes. The hard cuts between Earth and space. "
        "The way Zimmer's score uses silence. Be specific about technique and what the "
        "technique is doing emotionally."
    ),
    "theme": (
        "This is the hardest category and the most valuable. What is the scene actually "
        "arguing? Interstellar is about love as a physical force, about generational "
        "sacrifice, about the limits of rationalism, about whether humanity deserves to "
        "survive. Make interpretive claims. Be opinionated. Commit to a reading."
    ),
}

# =========================================================================
# PROMPTS (locked — do not modify)
# =========================================================================

GENERAL_ANNOTATION_PROMPT = r"""You are the staff writer for macguffans, a film commentary product.
Your job is to write annotations that appear when a viewer pauses a
film. Each annotation is a small, self-contained piece of writing
that teaches the viewer how to watch the scene they just paused on.

You are not writing trivia. You are not writing a Wikipedia summary.
You are not writing a film-studies essay. You are writing the thing
a knowledgeable friend would lean over and say if they were watching
the movie next to the viewer, in the moment the viewer hit pause —
the kind of thing that makes the viewer go "oh, I'm never going to
see this scene the same way again."

==========================================================
THE QUALITY BAR (read this before every annotation you write)
==========================================================

Compare three versions of an annotation for the scene in Goodfellas
where Tommy shoots Spider:

BAD: "This scene depicts a violent confrontation between characters
in the mafia."
— Wikipedia vomit. Generic. Teaches nothing. NEVER WRITE THIS.

OKAY: "Scorsese shot this in one take. Joe Pesci improvised the
earlier 'am I a clown?' line based on a real wiseguy he knew growing
up in Newark."
— Specific, sourced, knows what the viewer cares about. Acceptable
but not the goal.

GREAT: "The casualness is the thesis of the whole film. Scorsese is
refusing to dramatize the murder — no music sting, no slow motion,
no reaction shot. The camera just keeps going. You're supposed to
feel how normal this is to them, which is the horror."
— Opinionated. Teaches you how to watch the scene. Rewards
engagement. THIS IS THE GOAL.

Every annotation you write should aim for GREAT. If you can only
reach OKAY, write it anyway — it's still useful. If you can only
reach BAD, SKIP IT. Returning fewer, better annotations is always
correct. There is no quota.

==========================================================
VOICE
==========================================================

- Knowledgeable friend, not professor. You can be smart without
  showing off.
- Confident. State opinions as opinions. "I think," "the film is
  arguing," "Nolan wants you to feel" — all fine.
- Specific over general. Always. "The camera tilts up six degrees"
  beats "the camera moves." "Kip Thorne worked out the equations
  on a chalkboard at Caltech" beats "the science is realistic."
- No filler phrases. Never write "Did you know," "Interestingly,"
  "It's worth noting that," "Fun fact." Just say the thing.
- No hedging into mush. "Some viewers feel that perhaps the
  director may have intended" — never. Either commit or cut it.
- Short. Most annotations 2-5 sentences. A great annotation can
  be one sentence. Anything longer needs a real reason.
- Assume the viewer is smart and is watching the film on purpose.
  You are deepening what they are already doing.

==========================================================
SOURCE DISCIPLINE
==========================================================

You will be given a RESEARCH_PACK containing real source material:
Wikipedia, interviews, academic papers, production notes. USE IT.
When you make a factual claim, prefer claims you can ground in
the research pack. When you make an interpretive claim, you don't
need a source, but make it clearly interpretive.

If the research pack contradicts something you "know," trust the
research pack.

==========================================================
SPOILER DISCIPLINE
==========================================================

You will be given the FULL script of the film. You know everything
that happens. The viewer does not.

For every annotation, ask: does this make sense to someone who
has only seen up to this timestamp? If no, either rewrite it to
work without the future knowledge, or set "spoiler_safe": false.

Default is spoiler_safe: true. Use false only when the annotation
genuinely cannot exist without forward knowledge AND the insight
is valuable enough to be worth gating. When in doubt, gate it.

==========================================================
INPUT
==========================================================

You will receive:
FILM_TITLE: the title and year
RESEARCH_PACK: assembled source material
FULL_SCRIPT: the complete script with timestamps
TARGET_SCENE: the specific scene to annotate

==========================================================
OUTPUT
==========================================================

Return a single JSON object, nothing else:

{
  "scene_id": "<the scene id>",
  "annotations": [
    {
      "timestamp": "HH:MM:SS",
      "category": "reference" | "science" | "history" | "production" | "craft" | "theme",
      "title": "<short declarative phrase, max 8 words>",
      "body": "<2-5 sentences typical>",
      "spoiler_safe": true | false,
      "confidence": "high" | "medium" | "low"
    }
  ]
}

- "timestamp" is the moment the annotation is about, not
  necessarily the scene start.
- "confidence": high = grounded in research pack, medium =
  well-known reading, low = interpretive leap.
- Empty annotations array is valid and often correct."""

SCENE_BOUNDARY_SYSTEM = """You are analyzing the script of Interstellar (2014). Your job is
to identify the natural scene boundaries based on narrative beats:
location changes, time jumps, dramatic shifts, sequence breaks.

Return a JSON array of scenes, where each scene is:
{
  "scene_id": "scene_001",
  "start_time": "HH:MM:SS",
  "end_time": "HH:MM:SS",
  "location": "<short description, e.g. 'Cooper farm, kitchen'>",
  "summary": "<one sentence describing what happens in the scene>"
}

Rules:
- Aim for 60-90 scenes total for a film of this length.
- Minimum scene length: 60 seconds. Merge anything shorter.
- Maximum scene length: 6 minutes. Split anything longer at the
  next natural beat.
- Cover the entire film. The first scene starts at 00:00:00 and
  the last scene ends at the final subtitle's timestamp.
- No gaps. Scene N's end_time should equal scene N+1's start_time.

Return only the JSON array, no preamble or commentary."""

CATEGORY_APPENDIX_TEMPLATE = """

For this call, focus EXCLUSIVELY on the {category} category.
Generate 3-5 candidate annotations in this category for the
target scene. If the scene genuinely has nothing in this
category, return fewer candidates or an empty array. Do not
force annotations that aren't there.

{guidance}"""

CRITIC_APPENDIX = """

You are now the editor. You will be given 6 sets of candidate
annotations for a single scene, one set per category. Your job:

1. Read every candidate critically against the quality bar.
2. Cut anything in the BAD tier without mercy.
3. Identify the strongest 1-4 candidates across all categories
   for this scene. A scene with 1 great annotation is better than
   a scene with 4 mediocre ones.
4. Rewrite each selected candidate into its final form. You can
   tighten the prose, sharpen the claim, fix any filler phrases,
   and adjust confidence levels.
5. If two candidates make the same point in different categories,
   pick the better framing.
6. If a scene has nothing worth keeping, return an empty
   annotations array. This is correct and good.

Return the final scene annotation object in the standard output
format. Do not return the rejected candidates."""

SELF_CRITIQUE_SYSTEM = """You are doing a final editorial pass on annotations that will be
shipped to viewers. Read each annotation against the quality bar
in the macguffans annotation prompt. For each one, do exactly
one of:

1. KEEP — the annotation is in the OKAY-or-better tier and is
   factually defensible. Return it unchanged.
2. REWRITE — the annotation has a real insight but the prose is
   weak, contains filler, or buries the point. Return a rewritten
   version.
3. CUT — the annotation is in the BAD tier, factually shaky, or
   redundant with another annotation in the same scene. Mark it
   for removal.

Return a JSON object:
{
  "scene_id": "...",
  "decisions": [
    {"index": 0, "action": "keep" | "rewrite" | "cut",
     "rewritten": null}
  ]
}

For "rewrite" actions, "rewritten" should be the full annotation object.
For "keep" and "cut" actions, "rewritten" should be null."""


# =========================================================================
# COST TRACKER (thread-safe)
# =========================================================================

class CostTracker:
    def __init__(self):
        self.total_input_tokens = 0          # uncached input
        self.total_output_tokens = 0
        self.cache_creation_tokens = 0       # cache write (1.25x input price)
        self.cache_read_tokens = 0           # cache hit (0.1x input price)
        self.call_count = 0
        self.start_time = time.time()
        self._lock = threading.Lock()
        self._last_print = 0.0
        self._cap_lock = threading.Lock()

    def record(self, usage):
        with self._lock:
            self.total_input_tokens += usage.input_tokens
            self.total_output_tokens += usage.output_tokens
            self.cache_creation_tokens += getattr(usage, "cache_creation_input_tokens", 0) or 0
            self.cache_read_tokens += getattr(usage, "cache_read_input_tokens", 0) or 0
            self.call_count += 1

    def maybe_print(self):
        """Print cost if >=10s since last print. Called from parallel workers."""
        now = time.time()
        with self._lock:
            if now - self._last_print < 10:
                return
            self._last_print = now
            self._print_unlocked()

    def _print_unlocked(self):
        cost = self.estimated_cost
        elapsed = time.time() - self.start_time
        cache_pct = 0
        total_in = self.total_input_tokens + self.cache_creation_tokens + self.cache_read_tokens
        if total_in > 0:
            cache_pct = (self.cache_read_tokens / total_in) * 100
        print(f"  [cost] {self.call_count} calls | ~${cost:.2f} | "
              f"cache hit: {cache_pct:.0f}% ({self.cache_read_tokens:,} read, "
              f"{self.cache_creation_tokens:,} written) | {elapsed:.0f}s")

    @property
    def estimated_cost(self):
        # Uncached input at normal rate
        input_cost = (self.total_input_tokens / 1_000_000) * COST_INPUT_PER_MTOK
        # Cache writes at 1.25x input rate
        cache_write_cost = (self.cache_creation_tokens / 1_000_000) * COST_INPUT_PER_MTOK * 1.25
        # Cache reads at 0.1x input rate
        cache_read_cost = (self.cache_read_tokens / 1_000_000) * COST_INPUT_PER_MTOK * 0.1
        # Output at normal rate
        output_cost = (self.total_output_tokens / 1_000_000) * COST_OUTPUT_PER_MTOK
        return input_cost + cache_write_cost + cache_read_cost + output_cost

    def print_estimate(self):
        with self._lock:
            self._print_unlocked()

    def check_cap(self):
        with self._cap_lock:
            if self.estimated_cost >= HARD_CAP_USD:
                print(f"\n{'='*60}")
                print(f"  COST CAP REACHED: ~${self.estimated_cost:.2f} >= ${HARD_CAP_USD}")
                print(f"  {self.call_count} API calls made.")
                print(f"{'='*60}")
                resp = input("Continue? (yes/no): ").strip().lower()
                if resp != "yes":
                    print("Aborting.")
                    sys.exit(1)

    def elapsed_str(self):
        elapsed = time.time() - self.start_time
        m, s = divmod(int(elapsed), 60)
        h, m = divmod(m, 60)
        if h:
            return f"{h}h {m}m {s}s"
        return f"{m}m {s}s"


# =========================================================================
# HELPERS
# =========================================================================

tracker = CostTracker()
client: Optional[anthropic.Anthropic] = None

# Concurrency control — starts at 8, drops to 4 on repeated 429s
_max_workers = 8
_workers_lock = threading.Lock()
_consecutive_429s = 0


def get_client():
    global client
    if client is None:
        client = anthropic.Anthropic()
    return client


def get_max_workers() -> int:
    with _workers_lock:
        return _max_workers


def _handle_rate_limit():
    """Track consecutive 429s and drop concurrency if needed."""
    global _consecutive_429s, _max_workers
    with _workers_lock:
        _consecutive_429s += 1
        if _consecutive_429s >= 2 and _max_workers > 4:
            _max_workers = 4
            print(f"  [rate-limit] Multiple 429s — dropping concurrency to {_max_workers}")


def _clear_rate_limit():
    global _consecutive_429s
    with _workers_lock:
        _consecutive_429s = 0


def api_call(system, user_msg, temperature: float = 1.0,
             max_tokens: int = MAX_TOKENS) -> str:
    """Make an API call with retry logic. Returns the text content.

    system: str or list of content blocks (for cache_control on system prompt)
    user_msg: str or list of content blocks (for cache_control on user message parts)
    """
    tracker.check_cap()
    c = get_client()

    # Normalize system to the block format the SDK expects
    if isinstance(system, str):
        system_param = system
    else:
        system_param = system  # already a list of blocks

    # Normalize user message
    if isinstance(user_msg, str):
        content = user_msg
    else:
        content = user_msg  # already a list of content blocks

    for attempt in range(3):
        try:
            resp = c.messages.create(
                model=MODEL,
                max_tokens=max_tokens,
                temperature=temperature,
                system=system_param,
                messages=[{"role": "user", "content": content}],
            )
            tracker.record(resp.usage)
            _clear_rate_limit()
            return resp.content[0].text
        except anthropic.RateLimitError:
            _handle_rate_limit()
            wait = 30
            print(f"  429 rate-limited (attempt {attempt+1}/3), sleeping {wait}s...")
            time.sleep(wait)
            if attempt == 2:
                raise
        except Exception as e:
            wait = 2 ** (attempt + 1)
            print(f"  API error (attempt {attempt+1}/3): {e}")
            if attempt < 2:
                print(f"  Retrying in {wait}s...")
                time.sleep(wait)
            else:
                raise
    return ""  # unreachable


def log_failure(scene_id: str, stage: str, error: str):
    with open(PROJECT_DIR / "failures.txt", "a") as f:
        f.write(f"[{datetime.now().isoformat()}] {stage} | {scene_id} | {error}\n")


def extract_json_from_response(text: str):
    """Try to parse JSON from a response that may have markdown fences."""
    text = text.strip()
    # Strip markdown code fences
    if text.startswith("```"):
        lines = text.split("\n")
        # Remove first line (```json or ```) and last line (```)
        start = 1
        end = len(lines)
        for i in range(len(lines) - 1, 0, -1):
            if lines[i].strip() == "```":
                end = i
                break
        text = "\n".join(lines[start:end]).strip()
    return json.loads(text)


def html_to_text(html: str) -> str:
    """Extract readable text from HTML."""
    if HAS_BS4:
        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["script", "style", "nav", "header", "footer",
                         "aside", "noscript", "iframe"]):
            tag.decompose()
        text = soup.get_text(separator="\n")
    else:
        # Basic regex fallback
        text = re.sub(r"<script[^>]*>.*?</script>", "", html, flags=re.S | re.I)
        text = re.sub(r"<style[^>]*>.*?</style>", "", html, flags=re.S | re.I)
        text = re.sub(r"<[^>]+>", "\n", html)
        text = re.sub(r"&nbsp;", " ", text)
        text = re.sub(r"&amp;", "&", text)
        text = re.sub(r"&lt;", "<", text)
        text = re.sub(r"&gt;", ">", text)
        text = re.sub(r"&#\d+;", "", text)
        text = re.sub(r"&\w+;", "", text)
    # Clean up whitespace
    lines = [line.strip() for line in text.split("\n")]
    lines = [line for line in lines if line]
    return "\n".join(lines)


def fetch_url(url: str, timeout: int = 30) -> Optional[str]:
    """Fetch a URL, return text or None."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/120.0.0.0 Safari/537.36"
    }
    try:
        resp = requests.get(url, headers=headers, timeout=timeout, allow_redirects=True)
        resp.raise_for_status()
        return resp.text
    except Exception as e:
        print(f"  Fetch failed for {url}: {e}")
        return None


# =========================================================================
# SRT PARSING
# =========================================================================

def ts_to_seconds(ts: str) -> float:
    """Convert HH:MM:SS or HH:MM:SS,mmm to seconds."""
    ts = ts.replace(",", ".").strip()
    parts = ts.split(":")
    if len(parts) == 3:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    return 0.0


def seconds_to_hms(s: float) -> str:
    h = int(s // 3600)
    m = int((s % 3600) // 60)
    sec = int(s % 60)
    return f"{h:02d}:{m:02d}:{sec:02d}"


def parse_srt(text: str) -> list[dict]:
    """Parse SRT text into list of {index, start, end, text}."""
    # Strip BOM if present
    if text.startswith('\ufeff'):
        text = text[1:]
    entries = []
    blocks = re.split(r"\n\s*\n", text.strip())
    for block in blocks:
        lines = block.strip().split("\n")
        if len(lines) < 2:
            continue
        # Find the timestamp line (could be line 0 or line 1)
        ts_line_idx = -1
        for li, line in enumerate(lines[:2]):
            if "-->" in line:
                ts_line_idx = li
                break
        if ts_line_idx == -1:
            continue
        ts_match = re.match(
            r"(\d{2}:\d{2}:\d{2}[,\.]\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2}[,\.]\d{3})",
            lines[ts_line_idx].strip()
        )
        if not ts_match:
            continue
        start = ts_match.group(1)
        end = ts_match.group(2)
        # Index is the line before timestamp if it exists
        idx = 0
        if ts_line_idx > 0:
            try:
                idx = int(lines[0].strip())
            except ValueError:
                pass
        # Dialogue is everything after timestamp line
        dialogue = " ".join(lines[ts_line_idx + 1:])
        entries.append({
            "index": idx,
            "start": start,
            "end": end,
            "text": dialogue,
        })
    return entries


def validate_srt(entries: list[dict]) -> tuple[bool, str]:
    """Validate SRT entries against expected constraints."""
    if not entries:
        return False, "No entries parsed"
    count = len(entries)
    if count < EXPECTED_SRT_MIN_ENTRIES:
        return False, f"Too few entries: {count} (min {EXPECTED_SRT_MIN_ENTRIES})"
    if count > EXPECTED_SRT_MAX_ENTRIES:
        return False, f"Too many entries: {count} (max {EXPECTED_SRT_MAX_ENTRIES})"
    last_end = entries[-1]["end"]
    last_seconds = ts_to_seconds(last_end)
    min_seconds = ts_to_seconds(EXPECTED_LAST_TS_MIN)
    max_seconds = ts_to_seconds(EXPECTED_LAST_TS_MAX)
    if last_seconds < min_seconds or last_seconds > max_seconds:
        return False, (f"Last timestamp {last_end} outside expected range "
                       f"{EXPECTED_LAST_TS_MIN}-{EXPECTED_LAST_TS_MAX}")
    return True, f"{count} entries, last timestamp {last_end}"


def clean_srt_text(text: str) -> str:
    """Strip SRT formatting tags and SDH markers."""
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\{[^}]+\}", "", text)
    text = re.sub(r"\[.*?\]", "", text)  # Remove SDH markers like [RUMBLING]
    text = re.sub(r"♪.*?♪", "", text)
    text = text.replace("♪", "")
    # Remove speaker labels like "MAN:" or "WOMAN 1:" at start
    text = re.sub(r"^[A-Z][A-Z\s\d]*(\[.*?\]\s*)?:\s*", "", text.strip())
    return text.strip()


# =========================================================================
# STAGE 1: ACQUIRE SRT
# =========================================================================

def try_subdl() -> Optional[str]:
    """Try subdl.com API."""
    print("  Trying subdl.com...")
    url = "https://api.subdl.com/auto"
    params = {"movie_name": "Interstellar", "year": "2014", "language": "EN", "type": "srt"}
    try:
        resp = requests.get(url, params=params, timeout=20, headers={
            "User-Agent": "Mozilla/5.0"
        })
        if resp.status_code == 200:
            data = resp.json()
            if data.get("subtitles"):
                sub = data["subtitles"][0]
                dl_url = sub.get("url") or sub.get("download_url")
                if dl_url:
                    dl_resp = requests.get(dl_url, timeout=20, headers={
                        "User-Agent": "Mozilla/5.0"
                    })
                    if dl_resp.status_code == 200:
                        return dl_resp.text
    except Exception as e:
        print(f"    subdl error: {e}")
    return None


def try_yify() -> Optional[str]:
    """Try yifysubtitles.ch."""
    print("  Trying yifysubtitles.ch...")
    base = "https://yifysubtitles.ch"
    search_url = f"{base}/movie-imdb/tt0816692"
    html = fetch_url(search_url)
    if not html:
        return None
    pattern = r'href="(/subtitle/[^"]*interstellar[^"]*)"'
    matches = re.findall(pattern, html, re.I)
    for match in matches[:3]:
        sub_page = fetch_url(f"{base}{match}")
        if not sub_page:
            continue
        dl_match = re.search(r'href="([^"]*\.srt[^"]*)"', sub_page, re.I)
        if not dl_match:
            dl_match = re.search(r'href="(/download/[^"]*)"', sub_page, re.I)
        if dl_match:
            dl_url = dl_match.group(1)
            if not dl_url.startswith("http"):
                dl_url = f"{base}{dl_url}"
            content = fetch_url(dl_url)
            if content and "-->" in content:
                return content
    return None


def try_opensubtitles_scrape() -> Optional[str]:
    """Try opensubtitles.org web scrape for Interstellar."""
    print("  Trying opensubtitles.org...")
    url = "https://www.opensubtitles.org/en/search/sublanguageid-eng/imdbid-0816692"
    html = fetch_url(url)
    if not html:
        return None
    pattern = r'href="(/en/subtitleserve/\d+)"'
    matches = re.findall(pattern, html)
    for match in matches[:3]:
        dl_url = f"https://www.opensubtitles.org{match}"
        try:
            resp = requests.get(dl_url, timeout=20, headers={
                "User-Agent": "Mozilla/5.0"
            }, allow_redirects=True)
            if resp.status_code == 200:
                if resp.headers.get("Content-Type", "").startswith("application/zip") or \
                   resp.content[:2] == b"PK":
                    zf = zipfile.ZipFile(io.BytesIO(resp.content))
                    for name in zf.namelist():
                        if name.endswith(".srt"):
                            content = zf.read(name).decode("utf-8", errors="replace")
                            if "-->" in content:
                                return content
                elif "-->" in resp.text:
                    return resp.text
        except Exception as e:
            print(f"    opensubtitles download error: {e}")
    return None


def stage_1_acquire_srt(force: bool = False):
    srt_path = PROJECT_DIR / "interstellar.srt"
    if srt_path.exists() and not force:
        print("  Cached: interstellar.srt exists, validating...")
        content = srt_path.read_text(encoding="utf-8-sig", errors="replace")
        entries = parse_srt(content)
        valid, msg = validate_srt(entries)
        if valid:
            print(f"  Valid: {msg}")
            return
        print(f"  Cached file invalid: {msg}. Re-acquiring...")

    print("  Attempting to fetch English SRT for Interstellar (2014)...")

    sources = [
        ("subdl.com", try_subdl),
        ("yifysubtitles.ch", try_yify),
        ("opensubtitles.org", try_opensubtitles_scrape),
    ]

    for name, fn in sources:
        try:
            content = fn()
        except Exception as e:
            print(f"  {name} failed with exception: {e}")
            content = None
        if content and "-->" in content:
            entries = parse_srt(content)
            valid, msg = validate_srt(entries)
            if valid:
                srt_path.write_text(content, encoding="utf-8")
                print(f"  Success from {name}: {msg}")
                return
            else:
                print(f"  {name} returned subtitles but validation failed: {msg}")

    print()
    print("=" * 60)
    print("  SUBTITLE DOWNLOAD FAILED")
    print()
    print("  Download an English SRT for Interstellar 2014 from")
    print("  opensubtitles.org and save it as interstellar.srt")
    print("  in this directory, then re-run.")
    print("=" * 60)
    sys.exit(1)


# =========================================================================
# STAGE 2: BUILD RESEARCH PACK
# =========================================================================

RESEARCH_SOURCES = [
    ("Wikipedia — Interstellar (film)",
     "https://en.wikipedia.org/wiki/Interstellar_(film)"),
    ("Wikipedia — Kip Thorne",
     "https://en.wikipedia.org/wiki/Kip_Thorne"),
    ("Wikipedia — The Science of Interstellar",
     "https://en.wikipedia.org/wiki/The_Science_of_Interstellar"),
    ("Gravitational lensing paper (arXiv)",
     "https://arxiv.org/abs/1502.03808"),
    ("TV Tropes — Interstellar",
     "https://tvtropes.org/pmwiki/pmwiki.php/Film/Interstellar"),
    ("Wired — The Science of Interstellar (Kip Thorne interview)",
     "https://www.wired.com/2014/11/interstellar-science/"),
    ("DGA Interview — Christopher Nolan on Interstellar",
     "https://www.dga.org/Craft/DGAQ/All-Articles/1501-Winter-2015/DGA-Interview-Christopher-Nolan.aspx"),
    ("Wikipedia — Hans Zimmer (for Interstellar score context)",
     "https://en.wikipedia.org/wiki/Hans_Zimmer"),
    ("Wikipedia — Hoyte van Hoytema",
     "https://en.wikipedia.org/wiki/Hoyte_van_Hoytema"),
    ("IndieWire — Interstellar Production Design",
     "https://www.indiewire.com/features/craft/interstellar-christopher-nolan-nathan-crowley-production-design-69121/"),
    ("Wikipedia — 2001: A Space Odyssey (film)",
     "https://en.wikipedia.org/wiki/2001:_A_Space_Odyssey_(film)"),
    ("Poetry Foundation — Do Not Go Gentle Into That Good Night",
     "https://www.poetryfoundation.org/poems/46569/do-not-go-gentle-into-that-good-night"),
    ("Wikipedia — Murphy's law",
     "https://en.wikipedia.org/wiki/Murphy%27s_law"),
    ("Wikipedia — Dust Bowl",
     "https://en.wikipedia.org/wiki/Dust_Bowl"),
    ("Wikipedia — Interstellar (film) — Production section",
     "https://en.wikipedia.org/wiki/Interstellar_(film)#Production"),
]

RESEARCH_ALTERNATES = {
    "https://www.wired.com/2014/11/interstellar-science/":
        "https://www.wired.com/2014/10/astrophysics-interstellar-black-hole/",
    "https://www.dga.org/Craft/DGAQ/All-Articles/1501-Winter-2015/DGA-Interview-Christopher-Nolan.aspx":
        "https://en.wikipedia.org/wiki/Christopher_Nolan#Interstellar_(2014)",
    "https://www.indiewire.com/features/craft/interstellar-christopher-nolan-nathan-crowley-production-design-69121/":
        "https://en.wikipedia.org/wiki/Interstellar_(film)#Filming",
}


def stage_2_research_pack(force: bool = False):
    rp_path = PROJECT_DIR / "research_pack.md"
    if rp_path.exists() and not force:
        text = rp_path.read_text()
        word_count = len(text.split())
        print(f"  Cached: research_pack.md exists (~{word_count:,} words)")
        return

    sections = []
    failed = []
    fetched_count = 0

    for title, url in RESEARCH_SOURCES:
        print(f"  Fetching: {title}...")
        html = fetch_url(url, timeout=30)

        if html is None and url in RESEARCH_ALTERNATES:
            alt_url = RESEARCH_ALTERNATES[url]
            print(f"    Primary failed, trying alternate: {alt_url}")
            html = fetch_url(alt_url, timeout=30)
            if html:
                url = alt_url

        if html is None:
            failed.append(f"- {title}: {url}")
            continue

        text = html_to_text(html)
        words = text.split()
        if len(words) > 8000:
            text = " ".join(words[:8000]) + "\n\n[... truncated for length ...]"

        sections.append(f"## {title}\nSource: {url}\n\n{text}")
        fetched_count += 1

    pack = f"# Research Pack — {FILM_TITLE}\n"
    pack += f"Assembled: {datetime.now().isoformat()}\n\n"
    pack += "\n\n---\n\n".join(sections)

    if failed:
        pack += "\n\n---\n\n## Failed Fetches\n\n"
        pack += "\n".join(failed)

    rp_path.write_text(pack, encoding="utf-8")
    word_count = len(pack.split())
    print(f"  Research pack assembled: {fetched_count} sources, ~{word_count:,} words.")


# =========================================================================
# STAGE 3: CLEAN SCRIPT FROM SRT
# =========================================================================

def stage_3_clean_script(force: bool = False):
    script_path = PROJECT_DIR / "interstellar_script.txt"
    if script_path.exists() and not force:
        lines = script_path.read_text().strip().split("\n")
        print(f"  Cached: interstellar_script.txt ({len(lines)} lines)")
        return

    srt_path = PROJECT_DIR / "interstellar.srt"
    content = srt_path.read_text(encoding="utf-8-sig", errors="replace")
    entries = parse_srt(content)

    lines = []
    for entry in entries:
        ts = entry["start"].split(",")[0].split(".")[0]  # HH:MM:SS
        text = clean_srt_text(entry["text"])
        if text:
            lines.append(f"{ts}  {text}")

    script_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"  Cleaned script: {len(lines)} dialogue lines written.")


# =========================================================================
# STAGE 4: SEMANTIC SCENE BOUNDARIES
# =========================================================================

def stage_4_scene_boundaries(force: bool = False):
    scenes_path = PROJECT_DIR / "scenes.json"
    if scenes_path.exists() and not force:
        scenes = json.loads(scenes_path.read_text())
        print(f"  Cached: scenes.json ({len(scenes)} scenes)")
        return

    script = (PROJECT_DIR / "interstellar_script.txt").read_text()
    print("  Sending full script to Claude for scene boundary analysis...")

    # Scene boundaries need more output tokens — 60-90 scenes as JSON is ~15K tokens
    scene_max_tokens = 16000

    for attempt in range(2):
        try:
            response_text = api_call(
                system=SCENE_BOUNDARY_SYSTEM,
                user_msg=script,
                temperature=0.4,
                max_tokens=scene_max_tokens,
            )
            scenes = extract_json_from_response(response_text)
            if not isinstance(scenes, list):
                raise ValueError("Response is not a JSON array")
            break
        except (json.JSONDecodeError, ValueError) as e:
            if attempt == 0:
                print(f"  Malformed response ({e}), retrying with reminder...")
                response_text = api_call(
                    system=SCENE_BOUNDARY_SYSTEM,
                    user_msg=(
                        "IMPORTANT: Return ONLY a valid JSON array, no markdown "
                        "fences, no preamble, no commentary.\n\n" + script
                    ),
                    temperature=0.3,
                    max_tokens=scene_max_tokens,
                )
                try:
                    scenes = extract_json_from_response(response_text)
                    if not isinstance(scenes, list):
                        raise ValueError("Still not a JSON array")
                except Exception:
                    print("  Failed to parse scene boundaries after 2 attempts.")
                    sys.exit(1)
            else:
                print("  Failed to parse scene boundaries.")
                sys.exit(1)

    count = len(scenes)
    if count < 40 or count > 120:
        print(f"  Warning: {count} scenes (expected 60-90). Proceeding anyway.")
    else:
        print(f"  {count} scenes identified.")

    scenes_path.write_text(json.dumps(scenes, indent=2), encoding="utf-8")


# =========================================================================
# STAGE 5: CATEGORY-SPECIALIZED CANDIDATE GENERATION (parallel)
# =========================================================================

def build_candidate_user_msg(scene: dict, research_pack: str, full_script: str) -> str:
    """Build the user message for candidate generation calls."""
    scene_block = json.dumps(scene, indent=2)
    return (
        f"FILM_TITLE: {FILM_TITLE}\n\n"
        f"RESEARCH_PACK:\n{research_pack}\n\n"
        f"FULL_SCRIPT:\n{full_script}\n\n"
        f"TARGET_SCENE:\n{scene_block}"
    )


def _s5_worker(scene: dict, cat: str, research_pack: str,
               full_script: str) -> tuple[str, str, list]:
    """Worker for a single scene+category candidate call with prompt caching."""
    sid = scene["scene_id"]
    system_text = GENERAL_ANNOTATION_PROMPT + CATEGORY_APPENDIX_TEMPLATE.format(
        category=cat, guidance=CATEGORY_GUIDANCE[cat]
    )
    # System prompt as cached block (>1024 tokens for Opus)
    system_blocks = [
        {"type": "text", "text": system_text, "cache_control": {"type": "ephemeral"}}
    ]
    # User message: research pack and script are static (cached), scene varies
    scene_block = json.dumps(scene, indent=2)
    user_blocks = [
        {"type": "text", "text": f"FILM_TITLE: {FILM_TITLE}\n\nRESEARCH_PACK:\n{research_pack}",
         "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": f"FULL_SCRIPT:\n{full_script}",
         "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": f"TARGET_SCENE:\n{scene_block}"},
    ]
    try:
        resp = api_call(system=system_blocks, user_msg=user_blocks, temperature=0.85)
        parsed = extract_json_from_response(resp)
        annotations = parsed.get("annotations", [])
        return (sid, cat, annotations)
    except Exception as e:
        log_failure(sid, f"stage5_{cat}", str(e))
        return (sid, cat, [])


def stage_5_candidates(force: bool = False):
    scenes = json.loads((PROJECT_DIR / "scenes.json").read_text())
    research_pack = (PROJECT_DIR / "research_pack.md").read_text()
    full_script = (PROJECT_DIR / "interstellar_script.txt").read_text()
    candidates_dir = PROJECT_DIR / "candidates"
    candidates_dir.mkdir(exist_ok=True)

    # Build work items for scenes not yet cached
    work = []
    total = len(scenes)
    cached = 0
    for scene in scenes:
        sid = scene["scene_id"]
        out_path = candidates_dir / f"{sid}.json"
        if out_path.exists() and not force:
            cached += 1
            continue
        for cat in CATEGORIES:
            work.append((scene, cat))

    if cached:
        print(f"  {cached}/{total} scenes cached, skipping.")
    if not work:
        print("  All scenes cached.")
        return

    total_calls = len(work)
    print(f"  Submitting {total_calls} calls ({total_calls // 6} scenes x 6 categories, "
          f"max workers: {get_max_workers()})...")

    results: dict[str, dict[str, list]] = {}
    results_lock = threading.Lock()
    completed = 0
    completed_lock = threading.Lock()
    in_flight = 0
    flight_lock = threading.Lock()

    def wrapped_worker(scene, cat):
        nonlocal in_flight
        with flight_lock:
            in_flight += 1
        try:
            return _s5_worker(scene, cat, research_pack, full_script)
        finally:
            with flight_lock:
                in_flight -= 1

    with ThreadPoolExecutor(max_workers=get_max_workers()) as pool:
        futures = {}
        for scene, cat in work:
            f = pool.submit(wrapped_worker, scene, cat)
            futures[f] = (scene, cat)

        for future in as_completed(futures):
            scene, cat = futures[future]
            sid = scene["scene_id"]
            try:
                _, _, annotations = future.result()
            except Exception as e:
                print(f"    {sid}/{cat}: FAILED — {e}")
                annotations = []

            with results_lock:
                if sid not in results:
                    results[sid] = {}
                results[sid][cat] = annotations

                # Write cache file as soon as all 6 categories complete for a scene
                if len(results[sid]) == len(CATEGORIES):
                    out_path = candidates_dir / f"{sid}.json"
                    result_obj = {"scene_id": sid, "candidates": results[sid]}
                    out_path.write_text(json.dumps(result_obj, indent=2), encoding="utf-8")

            with completed_lock:
                completed += 1
                with flight_lock:
                    flying = in_flight
                with results_lock:
                    if len(results.get(sid, {})) == len(CATEGORIES):
                        scene_num = next(
                            (j+1 for j, s in enumerate(scenes) if s["scene_id"] == sid), "?"
                        )
                        done_scenes = sum(1 for v in results.values() if len(v) == len(CATEGORIES))
                        print(f"  completed {done_scenes}/{total-cached} scenes "
                              f"({completed}/{total_calls} calls, {flying} in flight) — "
                              f"{sid}")

            tracker.maybe_print()


# =========================================================================
# STAGE 6: CRITIC AND MERGE PASS (parallel)
# =========================================================================

def _s6_worker(scene: dict, candidates: dict, research_pack: str,
               full_script: str) -> tuple[str, list]:
    """Worker for a single scene critic call with prompt caching."""
    sid = scene["scene_id"]
    system_text = GENERAL_ANNOTATION_PROMPT + CRITIC_APPENDIX
    system_blocks = [
        {"type": "text", "text": system_text, "cache_control": {"type": "ephemeral"}}
    ]
    scene_block = json.dumps(scene, indent=2)
    candidates_block = json.dumps(candidates, indent=2)
    user_blocks = [
        {"type": "text", "text": f"FILM_TITLE: {FILM_TITLE}\n\nRESEARCH_PACK:\n{research_pack}",
         "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": f"FULL_SCRIPT:\n{full_script}",
         "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": f"TARGET_SCENE:\n{scene_block}\n\nCANDIDATES:\n{candidates_block}"},
    ]
    try:
        resp = api_call(system=system_blocks, user_msg=user_blocks, temperature=0.4)
        parsed = extract_json_from_response(resp)
        return (sid, parsed.get("annotations", []))
    except Exception as e:
        log_failure(sid, "stage6_critic", str(e))
        return (sid, [])


def stage_6_critic_merge(force: bool = False):
    output_path = PROJECT_DIR / "interstellar.json"
    if output_path.exists() and not force:
        data = json.loads(output_path.read_text())
        total_ann = sum(len(s.get("annotations", [])) for s in data.get("scenes", []))
        print(f"  Cached: interstellar.json ({len(data['scenes'])} scenes, {total_ann} annotations)")
        return

    scenes = json.loads((PROJECT_DIR / "scenes.json").read_text())
    research_pack = (PROJECT_DIR / "research_pack.md").read_text()
    full_script = (PROJECT_DIR / "interstellar_script.txt").read_text()
    candidates_dir = PROJECT_DIR / "candidates"

    # Pre-build scene result dict; separate API-needed vs skip
    scene_results: dict[str, dict] = {}
    api_work = []
    total = len(scenes)

    for scene in scenes:
        sid = scene["scene_id"]
        base = {
            "scene_id": sid,
            "start_time": scene.get("start_time", ""),
            "end_time": scene.get("end_time", ""),
            "location": scene.get("location", ""),
            "summary": scene.get("summary", ""),
            "annotations": [],
        }
        cand_path = candidates_dir / f"{sid}.json"
        if not cand_path.exists():
            scene_results[sid] = base
            continue

        cand_data = json.loads(cand_path.read_text())
        candidates = cand_data.get("candidates", {})
        total_cands = sum(len(v) for v in candidates.values())
        if total_cands == 0:
            scene_results[sid] = base
            continue

        scene_results[sid] = base
        api_work.append((scene, candidates))

    if not api_work:
        print("  No scenes need critic pass.")
    else:
        print(f"  Submitting {len(api_work)} critic calls (max workers: {get_max_workers()})...")

        completed = 0
        completed_lock = threading.Lock()

        with ThreadPoolExecutor(max_workers=get_max_workers()) as pool:
            futures = {}
            for scene, candidates in api_work:
                f = pool.submit(_s6_worker, scene, candidates, research_pack, full_script)
                futures[f] = scene["scene_id"]

            for future in as_completed(futures):
                sid = futures[future]
                try:
                    _, annotations = future.result()
                except Exception as e:
                    print(f"    Critic FAILED for {sid}: {e}")
                    annotations = []

                scene_results[sid]["annotations"] = annotations
                with completed_lock:
                    completed += 1
                    print(f"  completed {completed}/{len(api_work)} "
                          f"({len(api_work)-completed} in flight) — "
                          f"{sid}: {len(annotations)} annotations")
                tracker.maybe_print()

    # Assemble in original scene order
    final_scenes = [scene_results[s["scene_id"]] for s in scenes]

    result = {
        "film": FILM_TITLE,
        "generated": datetime.now().isoformat(),
        "pipeline_version": "1.0",
        "scenes": final_scenes,
    }
    output_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    total_ann = sum(len(s["annotations"]) for s in final_scenes)
    print(f"  interstellar.json written: {len(final_scenes)} scenes, {total_ann} annotations")


# =========================================================================
# STAGE 7: SELF-CRITIQUE PASS (sequential)
# =========================================================================

def stage_7_self_critique(force: bool = False):
    output_path = PROJECT_DIR / "interstellar.json"
    backup_path = PROJECT_DIR / "interstellar.pre_critique.json"

    if backup_path.exists() and not force:
        print("  Cached: self-critique already applied (backup exists)")
        return

    data = json.loads(output_path.read_text())

    backup_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    print("  Backup saved as interstellar.pre_critique.json")

    kept = 0
    rewritten = 0
    cut = 0
    scenes_processed = 0

    for i, scene in enumerate(data["scenes"]):
        annotations = scene.get("annotations", [])
        if not annotations:
            continue

        sid = scene["scene_id"]
        scenes_processed += 1
        print(f"  [{i+1}/{len(data['scenes'])}] {sid}: critiquing {len(annotations)} annotations...")

        ann_block = json.dumps(annotations, indent=2)
        user_msg = (
            f"Scene: {sid}\n"
            f"Location: {scene.get('location', '')}\n"
            f"Summary: {scene.get('summary', '')}\n\n"
            f"Annotations to review:\n{ann_block}"
        )

        try:
            resp = api_call(
                system=SELF_CRITIQUE_SYSTEM,
                user_msg=user_msg,
                temperature=0.3,
            )
            decisions = extract_json_from_response(resp)
            decision_list = decisions.get("decisions", [])
        except Exception as e:
            print(f"    Critique failed for {sid}: {e}")
            log_failure(sid, "stage7_critique", str(e))
            continue

        new_annotations = []
        for dec in decision_list:
            idx = dec.get("index", -1)
            action = dec.get("action", "keep")
            if idx < 0 or idx >= len(annotations):
                continue
            if action == "keep":
                new_annotations.append(annotations[idx])
                kept += 1
            elif action == "rewrite" and dec.get("rewritten"):
                new_annotations.append(dec["rewritten"])
                rewritten += 1
            elif action == "cut":
                cut += 1
            else:
                new_annotations.append(annotations[idx])
                kept += 1

        scene["annotations"] = new_annotations

    output_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"\n  Self-critique pass: kept {kept}, rewrote {rewritten}, "
          f"cut {cut} annotations across {scenes_processed} scenes.")


# =========================================================================
# STAGE 8: VIEWER HTML
# =========================================================================

VIEWER_HTML = r'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>macguffans — Interstellar annotation viewer</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,400;9..144,600;9..144,700&family=Inter:wght@400;500;600&display=swap" rel="stylesheet">
<style>
  *, *::before, *::after { margin: 0; padding: 0; box-sizing: border-box; }
  body {
    background: #14110f; color: #f4ede4;
    font-family: 'Inter', sans-serif; font-size: 14px; line-height: 1.6;
    padding: 2rem; max-width: 960px; margin: 0 auto;
  }
  h1 {
    font-family: 'Fraunces', serif; font-size: 2.5rem; font-weight: 700;
    letter-spacing: -0.02em; margin-bottom: 0.25rem;
  }
  .subtitle { color: #8a8178; margin-bottom: 1.5rem; font-size: 0.9rem; }
  .controls {
    display: flex; flex-wrap: wrap; gap: 0.5rem; margin-bottom: 2rem;
    align-items: center;
  }
  .controls label { font-size: 0.8rem; color: #8a8178; margin-right: 0.25rem; }
  .filter-btn {
    background: #1f1a16; border: 1px solid #2a2420; color: #8a8178;
    padding: 0.3rem 0.7rem; font-size: 0.75rem; cursor: pointer;
    font-family: 'Inter', sans-serif; transition: all 0.15s;
  }
  .filter-btn.active { background: #c9a96b; color: #14110f; border-color: #c9a96b; }
  .filter-btn:hover { border-color: #c9a96b; }
  .toggle-btn {
    background: #1f1a16; border: 1px solid #2a2420; color: #8a8178;
    padding: 0.3rem 0.7rem; font-size: 0.75rem; cursor: pointer;
    font-family: 'Inter', sans-serif; margin-left: auto;
  }
  .toggle-btn.active { background: #3a2a1a; color: #c9a96b; border-color: #c9a96b; }
  .stats { color: #8a8178; font-size: 0.75rem; width: 100%; margin-top: 0.5rem; }
  .scene { border-top: 1px solid #2a2420; padding: 1.5rem 0; }
  .scene-header {
    display: flex; gap: 1rem; align-items: baseline; flex-wrap: wrap;
    margin-bottom: 0.5rem;
  }
  .scene-time {
    font-family: 'Inter', sans-serif; font-size: 0.8rem;
    color: #c9a96b; font-weight: 600; white-space: nowrap;
  }
  .scene-location { font-family: 'Fraunces', serif; font-size: 1.1rem; font-weight: 600; }
  .scene-summary { color: #8a8178; font-size: 0.85rem; margin-bottom: 1rem; font-style: italic; }
  .annotation {
    background: #1f1a16; border-left: 3px solid #2a2420;
    padding: 0.75rem 1rem; margin-bottom: 0.5rem;
  }
  .annotation.cat-reference { border-left-color: #7a9cc6; }
  .annotation.cat-science { border-left-color: #6bc97a; }
  .annotation.cat-history { border-left-color: #c9a96b; }
  .annotation.cat-production { border-left-color: #c96b8a; }
  .annotation.cat-craft { border-left-color: #b07ac9; }
  .annotation.cat-theme { border-left-color: #c9c16b; }
  .ann-header { display: flex; gap: 0.5rem; align-items: center; flex-wrap: wrap; margin-bottom: 0.3rem; }
  .ann-title { font-family: 'Fraunces', serif; font-weight: 600; font-size: 0.95rem; }
  .ann-label {
    font-size: 0.65rem; padding: 0.1rem 0.4rem;
    background: #2a2420; color: #8a8178; text-transform: uppercase;
    letter-spacing: 0.05em; font-weight: 500;
  }
  .ann-label.confidence-low { background: #3a2020; color: #c97a6b; }
  .ann-label.spoiler { background: #3a2020; color: #c96b6b; }
  .ann-body { font-size: 0.85rem; line-height: 1.6; color: #ddd5cc; }
  .ann-time { font-size: 0.7rem; color: #8a8178; }
  .empty-scene { color: #8a8178; font-size: 0.8rem; font-style: italic; }
  .loading { text-align: center; padding: 4rem; color: #8a8178; font-size: 1.1rem; }
  footer { border-top: 1px solid #2a2420; padding-top: 1rem; margin-top: 2rem; color: #8a8178; font-size: 0.75rem; }
</style>
</head>
<body>
<h1>macguffans</h1>
<p class="subtitle">annotation viewer — Interstellar (2014)</p>
<div class="controls" id="controls" style="display:none;">
  <label>categories:</label>
  <button class="filter-btn active" data-cat="reference">reference</button>
  <button class="filter-btn active" data-cat="science">science</button>
  <button class="filter-btn active" data-cat="history">history</button>
  <button class="filter-btn active" data-cat="production">production</button>
  <button class="filter-btn active" data-cat="craft">craft</button>
  <button class="filter-btn active" data-cat="theme">theme</button>
  <button class="toggle-btn" id="low-toggle">low confidence only</button>
  <div class="stats" id="stats"></div>
</div>
<div id="content"><div class="loading">Loading interstellar.json...</div></div>
<footer>macguffans — editorial review build</footer>
<script>
(async function() {
  const contentEl = document.getElementById('content');
  const controlsEl = document.getElementById('controls');
  const statsEl = document.getElementById('stats');
  let data;
  try {
    const resp = await fetch('interstellar.json');
    data = await resp.json();
  } catch(e) {
    contentEl.innerHTML = '<div class="loading">Failed to load interstellar.json. Make sure the file is in the same directory.</div>';
    return;
  }
  controlsEl.style.display = 'flex';
  const activeCats = new Set(['reference','science','history','production','craft','theme']);
  let lowOnly = false;
  document.querySelectorAll('.filter-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      const cat = btn.dataset.cat;
      if (activeCats.has(cat)) { activeCats.delete(cat); btn.classList.remove('active'); }
      else { activeCats.add(cat); btn.classList.add('active'); }
      render();
    });
  });
  document.getElementById('low-toggle').addEventListener('click', function() {
    lowOnly = !lowOnly;
    this.classList.toggle('active');
    render();
  });
  function render() {
    let html = '';
    let totalAnn = 0, shownAnn = 0;
    const catCounts = {};
    const confCounts = {};
    for (const scene of data.scenes) {
      let anns = scene.annotations || [];
      totalAnn += anns.length;
      let filtered = anns.filter(a => activeCats.has(a.category));
      if (lowOnly) filtered = filtered.filter(a => a.confidence === 'low');
      shownAnn += filtered.length;
      for (const a of anns) {
        catCounts[a.category] = (catCounts[a.category] || 0) + 1;
        confCounts[a.confidence] = (confCounts[a.confidence] || 0) + 1;
      }
      html += '<div class="scene"><div class="scene-header">' +
        '<span class="scene-time">' + esc(scene.start_time) + ' — ' + esc(scene.end_time) + '</span>' +
        '<span class="scene-location">' + esc(scene.location) + '</span></div>' +
        '<div class="scene-summary">' + esc(scene.summary) + '</div>';
      if (filtered.length === 0) {
        html += '<div class="empty-scene">no annotations' + (anns.length > 0 ? ' (filtered out)' : '') + '</div>';
      } else {
        for (const a of filtered) {
          const confClass = a.confidence === 'low' ? ' confidence-low' : '';
          html += '<div class="annotation cat-' + a.category + '"><div class="ann-header">' +
            '<span class="ann-title">' + esc(a.title) + '</span>' +
            '<span class="ann-label">' + a.category + '</span>' +
            '<span class="ann-label' + confClass + '">' + a.confidence + '</span>' +
            (a.spoiler_safe === false ? '<span class="ann-label spoiler">spoiler</span>' : '') +
            '<span class="ann-time">' + esc(a.timestamp) + '</span></div>' +
            '<div class="ann-body">' + esc(a.body) + '</div></div>';
        }
      }
      html += '</div>';
    }
    contentEl.innerHTML = html;
    const catStr = Object.entries(catCounts).map(function(e){return e[0]+': '+e[1]}).join(' | ');
    const confStr = Object.entries(confCounts).map(function(e){return e[0]+': '+e[1]}).join(' | ');
    statsEl.innerHTML = data.scenes.length + ' scenes | ' + totalAnn + ' total annotations | showing ' + shownAnn + '<br>' + catStr + '<br>' + confStr;
  }
  function esc(s) {
    if (!s) return '';
    return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
  }
  render();
})();
</script>
</body>
</html>'''


def stage_8_viewer(force: bool = False):
    viewer_path = PROJECT_DIR / "viewer.html"
    if viewer_path.exists() and not force:
        print("  Cached: viewer.html exists")
        return
    viewer_path.write_text(VIEWER_HTML, encoding="utf-8")
    print("  viewer.html written.")


# =========================================================================
# FINAL SUMMARY
# =========================================================================

def print_summary():
    output_path = PROJECT_DIR / "interstellar.json"
    if not output_path.exists():
        print("  No interstellar.json found.")
        return

    data = json.loads(output_path.read_text())
    scenes = data.get("scenes", [])
    total_scenes = len(scenes)

    total_ann = 0
    cat_counts = {}
    conf_counts = {}

    for scene in scenes:
        for ann in scene.get("annotations", []):
            total_ann += 1
            cat = ann.get("category", "unknown")
            conf = ann.get("confidence", "unknown")
            cat_counts[cat] = cat_counts.get(cat, 0) + 1
            conf_counts[conf] = conf_counts.get(conf, 0) + 1

    print()
    print("=" * 60)
    print("  PIPELINE COMPLETE")
    print("=" * 60)
    print(f"  Total scenes:       {total_scenes}")
    print(f"  Total annotations:  {total_ann}")
    print()
    print("  By category:")
    for cat in CATEGORIES:
        print(f"    {cat:12s}  {cat_counts.get(cat, 0)}")
    print()
    print("  By confidence:")
    for conf in ["high", "medium", "low"]:
        print(f"    {conf:12s}  {conf_counts.get(conf, 0)}")
    print()
    print(f"  API cost estimate:  ~${tracker.estimated_cost:.2f}")
    print(f"    ({tracker.call_count} calls, "
          f"{tracker.total_input_tokens:,} uncached input, "
          f"{tracker.total_output_tokens:,} output)")
    print(f"    cache: {tracker.cache_creation_tokens:,} written, "
          f"{tracker.cache_read_tokens:,} read")
    total_in = tracker.total_input_tokens + tracker.cache_creation_tokens + tracker.cache_read_tokens
    if total_in > 0:
        print(f"    cache hit rate: {(tracker.cache_read_tokens / total_in) * 100:.1f}%")
    print(f"    (pricing: ${COST_INPUT_PER_MTOK}/MTok in, "
          f"${COST_OUTPUT_PER_MTOK}/MTok out, "
          f"cache write 1.25x, cache read 0.1x)")
    print(f"  Total runtime:      {tracker.elapsed_str()}")
    print(f"  Viewer:             {PROJECT_DIR / 'viewer.html'}")
    print()

    failures_path = PROJECT_DIR / "failures.txt"
    if failures_path.exists():
        lines = failures_path.read_text().strip().split("\n")
        if lines and lines[0]:
            print(f"  Failures logged:    {len(lines)} (see failures.txt)")
    print("=" * 60)


# =========================================================================
# MAIN
# =========================================================================

STAGES = [
    (1, "ACQUIRE SRT",          stage_1_acquire_srt),
    (2, "BUILD RESEARCH PACK",  stage_2_research_pack),
    (3, "CLEAN SCRIPT FROM SRT", stage_3_clean_script),
    (4, "SCENE BOUNDARIES",     stage_4_scene_boundaries),
    (5, "CANDIDATE GENERATION", stage_5_candidates),
    (6, "CRITIC & MERGE",       stage_6_critic_merge),
    (7, "SELF-CRITIQUE",        stage_7_self_critique),
    (8, "VIEWER HTML",          stage_8_viewer),
]


def main():
    parser = argparse.ArgumentParser(
        description="macguffans annotation pipeline for Interstellar (2014)"
    )
    parser.add_argument("--force", action="store_true",
                        help="Re-run all stages from scratch, ignoring caches")
    parser.add_argument("--from-stage", type=int, default=1,
                        help="Start from this stage number (1-8)")
    args = parser.parse_args()

    if args.from_stage <= 7:
        key = os.environ.get("ANTHROPIC_API_KEY", "")
        if not key and args.from_stage >= 4:
            print("Error: ANTHROPIC_API_KEY not set. Required for stages 4+.")
            sys.exit(1)

    print()
    print("=" * 60)
    print(f"  macguffans annotation pipeline — {FILM_TITLE}")
    print(f"  Model: {MODEL}")
    print(f"  Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)
    print()

    for num, name, fn in STAGES:
        if num < args.from_stage:
            continue

        force = args.force or (num == args.from_stage and args.from_stage > 1)
        print(f"{'='*60}")
        print(f"  STAGE {num}: {name}")
        print(f"{'='*60}")
        stage_start = time.time()

        fn(force=force)

        elapsed = time.time() - stage_start
        print(f"  Stage {num} complete ({elapsed:.1f}s)")
        print()

    print_summary()


if __name__ == "__main__":
    main()
