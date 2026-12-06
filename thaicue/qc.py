"""Thai subtitle QC auditor (CPS, overlap, duration, line overflow, safe area) & auto-timing fixer."""

from __future__ import annotations

from typing import Any

from thaicue.models import CueEvent, QCIssue, QCReport
from thaicue.segmenter import thai_visual_length


def audit_cues(
    cues: list[CueEvent],
    max_visual_chars: float = 20.0,
    max_cps: float = 20.0,
    min_duration: float = 0.45,
    max_duration: float = 5.5,
    preset: dict[str, Any] | None = None,
    aspect_ratio: str = "9:16",
) -> QCReport:
    """Run Netflix/Thai-aware quality checks on a list of CueEvents."""
    issues: list[QCIssue] = []
    cps_values: list[float] = []

    if preset and aspect_ratio == "9:16":
        margin_v = float(preset.get("margin_v_ratio", 0.2))
        if margin_v < 0.14:
            issues.append(
                QCIssue(
                    cue_index=0,
                    code="SAFE_AREA_VERTICAL",
                    severity="warning",
                    message=f"margin_v_ratio={margin_v:.2f} อาจชนแถบ UI ด้านล่างของ TikTok/Reels (แนะนำ >= 0.16)",
                    start=0.0,
                    end=0.0,
                )
            )

    for idx, cue in enumerate(cues):
        dur = cue.duration
        vis_len = sum(thai_visual_length(ln) for ln in cue.line_texts())
        cps = vis_len / dur if dur > 0 else 999.0
        cps_values.append(cps)

        if dur <= 0.0:
            issues.append(
                QCIssue(cue.index, "ZERO_DURATION", "error", "ระยะเวลาซับเป็น 0 หรือติดลบ", cue.start, cue.end)
            )
        elif dur < min_duration:
            issues.append(
                QCIssue(
                    cue.index,
                    "TOO_SHORT",
                    "warning",
                    f"ซับสั้นเกินไป ({dur:.2f}s < {min_duration:.2f}s): {cue.text.replace(chr(10), ' / ')}",
                    cue.start,
                    cue.end,
                )
            )
        elif dur > max_duration:
            issues.append(
                QCIssue(
                    cue.index,
                    "TOO_LONG",
                    "warning",
                    f"ซับค้างนานเกินไป ({dur:.2f}s > {max_duration:.2f}s)",
                    cue.start,
                    cue.end,
                )
            )

        if cps > max_cps:
            issues.append(
                QCIssue(
                    cue.index,
                    "HIGH_CPS",
                    "warning",
                    f"ความเร็วอ่านสูงเกินไป ({cps:.1f} CPS > {max_cps:.1f}): {cue.text.replace(chr(10), ' / ')}",
                    cue.start,
                    cue.end,
                )
            )

        for ln in cue.line_texts():
            lw = thai_visual_length(ln)
            if lw > max_visual_chars * 1.15:
                issues.append(
                    QCIssue(
                        cue.index,
                        "LINE_OVERFLOW",
                        "warning",
                        f"บรรทัดกว้างเกินกำหนด ({lw:.1f} > {max_visual_chars:.1f}): {ln}",
                        cue.start,
                        cue.end,
                    )
                )

        if idx + 1 < len(cues):
            nxt = cues[idx + 1]
            if cue.end > nxt.start + 0.001:
                issues.append(
                    QCIssue(
                        cue.index,
                        "OVERLAP",
                        "error",
                        f"เวลาซ้อนกับซับถัดไป #{nxt.index} ({cue.end:.3f}s > {nxt.start:.3f}s)",
                        cue.start,
                        cue.end,
                    )
                )

    avg_cps = sum(cps_values) / len(cps_values) if cps_values else 0.0
    peak_cps = max(cps_values) if cps_values else 0.0
    return QCReport(total_cues=len(cues), max_cps=peak_cps, avg_cps=avg_cps, issues=issues)


def fix_timing(
    cues: list[CueEvent],
    min_duration: float = 0.50,
    min_gap: float = 0.02,
    bridge_gap: float = 0.08,
) -> int:
    """Automatically fix overlaps, extend ultra-short cues into free gaps, and clamp word timings."""
    fixes = 0
    if not cues:
        return 0

    for idx, cue in enumerate(cues):
        cue.index = idx + 1
        if cue.end <= cue.start:
            cue.end = round(cue.start + min_duration, 3)
            fixes += 1

        nxt = cues[idx + 1] if idx + 1 < len(cues) else None

        # Fix overlap with next cue
        if nxt and cue.end > nxt.start - min_gap:
            new_end = round(max(cue.start + 0.05, nxt.start - min_gap), 3)
            if new_end != cue.end:
                cue.end = new_end
                fixes += 1

        # Extend overly short cue if free gap exists before next cue
        if cue.duration < min_duration:
            target_end = round(cue.start + min_duration, 3)
            if nxt:
                target_end = min(target_end, round(nxt.start - min_gap, 3))
            if target_end > cue.end + 0.01:
                cue.end = target_end
                fixes += 1

        # Close tiny micro-gaps (< bridge_gap) to eliminate visual flicker
        if nxt:
            gap = nxt.start - cue.end
            if 0.0 < gap <= bridge_gap:
                cue.end = round(nxt.start - 0.005, 3)
                fixes += 1

        # Keep internal word tokens inside [cue.start, cue.end] and monotonic
        words = cue.words
        for w_idx, w in enumerate(words):
            if w.start < cue.start:
                w.start = cue.start
            if w.end > cue.end:
                w.end = cue.end
            if w_idx > 0 and w.start < words[w_idx - 1].end:
                w.start = words[w_idx - 1].end
            if w.end <= w.start:
                w.end = round(min(cue.end, w.start + 0.03), 3)

    return fixes
