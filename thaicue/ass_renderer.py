"""ASS (Advanced SubStation Alpha) kinetic subtitle renderer for all thaicue presets."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from thaicue.enricher import build_speaker_color_map
from thaicue.models import CueEvent, WordToken, _needs_space
from thaicue.presets import resolve_layout


def hex_to_ass_color(hex_color: str, alpha: float = 0.0) -> str:
    """Convert #RRGGBB and transparency alpha (0.0=opaque, 1.0=transparent) to ASS &HAABBGGRR."""
    h = hex_color.strip().lstrip("#")
    if len(h) != 6:
        h = "FFFFFF"
    r, g, b = h[0:2], h[2:4], h[4:6]
    a_byte = max(0, min(255, int(round(alpha * 255))))
    return f"&H{a_byte:02X}{b.upper()}{g.upper()}{r.upper()}"


def hex_to_ass_bgr(hex_color: str) -> str:
    """Convert #RRGGBB to inline ASS override color &HBBGGRR&."""
    h = hex_color.strip().lstrip("#")
    if len(h) != 6:
        h = "FFFFFF"
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{b.upper()}{g.upper()}{r.upper()}&"


def format_ass_time(seconds: float) -> str:
    """Format seconds as ASS timestamp H:MM:SS.cc."""
    s = max(0.0, seconds)
    cs = int(round(s * 100))
    hours = cs // 360000
    cs %= 360000
    mins = cs // 6000
    cs %= 6000
    secs = cs // 100
    centis = cs % 100
    return f"{hours}:{mins:02d}:{secs:02d}.{centis:02d}"


