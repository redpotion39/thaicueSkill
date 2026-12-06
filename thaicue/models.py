"""Core data models for thaicue."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class WordToken:
    """A single timed word or protected phrase token."""

    text: str
    start: float
    end: float
    speaker: str | None = None
    emphasized: bool = False
    emoji: str | None = None
    sfx: str | None = None

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "text": self.text,
            "start": round(self.start, 3),
            "end": round(self.end, 3),
        }
        if self.speaker:
            data["speaker"] = self.speaker
        if self.emphasized:
            data["emphasized"] = True
        if self.emoji:
            data["emoji"] = self.emoji
        if self.sfx:
            data["sfx"] = self.sfx
        return data


@dataclass
class CueEvent:
    """A subtitle cue block composed of 1..N wrapped lines of WordTokens."""

    index: int
    start: float
    end: float
    lines: list[list[WordToken]] = field(default_factory=list)
    secondary_text: str | None = None
    speaker: str | None = None
    emoji: str | None = None
    sfx: str | None = None

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)

    @property
    def words(self) -> list[WordToken]:
        return [w for line in self.lines for w in line]

    def line_texts(self) -> list[str]:
        return [_join_thai_tokens(line) for line in self.lines]

    @property
    def text(self) -> str:
        return "\n".join(self.line_texts())

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "index": self.index,
            "start": round(self.start, 3),
            "end": round(self.end, 3),
            "text": self.text,
            "lines": [[w.to_dict() for w in line] for line in self.lines],
        }
        if self.secondary_text:
            data["secondary_text"] = self.secondary_text
        if self.speaker:
            data["speaker"] = self.speaker
        if self.emoji:
            data["emoji"] = self.emoji
        if self.sfx:
            data["sfx"] = self.sfx
        return data


@dataclass
class QCIssue:
    """A single subtitle quality-control finding."""

    cue_index: int
    code: str
    severity: str  # "error" | "warning" | "info"
    message: str
    start: float
    end: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "cue_index": self.cue_index,
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
            "start": round(self.start, 3),
            "end": round(self.end, 3),
        }


@dataclass
class QCReport:
    """Aggregate QC report for a subtitle track."""

    total_cues: int
    max_cps: float
    avg_cps: float
    issues: list[QCIssue] = field(default_factory=list)
    fixes_applied: int = 0

    @property
    def passed(self) -> bool:
        return not any(i.severity == "error" for i in self.issues)

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_cues": self.total_cues,
            "max_cps": round(self.max_cps, 2),
            "avg_cps": round(self.avg_cps, 2),
            "passed": self.passed,
            "fixes_applied": self.fixes_applied,
            "issues": [i.to_dict() for i in self.issues],
        }


def _join_thai_tokens(tokens: list[WordToken]) -> str:
    """Join Thai and Latin/number tokens with natural spacing."""
    out: list[str] = []
    for tok in tokens:
        t = tok.text
        if not t:
            continue
        if not out:
            out.append(t)
            continue
        prev = out[-1]
        if _needs_space(prev, t):
            out.append(" " + t)
        else:
            out.append(t)
    return "".join(out)


def _needs_space(prev: str, curr: str) -> bool:
    if prev.endswith((" ", "(", "[", '"', "'", "฿", "$")) or curr.startswith((" ", ")", "]", ",", ".", "!", "?", ":", ";", "%")):
        return False
    prev_last = prev[-1]
    curr_first = curr[0]
    prev_latin = prev_last.isascii() and (prev_last.isalnum() or prev_last in "%")
    curr_latin = curr_first.isascii() and curr_first.isalnum()
    # Add space between two Latin/number tokens, or between Thai and Latin/number for readability
    if prev_latin and curr_latin:
        return True
    prev_thai = "\u0e00" <= prev_last <= "\u0e7f"
    curr_thai = "\u0e00" <= curr_first <= "\u0e7f"
    if (prev_thai and curr_latin) or (prev_latin and curr_thai):
        return True
    return False
