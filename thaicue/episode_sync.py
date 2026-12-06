"""Parse bstudio episode.json to assign per-turn character speakers onto timed cues/words."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from thaicue.models import CueEvent

# Matches bstudio two-way banter cues inside custom_full_prompt:
# [0.4s-4.2s]: ONLY CUSTOMER (...): "..."
_TURN_RE = re.compile(
    r"\[(?P<t0>\d+(?:\.\d+)?)s\s*-\s*(?P<t1>\d+(?:\.\d+)?)s\]\s*:[^\n\"]*?ONLY\s+(?P<spk>[A-Z0-9_]+)",
    re.IGNORECASE,
)

# Optional friendly Thai speaker display names (falls back to uppercase ID if unknown)
_DEFAULT_SPEAKER_LABELS: dict[str, str] = {
    "HONG": "เจ๊หงส์",
    "NON": "นนท์",
    "NOI": "ป้าน้อย",
    "BEER": "ไอ้เบียร์",
    "PRAE": "คุณแพร",
    "CUSTOMER": "ลูกค้า",
    "AKE": "พี่เอก",
    "PHUM": "พี่ภูมิ",
    "SOMJAI": "ป้าสมใจ",
}


def auto_discover_episode_json(input_path: Path) -> Path | None:
    """Look for bstudio episode.json in the input folder or up to 2 parent folders."""
    for p in (input_path.parent, input_path.parent.parent, input_path.parent.parent.parent):
        cand = p / "episode.json"
        if cand.is_file():
            return cand
    return None


def parse_episode_speaker_spans(episode_json_path: Path) -> list[dict[str, Any]]:
    """Extract sorted [{start, end, speaker}] spans from a bstudio episode.json."""
    data = json.loads(episode_json_path.read_text(encoding="utf-8"))
    spans: list[dict[str, Any]] = []
    cursor = 0.0

    for scene in data.get("scenes", []):
        dur = float(scene.get("duration_sec", 10.0) or 10.0)
        prompt = str((scene.get("visual") or {}).get("custom_full_prompt") or "")
        turns = list(_TURN_RE.finditer(prompt))
        if turns:
            for m in turns:
                t0 = cursor + float(m.group("t0"))
                t1 = cursor + float(m.group("t1"))
                raw_spk = m.group("spk").upper()
                spans.append({
                    "start": round(t0, 3),
                    "end": round(max(t0 + 0.1, t1), 3),
                    "speaker": _DEFAULT_SPEAKER_LABELS.get(raw_spk, raw_spk),
                })
        else:
            raw_spk = str(scene.get("speaker_id") or "").upper()
            if raw_spk:
                spans.append({
                    "start": round(cursor, 3),
                    "end": round(cursor + dur, 3),
                    "speaker": _DEFAULT_SPEAKER_LABELS.get(raw_spk, raw_spk),
                })
        cursor += dur

    return spans


def assign_speakers_from_episode(cues: list[CueEvent], episode_json_path: Path) -> int:
    """Assign speaker names to cues & words by maximum temporal overlap with episode.json turns."""
    spans = parse_episode_speaker_spans(episode_json_path)
    if not spans:
        return 0

    assigned = 0
    for cue in cues:
        best_spk: str | None = None
        best_ov = 0.0
        for sp in spans:
            ov = min(cue.end, sp["end"]) - max(cue.start, sp["start"])
            if ov > best_ov:
                best_ov = ov
                best_spk = sp["speaker"]
        if best_spk:
            cue.speaker = best_spk
            for w in cue.words:
                w.speaker = best_spk
            assigned += 1
    return assigned