def escape_ass_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def render_ass(
    cues: list[CueEvent],
    preset: dict[str, Any],
    width: int = 1080,
    height: int = 1920,
    out_path: Path | None = None,
) -> str:
    """Generate a complete ASS subtitle script for the given cues and preset."""
    layout = resolve_layout(preset, width=width, height=height)
    font_name = str(preset.get("font_name", "Anuphan"))
    font_size = layout["font_size"]
    bold = -1 if preset.get("bold", True) else 0
    outline_w = float(layout.get("outline_width", preset.get("outline_width", 5)))
    shadow_d = float(preset.get("shadow_depth", 3))
    border_style = int(preset.get("border_style", 1))
    alignment = int(layout["alignment"])
    margin_v = layout["margin_v"]
    margin_h = layout["margin_h"]

    primary_c = hex_to_ass_color(preset.get("primary_color", "#FFFFFF"), 0.0)
    active_c = hex_to_ass_color(preset.get("active_color", "#FFE600"), 0.0)
    outline_c = hex_to_ass_color(preset.get("outline_color", "#000000"), 0.0)
    box_alpha = float(preset.get("box_alpha", 0.0))
    back_c = (
        hex_to_ass_color(preset.get("box_color", "#000000"), max(0.0, 1.0 - box_alpha))
        if border_style == 3
        else hex_to_ass_color(preset.get("shadow_color", "#000000"), 0.45)
    )

    sec_size = max(18, int(round(font_size * float(preset.get("secondary_font_scale", 0.72)))))
    sec_color = hex_to_ass_color(preset.get("secondary_color", "#D1D5DB"), 0.0)
    sec_margin_v = max(16, margin_v - int(sec_size * 1.45))

    hook_title_size = max(28, int(round(font_size * 0.92)))
    hook_title_margin_v = max(40, int(round(height * 0.13)))
    hook_title_bg = hex_to_ass_color(preset.get("hook_color", "#FF3B30"), 0.10)

    header = [
        "[Script Info]",
        "Title: thaicue generated subtitles",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,{font_name},{font_size},{primary_c},{active_c},{outline_c},{back_c},"
        f"{bold},0,0,0,100,100,0,0,{border_style},{outline_w:.1f},{shadow_d:.1f},"
        f"{alignment},{margin_h},{margin_h},{margin_v},1",
        f"Style: Secondary,{font_name},{sec_size},{sec_color},{active_c},{outline_c},{back_c},"
        f"0,0,0,0,100,100,0,0,1,{max(1.5, outline_w * 0.6):.1f},{max(1.0, shadow_d * 0.6):.1f},"
        f"{alignment},{margin_h},{margin_h},{sec_margin_v},1",
        f"Style: HookTitle,{font_name},{hook_title_size},{primary_c},{active_c},{hook_title_bg},{hook_title_bg},"
        f"-1,0,0,0,100,100,0,0,3,10.0,0.0,8,{margin_h},{margin_h},{hook_title_margin_v},1",
        f"Style: SpeakerTag,{font_name},{max(22, int(round(font_size * 0.56)))},{primary_c},{active_c},{outline_c},{back_c},"
        f"-1,0,0,0,100,100,0,0,1,{max(2.0, outline_w * 0.65):.1f},{max(1.0, shadow_d * 0.6):.1f},"
        f"{alignment},{margin_h},{margin_h},{margin_v + int(round(font_size * 2.35))},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    speaker_colors = build_speaker_color_map(cues, list(preset.get("speaker_palette", [])))
    mode = str(preset.get("mode", "pop_word"))
    hook_sec = float(preset.get("hook_sec", 0.0) or 0.0)
    hook_color = str(preset.get("hook_color", preset.get("active_color", "#FFE600")))
    hook_title = str(preset.get("hook_title", "") or "").strip()
    events: list[str] = []

    if hook_title and hook_sec > 0.0:
        ht_txt = escape_ass_text(hook_title)
        hook_anim = str(preset.get("hook_anim", "pop-in"))
        anim_tag = _build_hook_anim_tag(hook_anim, width, hook_title_margin_v)
        events.append(
            f"Dialogue: 2,{format_ass_time(0.0)},{format_ass_time(hook_sec)},HookTitle,,0,0,0,,"
            f"{anim_tag}{ht_txt}"
        )

    kinetic_modes = {
        "pop_word", "karaoke_pill", "keyword_emphasis",
        "typewriter", "neon_glow", "slide_up", "glitch_punch", "wave_bounce",
    }
    speaker_label_mode = str(preset.get("speaker_label", "show" if preset.get("show_speaker") else "none")).lower()
    use_speaker_colors = speaker_label_mode != "off"
    show_speaker = speaker_label_mode == "show" or bool(preset.get("show_speaker", False))
    for cue in cues:
        is_hook = hook_sec > 0.0 and cue.start < hook_sec
        if is_hook:
            spk_hex = hook_color
        elif use_speaker_colors and cue.speaker:
            spk_hex = speaker_colors.get(cue.speaker, preset.get("active_color", "#FFE600"))
        else:
            spk_hex = str(preset.get("active_color", "#FFE600"))
        if show_speaker and cue.speaker:
            spk_bgr = hex_to_ass_bgr(spk_hex)
            spk_txt = escape_ass_text(cue.speaker)
            events.append(
                f"Dialogue: 2,{format_ass_time(cue.start)},{format_ass_time(cue.end)},SpeakerTag,"
                f"{cue.speaker},0,0,0,,{{\\c{spk_bgr}\\fad(60,60)}}{spk_txt}"
            )
        if mode in kinetic_modes:
            events.extend(_render_kinetic_cue(cue, preset, mode, spk_hex, width=width, height=height, margin_v=margin_v, alignment=alignment, layout=layout, is_hook=is_hook))
        else:
            events.extend(_render_static_cue(cue, preset, spk_hex))

        if cue.secondary_text:
            sec_txt = escape_ass_text(cue.secondary_text)
            events.append(
                f"Dialogue: 0,{format_ass_time(cue.start)},{format_ass_time(cue.end)},Secondary,,0,0,0,,{sec_txt}"
            )

    content = "\n".join(header + events) + "\n"
    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(content, encoding="utf-8-sig")
    return content


def _build_hook_anim_tag(anim: str, width: int, top_y: int) -> str:
    """Build ASS animation tags for top Hook title banner (inspired by video-subtitle-skill)."""
    cx = width // 2
    if anim == "zoom":
        return "{\\fad(100,220)\\fscx60\\fscy60\\t(0,160,\\fscx100\\fscy100)}"
    if anim == "drop":
        return f"{{\\fad(80,220)\\move({cx},{max(10, top_y - 48)},{cx},{top_y},0,180)}}"
    if anim == "glow":
        return "{\\fad(120,240)\\blur5\\t(0,220,\\blur1.2)}"
    if anim == "scale-punch":
        return "{\\fad(60,220)\\fscx128\\fscy128\\t(0,120,\\fscx100\\fscy100)}"
    if anim == "bounce":
        return "{\\fad(80,220)\\fscx76\\fscy76\\t(0,90,\\fscx108\\fscy108)\\t(90,160,\\fscx100\\fscy100)}"
    return "{\\fad(120,240)\\fscx92\\fscy92\\t(0,110,\\fscx100\\fscy100)}"


def _render_kinetic_cue(
    cue: CueEvent,
    preset: dict[str, Any],
    mode: str,
    active_hex: str,
    width: int = 1080,
    height: int = 1920,
    margin_v: int = 220,
    alignment: int = 2,
    layout: dict[str, Any] | None = None,
    is_hook: bool = False,
) -> list[str]:
    """Render word-by-word kinetic dialogue lines so each spoken word pops/highlights smoothly."""
    flat_words = cue.words
    if not flat_words:
        return []

    primary_bgr = hex_to_ass_bgr(preset.get("primary_color", "#FFFFFF"))
    active_bgr = hex_to_ass_bgr(active_hex)
    emph_bgr = hex_to_ass_bgr(preset.get("emphasis_color", "#00FF9D"))
    active_bg_hex = preset.get("active_bg_color")
    active_bg_bgr = hex_to_ass_bgr(active_bg_hex) if active_bg_hex else None
    outline_bgr = hex_to_ass_bgr(preset.get("outline_color", "#000000"))
    wave_palette = [hex_to_ass_bgr(c) for c in preset.get("wave_palette", [])]

    base_pop = int((layout or {}).get("pop_scale", preset.get("pop_scale", 116)))
    pop_scale = int(preset.get("hook_scale", base_pop + 4)) if is_hook else base_pop
    pop_ms = int((layout or {}).get("pop_ms", preset.get("pop_ms", 85)))
    emph_scale = int(preset.get("emphasis_scale", max(pop_scale, 118)))
    enter_scale = int(preset.get("line_enter_scale", 92))
    glow_blur = float(preset.get("glow_blur", 0.0))
    slide_px = int(preset.get("slide_px", 28))
    slide_ms = int(preset.get("slide_ms", 130))

    lines_out: list[str] = []
    for active_idx, active_word in enumerate(flat_words):
        seg_start = cue.start if active_idx == 0 else active_word.start
        seg_end = cue.end if active_idx == len(flat_words) - 1 else max(
            active_word.end, flat_words[active_idx + 1].start
        )
        seg_end = max(seg_start + 0.02, seg_end)
        word_active_bgr = (
            wave_palette[active_idx % len(wave_palette)]
            if (mode == "wave_bounce" and wave_palette)
            else active_bgr
        )

        rendered_lines: list[str] = []
        cursor = 0
        for line_tokens in cue.lines:
            rendered_lines.append(
                _format_kinetic_line(
                    line_tokens=line_tokens,
                    start_offset=cursor,
                    active_idx=active_idx,
                    mode=mode,
                    primary_bgr=primary_bgr,
                    active_bgr=word_active_bgr,
                    emph_bgr=emph_bgr,
                    active_bg_bgr=active_bg_bgr,
                    outline_bgr=outline_bgr,
                    pop_scale=pop_scale,
                    pop_ms=pop_ms,
                    emph_scale=emph_scale,
                )
            )
            cursor += len(line_tokens)

        text_body = "\\N".join(ln for ln in rendered_lines if ln)
        if not text_body:
            continue
        if cue.emoji and (mode != "typewriter" or active_idx == len(flat_words) - 1):
            text_body = f"{text_body} {cue.emoji}"

        # Mode-specific cue prefix tags
        prefix = ""
        if mode == "neon_glow" and glow_blur > 0:
            prefix += f"{{\\blur{glow_blur:.1f}}}"
        if mode == "slide_up":
            cx = width // 2
            if alignment == 5:
                base_y = height // 2
            elif alignment == 8:
                base_y = margin_v
            else:
                base_y = height - margin_v
            if active_idx == 0:
                prefix += f"{{\\fad(80,0)\\move({cx},{base_y + slide_px},{cx},{base_y},0,{slide_ms})}}"
            else:
                prefix += f"{{\\pos({cx},{base_y})}}"
        elif mode == "glitch_punch" and active_idx == 0:
            prefix += "{\\frz-2.2\\fscx110\\fscy110\\t(0,65,\\frz0\\fscx100\\fscy100)}"
        elif active_idx == 0 and 50 <= enter_scale < 100:
            prefix += f"{{\\fscx{enter_scale}\\fscy{enter_scale}\\t(0,75,\\fscx100\\fscy100)}}"

        lines_out.append(
            f"Dialogue: 1,{format_ass_time(seg_start)},{format_ass_time(seg_end)},Default,"
            f"{cue.speaker or ''},0,0,0,,{prefix}{text_body}"
        )
    return lines_out


def _format_kinetic_line(
    line_tokens: list[WordToken],
    start_offset: int,
    active_idx: int,
    mode: str,
    primary_bgr: str,
    active_bgr: str,
    emph_bgr: str,
    active_bg_bgr: str | None,
    outline_bgr: str,
    pop_scale: int,
    pop_ms: int,
    emph_scale: int,
) -> str:
    parts: list[str] = []
    prev_raw = ""
    for i, tok in enumerate(line_tokens):
        global_i = start_offset + i
        # Typewriter mode reveals words progressively one by one
        if mode == "typewriter" and global_i > active_idx:
            continue
        if mode == "karaoke_pill":
            sep = "\\h" if prev_raw else ""
        else:
            sep = " " if (prev_raw and _needs_space(prev_raw, tok.text)) else ""
        safe_txt = escape_ass_text(tok.text)

        if global_i == active_idx:
            # Zero-jitter vertical-only bounce (fscx stays 100 so neighboring words never jump horizontally)
            if mode == "karaoke_pill" and active_bg_bgr:
                tag = (
                    f"{{\\c{active_bgr}\\3c{active_bg_bgr}\\bord5"
                    f"\\fscx100\\fscy{pop_scale}\\t(0,{pop_ms},\\fscx100\\fscy100)}}"
                )
            elif tok.emphasized and mode == "keyword_emphasis":
                tag = (
                    f"{{\\c{emph_bgr}\\fscx100\\fscy{emph_scale}"
                    f"\\t(0,{pop_ms},\\fscx100\\fscy106)}}"
                )
            else:
                tag = (
                    f"{{\\c{active_bgr}\\fscx100\\fscy{pop_scale}"
                    f"\\t(0,{pop_ms},\\fscx100\\fscy100)}}"
                )
            reset = f"{{\\c{primary_bgr}\\3c{outline_bgr}\\fscx100\\fscy100}}"
            parts.append(f"{sep}{tag}{safe_txt}{reset}")
        elif tok.emphasized and mode in ("keyword_emphasis", "pop_word"):
            scale_tag = f"\\fscx100\\fscy{min(110, emph_scale - 8)}" if mode == "keyword_emphasis" else ""
            parts.append(f"{sep}{{\\c{emph_bgr}{scale_tag}}}{safe_txt}{{\\c{primary_bgr}\\fscx100\\fscy100}}")
        else:
            parts.append(f"{sep}{safe_txt}")
        prev_raw = tok.text
    return "".join(parts)


def _render_static_cue(cue: CueEvent, preset: dict[str, Any], spk_hex: str) -> list[str]:
    """Render static / news-bar / cinema-minimal / bilingual cue lines."""
    primary_bgr = hex_to_ass_bgr(preset.get("primary_color", "#FFFFFF"))
    emph_bgr = hex_to_ass_bgr(preset.get("emphasis_color", "#F97316"))
    fade_in = int(preset.get("fade_in_ms", 0))
    fade_out = int(preset.get("fade_out_ms", 0))
    fade_tag = f"{{\\fad({fade_in},{fade_out})}}" if (fade_in or fade_out) else ""

    rendered_lines: list[str] = []
    for line_tokens in cue.lines:
        parts: list[str] = []
        prev_raw = ""
        for tok in line_tokens:
            sep = " " if (prev_raw and _needs_space(prev_raw, tok.text)) else ""
            safe_txt = escape_ass_text(tok.text)
            if tok.emphasized:
                parts.append(f"{sep}{{\\c{emph_bgr}}}{safe_txt}{{\\c{primary_bgr}}}")
            else:
                parts.append(f"{sep}{safe_txt}")
            prev_raw = tok.text
        rendered_lines.append("".join(parts))

    body = "\\N".join(rendered_lines)
    if cue.emoji:
        body = f"{body} {cue.emoji}"
    if cue.speaker and preset.get("mode") != "minimal":
        spk_bgr = hex_to_ass_bgr(spk_hex)
        body = f"{{\\c{spk_bgr}}}{body}"

    return [
        f"Dialogue: 1,{format_ass_time(cue.start)},{format_ass_time(cue.end)},Default,"
        f"{cue.speaker or ''},0,0,0,,{fade_tag}{body}"
    ]
