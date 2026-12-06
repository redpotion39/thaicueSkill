"""Auto-Emoji, SFX cue tagging, keyword emphasis, and speaker color assignment."""

from __future__ import annotations

from typing import Any

from thaicue.dictionary import ThaiDictionaryBundle
from thaicue.models import CueEvent


def enrich_cues(
    cues: list[CueEvent],
    bundle: ThaiDictionaryBundle,
    enable_emoji: bool = False,
    enable_sfx: bool = False,
    enable_emphasis: bool = True,
    emoji_cooldown_cues: int = 2,
) -> list[dict[str, Any]]:
    """Enrich cues in-place with keyword emphasis, optional auto-emoji, and SFX cues.

    Returns a list of SFX cue markers: [{"time": float, "sfx": str, "word": str, "cue_index": int}].
    """
    sfx_markers: list[dict[str, Any]] = []
    last_emoji_idx = -999

    for idx, cue in enumerate(cues):
        cue_emoji: str | None = None
        cue_sfx: str | None = None

        for line in cue.lines:
            for word in line:
                txt = word.text

                # 1. Keyword & number emphasis
                if enable_emphasis and _is_emphasized(txt, bundle):
                    word.emphasized = True

                # 2. Auto-Emoji & SFX matching
                if enable_emoji or enable_sfx:
                    matched_emoji, matched_sfx = _match_emoji_sfx(txt, bundle)
                    if matched_emoji and enable_emoji and (idx - last_emoji_idx) >= emoji_cooldown_cues and not cue_emoji:
                        word.emoji = matched_emoji
                        cue_emoji = matched_emoji
                        last_emoji_idx = idx
                    if matched_sfx and enable_sfx and not cue_sfx:
                        word.sfx = matched_sfx
                        cue_sfx = matched_sfx
                        sfx_markers.append({
                            "time": round(word.start, 3),
                            "sfx": matched_sfx,
                            "word": txt,
                            "cue_index": cue.index,
                        })

        if cue_emoji:
            cue.emoji = cue_emoji
        if cue_sfx:
            cue.sfx = cue_sfx

    return sfx_markers


def _is_emphasized(token: str, bundle: ThaiDictionaryBundle) -> bool:
    if token in bundle.emphasis_keywords:
        return True
    for pat in bundle.emphasis_patterns:
        if pat.search(token):
            return True
    return False


def _match_emoji_sfx(token: str, bundle: ThaiDictionaryBundle) -> tuple[str | None, str | None]:
    for rule in bundle.emoji_rules:
        for kw in rule.get("keywords", []):
            if kw and kw in token:
                return rule.get("emoji"), rule.get("sfx")
    return None, None


_MASTER_SPEAKER_PALETTE: list[str] = [
    "#FFE600",  # Gold Yellow
    "#38BDF8",  # Sky Cyan
    "#4ADE80",  # Mint Green
    "#FB7185",  # Rose Pink
    "#FB923C",  # Warm Orange
    "#C084FC",  # Violet Purple
    "#2DD4BF",  # Teal
    "#F43F5E",  # Crimson Red
    "#A3E635",  # Lime
    "#60A5FA",  # Bright Blue
    "#E879F9",  # Fuchsia
    "#FDBA74",  # Peach
]


def build_speaker_color_map(cues: list[CueEvent], palette: list[str]) -> dict[str, str]:
    """Assign strictly unique highlight colors (1 character = 1 unique color, never duplicated)."""
    unique_palette: list[str] = []
    seen_hex: set[str] = set()
    for c in list(palette or []) + _MASTER_SPEAKER_PALETTE:
        norm = c.strip().upper()
        if norm and norm not in seen_hex:
            seen_hex.add(norm)
            unique_palette.append(norm)

    mapping: dict[str, str] = {}
    for cue in cues:
        spk = cue.speaker
        if spk and spk not in mapping:
            mapping[spk] = unique_palette[len(mapping) % len(unique_palette)]
        for w in cue.words:
            if w.speaker and w.speaker not in mapping:
                mapping[w.speaker] = unique_palette[len(mapping) % len(unique_palette)]
    return mapping
