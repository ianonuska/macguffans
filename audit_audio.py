"""Audit every film's video_url for silent or near-silent audio.

For each film in catalog.json, opens the archive.org URL, seeks to 60s,
decodes ~3s of audio, and measures peak amplitude. Silent silent-era
transfers (peak ≈ 0) are the failure mode we hit with sherlock-jr —
this catches them catalog-wide so we know what to fix.

Reports SILENT / QUIET / AUDIBLE per film. Films with NO audio stream
at all are also flagged.

Run: python3 audit_audio.py
"""
import json
import urllib.parse
from pathlib import Path

import av
import numpy as np

CATALOG = Path.home() / "macguffans" / "site" / "catalog.json"
SEEK_SEC = 60         # skip past any opening silence
SAMPLE_SEC = 3        # decode this many seconds

SILENT_THRESHOLD = 0.001  # peak below this = effectively silent
QUIET_THRESHOLD = 0.01    # below this = probably unusable


def probe_audio(url: str) -> dict:
    try:
        container = av.open(url)
    except Exception as e:
        return {"status": "OPEN_FAIL", "detail": str(e)}

    astream = next((s for s in container.streams if s.type == "audio"), None)
    if not astream:
        container.close()
        return {"status": "NO_AUDIO_STREAM"}

    codec = astream.codec_context.name
    sample_rate = astream.codec_context.sample_rate or 0
    channels = astream.codec_context.channels

    # If the whole file is shorter than SEEK_SEC, seek to 1/4 in instead
    duration_sec = None
    if container.duration:
        duration_sec = container.duration / 1_000_000
    seek_to = SEEK_SEC
    if duration_sec and duration_sec < SEEK_SEC + 5:
        seek_to = int(duration_sec / 4)

    try:
        container.seek(int(seek_to / astream.time_base), stream=astream)
    except Exception as e:
        container.close()
        return {"status": "SEEK_FAIL", "detail": str(e), "codec": codec}

    max_amp = 0.0
    rms_acc = 0.0
    rms_count = 0
    total_samples = 0
    target = max(sample_rate, 44100) * SAMPLE_SEC

    try:
        for packet in container.demux(astream):
            if total_samples >= target:
                break
            for frame in packet.decode():
                arr = frame.to_ndarray()
                if arr.size == 0:
                    continue
                if arr.dtype != np.float32:
                    if arr.dtype == np.int16:
                        arr = arr.astype(np.float32) / 32768.0
                    elif arr.dtype == np.int32:
                        arr = arr.astype(np.float32) / 2147483648.0
                    else:
                        arr = arr.astype(np.float32)
                max_amp = max(max_amp, float(np.max(np.abs(arr))))
                rms_acc += float(np.sqrt(np.mean(arr.astype(np.float64) ** 2)))
                rms_count += 1
                total_samples += arr.shape[-1]
                if total_samples >= target:
                    break
    except Exception as e:
        container.close()
        return {"status": "DECODE_FAIL", "detail": str(e), "codec": codec}

    container.close()

    avg_rms = rms_acc / max(1, rms_count)
    peak_db = 20 * np.log10(max(max_amp, 1e-9))
    rms_db = 20 * np.log10(max(avg_rms, 1e-9))

    if max_amp < SILENT_THRESHOLD:
        verdict = "SILENT"
    elif max_amp < QUIET_THRESHOLD:
        verdict = "QUIET"
    else:
        verdict = "AUDIBLE"

    return {
        "status": verdict,
        "codec": codec,
        "sample_rate": sample_rate,
        "channels": channels,
        "peak": max_amp,
        "peak_db": peak_db,
        "rms": avg_rms,
        "rms_db": rms_db,
        "samples_decoded": total_samples,
    }


def main():
    with CATALOG.open() as f:
        data = json.load(f)

    results = []
    films = data["films"]
    for i, film in enumerate(films, start=1):
        slug = film["slug"]
        url = film.get("video_url")
        title = film["title"]
        if not url:
            print(f"[{i:2d}/{len(films)}] {slug:<34s}  SKIP (no video_url)")
            results.append((slug, title, {"status": "NO_URL"}))
            continue
        print(f"[{i:2d}/{len(films)}] {slug:<34s}  ", end="", flush=True)
        r = probe_audio(url)
        print(f"{r['status']:<14s}", end="")
        if r["status"] in ("AUDIBLE", "QUIET", "SILENT"):
            print(f"  peak={r['peak_db']:6.1f} dB  rms={r['rms_db']:6.1f} dB  {r['codec']}")
        else:
            print(f"  {r.get('detail', '')[:60]}")
        results.append((slug, title, r))

    # Summary
    print()
    print("=" * 70)
    print("SUMMARY")
    print("=" * 70)
    by_status = {}
    for slug, title, r in results:
        by_status.setdefault(r["status"], []).append((slug, title))
    for status in ("AUDIBLE", "QUIET", "SILENT", "NO_AUDIO_STREAM", "OPEN_FAIL", "SEEK_FAIL", "DECODE_FAIL", "NO_URL"):
        entries = by_status.get(status, [])
        if not entries:
            continue
        print(f"\n{status} ({len(entries)})")
        for slug, title in entries:
            print(f"  - {slug:<34s}  {title}")


if __name__ == "__main__":
    main()
