"""Exporters for SRT, bdub-compatible timing JSON, and CapCut Desktop Draft folders."""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any

from thaicue.models import CueEvent, QCReport


def format_srt_time(seconds: float) -> str:
    s = max(0.0, seconds)
    ms = int(round(s * 1000))
    hours = ms // 3_600_000
    ms %= 3_600_000
    mins = ms // 60_000
    ms %= 60_000
    secs = ms // 1000
    millis = ms % 1000
    return f"{hours:02d}:{mins:02d}:{secs:02d},{millis:03d}"


def export_srt(cues: list[CueEvent], out_path: Path) -> Path:
    """Export wrapped Thai cues to standard UTF-8 SRT."""
    blocks: list[str] = []
    for idx, cue in enumerate(cues, start=1):
        text = cue.text
        if cue.emoji:
            text = f"{text} {cue.emoji}"
        if cue.secondary_text:
            text = f"{text}\n{cue.secondary_text}"
        blocks.append(f"{idx}\n{format_srt_time(cue.start)} --> {format_srt_time(cue.end)}\n{text}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")
    return out_path


def format_vtt_time(seconds: float) -> str:
    return format_srt_time(seconds).replace(",", ".")


def export_vtt(cues: list[CueEvent], out_path: Path) -> Path:
    """Export wrapped Thai cues to WebVTT (.vtt) for web players and YouTube."""
    blocks: list[str] = ["WEBVTT"]
    for cue in cues:
        text = cue.text
        if cue.emoji:
            text = f"{text} {cue.emoji}"
        if cue.secondary_text:
            text = f"{text}\n{cue.secondary_text}"
        blocks.append(f"{format_vtt_time(cue.start)} --> {format_vtt_time(cue.end)}\n{text}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")
    return out_path


