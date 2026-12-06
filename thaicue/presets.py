"""Style preset loader and aspect-ratio responsive layout calculator."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from thaicue import PRESETS_DIR


def list_presets() -> list[dict[str, str]]:
    """Return metadata for all built-in presets."""
    items: list[dict[str, str]] = []
    if not PRESETS_DIR.is_dir():
        return items
    for p in sorted(PRESETS_DIR.glob("*.json")):
        data = json.loads(p.read_text(encoding="utf-8"))
        items.append({
            "name": data.get("name", p.stem),
            "display_name": data.get("display_name", p.stem),
            "mode": data.get("mode", "pop_word"),
            "description": data.get("description", ""),
            "path": str(p),
        })
    return items


def load_preset(preset_name_or_path: str, overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    """Load a built-in preset by name or a custom preset from a JSON file path."""
    candidate = Path(preset_name_or_path)
    if candidate.is_file():
        data = json.loads(candidate.read_text(encoding="utf-8"))
    else:
        builtin = PRESETS_DIR / f"{preset_name_or_path}.json"
        if not builtin.is_file():
            available = ", ".join(p["name"] for p in list_presets())
            raise FileNotFoundError(f"Preset '{preset_name_or_path}' not found. Available: {available}")
        data = json.loads(builtin.read_text(encoding="utf-8"))

    if overrides:
        for k, v in overrides.items():
            if v is not None:
                data[k] = v
    return data


SIZE_MULTIPLIERS: dict[str, float] = {
    "normal": 1.0,
    "large": 1.22,
    "xlarge": 1.45,
}

# Social-safe position presets: (ASS Alignment, margin_v_ratio)
# Alignment: 2=bottom-center, 5=middle-center, 8=top-center
POSITION_PRESETS: dict[str, tuple[int, float]] = {
    "lower-safe": (2, 0.28),  # Above TikTok / Reels / Shorts bottom UI & caption bar
    "center": (5, 0.0),       # Dead center (Hormozi / Submagic viral style)
    "upper-mid": (8, 0.26),   # Upper-middle (clears lower subject & top UI)
    "top": (8, 0.14),         # Top safe zone
    "bottom": (2, 0.12),      # Classic cinema / YouTube landscape bottom
}


def resolve_layout(preset: dict[str, Any], width: int, height: int) -> dict[str, Any]:
    """Compute responsive font size, margins, alignment, and max visual chars for given video resolution."""
    is_vertical = height > width
    is_square = abs(width - height) <= 10

    if is_vertical:
        aspect = "9:16"
        base_font = int(preset.get("font_size_vertical", 72))
        scale = width / 1080.0
        base_max_chars = float(preset.get("max_visual_chars_vertical", 18))
    elif is_square:
        aspect = "1:1"
        base_font = int((preset.get("font_size_vertical", 72) + preset.get("font_size_horizontal", 54)) / 2)
        scale = width / 1080.0
        base_max_chars = float(preset.get("max_visual_chars_vertical", 20)) + 2
    else:
        aspect = "16:9"
        base_font = int(preset.get("font_size_horizontal", 54))
        scale = height / 1080.0
        base_max_chars = float(preset.get("max_visual_chars_horizontal", 34))

    size_tier = str(preset.get("size_tier", "normal")).lower()
    size_mult = SIZE_MULTIPLIERS.get(size_tier, 1.0)
    font_size = max(24, int(round(base_font * scale * size_mult)))
    # Automatically tighten chars-per-line when font is larger so lines stay inside horizontal safe margins
    max_chars = max(8.0, round(base_max_chars / (size_mult ** 0.85), 1))

    # Adaptive bounce & outline: larger fonts use proportionally tighter bounce so text never feels overly jumpy
    base_pop = int(preset.get("pop_scale", 116))
    base_pop_ms = int(preset.get("pop_ms", 80))
    base_outline = float(preset.get("outline_width", 5.0))
    bounce_damp = {"normal": 1.0, "large": 0.75, "xlarge": 0.58}.get(size_tier, 1.0)
    ms_scale = {"normal": 1.0, "large": 1.12, "xlarge": 1.25}.get(size_tier, 1.0)
    outline_scale = {"normal": 1.0, "large": 1.12, "xlarge": 1.25}.get(size_tier, 1.0)

    effective_pop_scale = 100 + int(round((base_pop - 100) * bounce_damp)) if base_pop > 100 else base_pop
    effective_pop_ms = int(round(base_pop_ms * ms_scale)) if base_pop_ms > 0 else 0
    effective_outline = round(base_outline * outline_scale, 1)

    alignment = int(preset.get("alignment", 2))
    margin_v_ratio = float(preset.get("margin_v_ratio", 0.28 if is_vertical else 0.14))
    pos_name = preset.get("position")
    if pos_name and str(pos_name).lower() in POSITION_PRESETS:
        alignment, margin_v_ratio = POSITION_PRESETS[str(pos_name).lower()]
        # Allow explicit margin_v_ratio override if user passed both --position and --margin-v
        if preset.get("_explicit_margin_v") is not None:
            margin_v_ratio = float(preset["_explicit_margin_v"])

    margin_v = 0 if alignment == 5 else max(24, int(round(height * margin_v_ratio)))
    margin_h = max(24, int(round(width * float(preset.get("margin_h_ratio", 0.08)))))

    return {
        "width": width,
        "height": height,
        "aspect_ratio": aspect,
        "size_tier": size_tier,
        "position": pos_name or "preset-default",
        "alignment": alignment,
        "font_size": font_size,
        "outline_width": effective_outline,
        "pop_scale": effective_pop_scale,
        "pop_ms": effective_pop_ms,
        "margin_v": margin_v,
        "margin_v_ratio": margin_v_ratio,
        "margin_h": margin_h,
        "max_visual_chars": max_chars,
        "max_lines": int(preset.get("max_lines", 2)),
    }
