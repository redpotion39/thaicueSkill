"""Input parsers for SRT, VTT, bdub .timing.json, generic JSON, and speaker-tagged scripts."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from thaicue.dictionary import ThaiDictionaryBundle
from thaicue.models import CueEvent, WordToken
from thaicue.segmenter import refine_word_timings, wrap_tokens_balanced

_SRT_TIME_RE = re.compile(
    r"(?P<sh>\d{1,2}):(?P<sm>\d{2}):(?P<ss>\d{2})[,.](?P<sms>\d{3})\s*-->\s*"
    r"(?P<eh>\d{1,2}):(?P<em>\d{2}):(?P<es>\d{2})[,.](?P<ems>\d{3})"
)
_VTT_SHORT_TIME_RE = re.compile(
    r"(?P<sm>\d{2}):(?P<ss>\d{2})\.(?P<sms>\d{3})\s*-->\s*"
    r"(?P<em>\d{2}):(?P<es>\d{2})\.(?P<ems>\d{3})"
)
_SPEAKER_PREFIX_RE = re.compile(r"^\s*(?:\[(?P<bname>[^\]]+)\]|(?P<cname>[A-Za-z0-9ก-๙_ ]{1,20}))\s*:\s*(?P<rest>.+)$")
_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _hms_to_sec(h: int, m: int, s: int, ms: int) -> float:
    return round(h * 3600 + m * 60 + s + ms / 1000.0, 3)


def extract_speaker(text: str) -> tuple[str | None, str]:
    """Extract optional speaker tag like '[Host]: สวัสดี' or 'A: สวัสดี'."""
    m = _SPEAKER_PREFIX_RE.match(text)
    if not m:
        return None, text.strip()
    speaker = (m.group("bname") or m.group("cname") or "").strip()
    rest = m.group("rest").strip()
    # Guard against timestamps like "12:30" being misparsed as a speaker
    if speaker.isdigit():
        return None, text.strip()
    return speaker, rest


def parse_srt_or_vtt(path: Path) -> list[dict[str, Any]]:
    """Parse SRT or WebVTT into raw segment dicts with start, end, text, secondary_text, speaker."""
    content = path.read_text(encoding="utf-8-sig")
    blocks = re.split(r"\r?\n\r?\n+", content.strip())
    segments: list[dict[str, Any]] = []

    for block in blocks:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        if lines[0].upper().startswith("WEBVTT") or lines[0].upper().startswith("NOTE"):
            continue

        time_idx = -1
        start = end = 0.0
        for idx, ln in enumerate(lines[:2]):
            m = _SRT_TIME_RE.search(ln)
            if m:
                start = _hms_to_sec(int(m["sh"]), int(m["sm"]), int(m["ss"]), int(m["sms"]))
                end = _hms_to_sec(int(m["eh"]), int(m["em"]), int(m["es"]), int(m["ems"]))
                time_idx = idx
                break
            m2 = _VTT_SHORT_TIME_RE.search(ln)
            if m2:
                start = _hms_to_sec(0, int(m2["sm"]), int(m2["ss"]), int(m2["sms"]))
                end = _hms_to_sec(0, int(m2["em"]), int(m2["es"]), int(m2["ems"]))
                time_idx = idx
                break

        if time_idx < 0:
            continue

        text_lines = [_HTML_TAG_RE.sub("", ln).strip() for ln in lines[time_idx + 1 :]]
        text_lines = [ln for ln in text_lines if ln]
        if not text_lines:
            continue

        # Support explicit bilingual separator "TH || EN" or 2-line TH/EN
        primary = text_lines[0]
        secondary: str | None = None
        if "||" in primary:
            parts = [p.strip() for p in primary.split("||", 1)]
            primary, secondary = parts[0], parts[1] or None
        elif len(text_lines) >= 2 and _looks_english(text_lines[-1]) and not _looks_english(text_lines[0]):
            primary = " ".join(text_lines[:-1])
            secondary = text_lines[-1]
        else:
            primary = " ".join(text_lines)

        speaker, clean_primary = extract_speaker(primary)
        segments.append(
            {
                "start": start,
                "end": max(start + 0.05, end),
                "text": clean_primary,
                "secondary_text": secondary,
                "speaker": speaker,
            }
        )
    return segments


def _looks_english(text: str) -> bool:
    thai_chars = sum(1 for ch in text if "\u0e00" <= ch <= "\u0e7f")
    latin_chars = sum(1 for ch in text if ch.isascii() and ch.isalpha())
    return latin_chars > 3 and thai_chars == 0


def parse_timing_json(path: Path) -> tuple[list[WordToken], list[dict[str, Any]]]:
    """Parse bdub .timing.json or generic Whisper/thaicue JSON into WordTokens and/or segments."""
    data = json.loads(path.read_text(encoding="utf-8"))

    # Case 1: bdub .timing.json -> {"timing": [{"text": ..., "start": ..., "end": ...}]}
    if isinstance(data, dict) and isinstance(data.get("timing"), list):
        words = [
            WordToken(
                text=str(item.get("text", "")).strip(),
                start=float(item["start"]),
                end=float(item["end"]),
                speaker=item.get("speaker"),
                emphasized=bool(item.get("emphasized", False)),
            )
            for item in data["timing"]
            if str(item.get("text", "")).strip()
        ]
        return words, []

    # Case 2: Whisper / thaicue JSON -> {"words": [...]} or {"word_timings": [...]}
    if isinstance(data, dict):
        raw_words = data.get("words") or data.get("word_timings")
        if isinstance(raw_words, list) and raw_words:
            words = [
                WordToken(
                    text=str(item.get("text") or item.get("word") or "").strip(),
                    start=float(item["start"]),
                    end=float(item["end"]),
                    speaker=item.get("speaker"),
                )
                for item in raw_words
                if str(item.get("text") or item.get("word") or "").strip()
            ]
            return words, data.get("segments", [])

        if isinstance(data.get("segments"), list):
            return [], data["segments"]

        if isinstance(data.get("cues"), list):
            words = []
            for cue in data["cues"]:
                for line in cue.get("lines", []):
                    for item in line:
                        words.append(
                            WordToken(
                                text=str(item["text"]),
                                start=float(item["start"]),
                                end=float(item["end"]),
                                speaker=item.get("speaker") or cue.get("speaker"),
                            )
                        )
            if words:
                return words, []

    # Case 3: Plain list of word dicts
    if isinstance(data, list) and data and isinstance(data[0], dict):
        words = [
            WordToken(
                text=str(item.get("text") or item.get("word") or "").strip(),
                start=float(item["start"]),
                end=float(item["end"]),
                speaker=item.get("speaker"),
            )
            for item in data
            if str(item.get("text") or item.get("word") or "").strip()
        ]
        return words, []

    raise ValueError(f"Unsupported timing JSON structure in {path}")


def segments_to_cues(
    segments: list[dict[str, Any]],
    bundle: ThaiDictionaryBundle,
    max_visual_chars: float,
    max_lines: int = 2,
) -> list[CueEvent]:
    """Convert coarse timed segments (e.g. from SRT/VTT) into word-refined CueEvents."""
    cues: list[CueEvent] = []
    for seg in segments:
        raw_tok = WordToken(
            text=str(seg["text"]),
            start=float(seg["start"]),
            end=float(seg["end"]),
            speaker=seg.get("speaker"),
        )
        words = refine_word_timings([raw_tok], bundle)
        if not words:
            continue
        lines = wrap_tokens_balanced(words, max_visual_chars=max_visual_chars, max_lines=max_lines)
        cues.append(
            CueEvent(
                index=len(cues) + 1,
                start=float(seg["start"]),
                end=float(seg["end"]),
                lines=lines,
                secondary_text=seg.get("secondary_text"),
                speaker=seg.get("speaker"),
            )
        )
    return cues