def export_remotion_captions(cues: list[CueEvent], out_path: Path) -> Path:
    """Export official @remotion/captions & remotion-captioneer compatible Caption[] JSON."""
    captions: list[dict[str, Any]] = []
    for cue in cues:
        for idx, w in enumerate(cue.words):
            start_ms = int(round(w.start * 1000))
            end_ms = int(round(w.end * 1000))
            prefix = " " if (captions and idx == 0) else ""
            captions.append({
                "text": prefix + w.text,
                "startMs": start_ms,
                "endMs": max(start_ms + 20, end_ms),
                "timestampMs": (start_ms + end_ms) // 2,
                "confidence": 1.0,
            })
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(captions, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path


def export_txt(cues: list[CueEvent], out_path: Path) -> Path:
    """Export clean plain-text Thai transcript (one cue per line)."""
    lines = [c.text.replace("\n", " ") for c in cues]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path


def export_timing_json(
    cues: list[CueEvent],
    out_path: Path,
    sfx_markers: list[dict[str, Any]] | None = None,
    qc_report: QCReport | None = None,
    preset_name: str | None = None,
) -> Path:
    """Export bdub-compatible .timing.json with word timings, structured cues, SFX markers, and QC."""
    flat_words = [w.to_dict() for cue in cues for w in cue.words]
    payload: dict[str, Any] = {
        "language": "th",
        "preset": preset_name,
        "timing": flat_words,
        "cues": [c.to_dict() for c in cues],
        "sfx_markers": sfx_markers or [],
    }
    if qc_report is not None:
        payload["qc"] = qc_report.to_dict()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path


def _hex_to_rgb_floats(hex_color: str) -> list[float]:
    h = hex_color.strip().lstrip("#")
    if len(h) != 6:
        return [1.0, 1.0, 1.0]
    return [round(int(h[i : i + 2], 16) / 255.0, 4) for i in (0, 2, 4)]


def export_capcut_draft(
    cues: list[CueEvent],
    draft_dir: Path,
    preset: dict[str, Any],
    width: int = 1080,
    height: int = 1920,
    fps: float = 30.0,
    video_path: Path | None = None,
    sfx_markers: list[dict[str, Any]] | None = None,
) -> Path:
    """Generate a CapCut Desktop Draft directory (draft_content.json + draft_meta_info.json)."""
    draft_dir.mkdir(parents=True, exist_ok=True)
    draft_id = str(uuid.uuid4()).upper()
    now_us = int(time.time() * 1_000_000)

    total_sec = max((c.end for c in cues), default=1.0)
    total_us = int(round(total_sec * 1_000_000))

    primary_rgb = _hex_to_rgb_floats(preset.get("primary_color", "#FFFFFF"))
    outline_rgb = _hex_to_rgb_floats(preset.get("outline_color", "#000000"))
    font_size_capcut = max(6.0, round(float(preset.get("font_size_vertical", 72)) / 6.0, 2))
    margin_v_ratio = float(preset.get("margin_v_ratio", 0.22))
    # CapCut normalized Y: -1.0 is bottom, +1.0 is top
    capcut_y = round(-1.0 + (margin_v_ratio * 2.0), 4)

    text_materials: list[dict[str, Any]] = []
    text_segments: list[dict[str, Any]] = []

    for cue in cues:
        mat_id = str(uuid.uuid4()).upper()
        seg_id = str(uuid.uuid4()).upper()
        start_us = int(round(cue.start * 1_000_000))
        dur_us = max(50_000, int(round(cue.duration * 1_000_000)))
        display_text = cue.text + (f" {cue.emoji}" if cue.emoji else "")

        rich_content = {
            "text": display_text,
            "styles": [
                {
                    "range": [0, len(display_text)],
                    "size": font_size_capcut,
                    "bold": bool(preset.get("bold", True)),
                    "fill": {"alpha": 1.0, "content": {"solid": {"color": primary_rgb}}},
                    "strokes": [
                        {
                            "width": round(float(preset.get("outline_width", 5)) / 50.0, 4),
                            "content": {"solid": {"color": outline_rgb}},
                        }
                    ],
                }
            ],
        }

        text_materials.append({
            "id": mat_id,
            "type": "subtitle",
            "content": json.dumps(rich_content, ensure_ascii=False),
            "alignment": 1,
            "font_size": font_size_capcut,
            "text_color": preset.get("primary_color", "#FFFFFF"),
            "bold_width": 0.008 if preset.get("bold", True) else 0.0,
            "border_color": preset.get("outline_color", "#000000"),
            "border_width": round(float(preset.get("outline_width", 5)) / 50.0, 4),
        })

        text_segments.append({
            "id": seg_id,
            "material_id": mat_id,
            "target_timerange": {"start": start_us, "duration": dur_us},
            "clip": {
                "alpha": 1.0,
                "scale": {"x": 1.0, "y": 1.0},
                "transform": {"x": 0.0, "y": capcut_y},
                "rotation": 0.0,
            },
            "visible": True,
        })

    tracks: list[dict[str, Any]] = []
    video_materials: list[dict[str, Any]] = []

    if video_path:
        vid_id = str(uuid.uuid4()).upper()
        video_materials.append({
            "id": vid_id,
            "type": "video",
            "path": str(video_path.resolve()),
            "material_name": video_path.name,
            "width": width,
            "height": height,
            "duration": total_us,
        })
        tracks.append({
            "id": str(uuid.uuid4()).upper(),
            "type": "video",
            "segments": [
                {
                    "id": str(uuid.uuid4()).upper(),
                    "material_id": vid_id,
                    "source_timerange": {"start": 0, "duration": total_us},
                    "target_timerange": {"start": 0, "duration": total_us},
                    "visible": True,
                }
            ],
        })

    tracks.append({
        "id": str(uuid.uuid4()).upper(),
        "type": "text",
        "segments": text_segments,
    })

    draft_content = {
        "id": draft_id,
        "name": draft_dir.name,
        "version": 360000,
        "platform": {"os": "windows", "app_source": "thaicue"},
        "canvas_config": {"width": width, "height": height, "ratio": f"{width}:{height}"},
        "fps": fps,
        "duration": total_us,
        "materials": {
            "videos": video_materials,
            "texts": text_materials,
            "audios": [],
            "stickers": [],
        },
        "tracks": tracks,
        "extra_info": {
            "generator": "thaicue",
            "preset": preset.get("name"),
            "sfx_markers": sfx_markers or [],
        },
    }

    draft_meta = {
        "draft_id": draft_id,
        "draft_name": draft_dir.name,
        "draft_fold_path": str(draft_dir.resolve()),
        "draft_root_path": str(draft_dir.parent.resolve()),
        "tm_draft_create": now_us,
        "tm_draft_modified": now_us,
        "tm_duration": total_us,
    }

    (draft_dir / "draft_content.json").write_text(
        json.dumps(draft_content, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (draft_dir / "draft_meta_info.json").write_text(
        json.dumps(draft_meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return draft_dir
