"""Unified CLI for thaicue: build, transcribe, qc, preview-sheet, tuner, batch, presets."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from thaicue.ass_renderer import render_ass
from thaicue.dictionary import load_dictionary
from thaicue.editor import generate_transcript_editor_html
from thaicue.enricher import enrich_cues
from thaicue.episode_sync import assign_speakers_from_episode, auto_discover_episode_json
from thaicue.exporters import (
    export_capcut_draft,
    export_remotion_captions,
    export_srt,
    export_timing_json,
    export_txt,
    export_vtt,
)
from thaicue.ffmpeg_runner import burn_subtitles, probe_video
from thaicue.models import CueEvent, WordToken
from thaicue.parsers import parse_srt_or_vtt, parse_timing_json, segments_to_cues
from thaicue.presets import list_presets, load_preset, resolve_layout
from thaicue.preview import generate_contact_sheet, generate_style_tuner_html
from thaicue.qc import audit_cues, fix_timing
from thaicue.segmenter import chunk_words_to_cues, refine_word_timings, wrap_tokens_balanced
from thaicue.spellcheck import SpellcheckReport, spellcheck_words
from thaicue.transcriber import align_words_to_script, transcribe_media

MEDIA_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".wav", ".mp3", ".m4a", ".aac", ".flac"}
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi"}


def _load_cues_from_input(
    input_path: Path,
    bundle: Any,
    layout: dict[str, Any],
    preset: dict[str, Any] | None = None,
    engine: str = "auto",
    model: str = "auto",
    language: str = "th",
    script_path: Path | None = None,
    use_cache: bool = True,
) -> list[CueEvent]:
    ext = input_path.suffix.lower()
    script_text = script_path.read_text(encoding="utf-8") if (script_path and script_path.is_file()) else None
    is_kinetic = bool(
        preset and preset.get("mode") in (
            "pop_word", "karaoke_pill", "keyword_emphasis",
            "typewriter", "neon_glow", "slide_up", "glitch_punch", "wave_bounce",
        )
    )
    max_dur = float((preset or {}).get("max_cue_duration", 2.4 if is_kinetic else 3.8))
    pause_gap = float((preset or {}).get("pause_gap", 0.30 if is_kinetic else 0.45))

    if ext in {".srt", ".vtt"}:
        segs = parse_srt_or_vtt(input_path)
        cues = segments_to_cues(
            segs,
            bundle=bundle,
            max_visual_chars=layout["max_visual_chars"],
            max_lines=layout["max_lines"],
        )
        if script_text:
            flat_words = [w for c in cues for w in c.words]
            aligned = align_words_to_script(flat_words, script_text, bundle)
            return chunk_words_to_cues(aligned, layout["max_visual_chars"], layout["max_lines"], max_duration=max_dur, pause_gap=pause_gap)
        return cues

    if ext == ".json":
        words, segs = parse_timing_json(input_path)
        if words:
            refined = align_words_to_script(words, script_text, bundle) if script_text else refine_word_timings(words, bundle)
            return chunk_words_to_cues(refined, layout["max_visual_chars"], layout["max_lines"], max_duration=max_dur, pause_gap=pause_gap)
        return segments_to_cues(segs, bundle, layout["max_visual_chars"], layout["max_lines"])

    if ext in MEDIA_EXTS:
        res = transcribe_media(
            input_path,
            engine=engine,
            model=model,
            language=language,
            use_cache=use_cache,
        )
        raw_words = [
            WordToken(text=str(w["text"]), start=float(w["start"]), end=float(w["end"]))
            for w in res.get("words", [])
            if str(w.get("text", "")).strip()
        ]
        if raw_words:
            refined = align_words_to_script(raw_words, script_text, bundle) if script_text else refine_word_timings(raw_words, bundle)
            return chunk_words_to_cues(refined, layout["max_visual_chars"], layout["max_lines"], max_duration=max_dur, pause_gap=pause_gap)
        return segments_to_cues(res.get("segments", []), bundle, layout["max_visual_chars"], layout["max_lines"])

    raise ValueError(f"Unsupported input file type: {input_path}")


def _auto_discover_script(input_path: Path) -> Path | None:
    """Rule 1: Auto-detect a reference script alongside the input media/subtitle file."""
    parent = input_path.parent
    candidates = [
        parent / f"{input_path.stem}.txt",
        parent / "voicestudio_script.txt",
        parent / "script.txt",
    ]
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def _resolve_script_path(input_path: Path, explicit_script: str | None, no_auto_script: bool = False) -> tuple[Path | None, str]:
    if explicit_script:
        p = Path(explicit_script)
        return (p if p.is_file() else None), "explicit"
    if not no_auto_script:
        found = _auto_discover_script(input_path)
        if found:
            return found, "auto_detected"
    return None, "live_asr_no_script"


def _build_single(args: argparse.Namespace, input_path: Path, out_dir: Path) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    video_path = Path(args.video) if getattr(args, "video", None) else (
        input_path if input_path.suffix.lower() in VIDEO_EXTS else None
    )

    width, height, fps = args.width, args.height, 30.0
    if video_path and video_path.is_file():
        info = probe_video(video_path)
        width, height, fps = info["width"], info["height"], info["fps"]

    preset_overrides: dict[str, Any] = {}
    if getattr(args, "font", None):
        preset_overrides["font_name"] = args.font
    if getattr(args, "size", None):
        preset_overrides["size_tier"] = args.size
    if getattr(args, "position", None):
        preset_overrides["position"] = args.position
    if getattr(args, "margin_v", None) is not None:
        preset_overrides["margin_v_ratio"] = args.margin_v
        preset_overrides["_explicit_margin_v"] = args.margin_v
    if getattr(args, "hook_sec", None) is not None:
        preset_overrides["hook_sec"] = args.hook_sec
    if getattr(args, "hook_title", None):
        preset_overrides["hook_title"] = args.hook_title
    if getattr(args, "hook_anim", None):
        preset_overrides["hook_anim"] = args.hook_anim
    if getattr(args, "speaker_label", None):
        preset_overrides["speaker_label"] = args.speaker_label
    if getattr(args, "show_speaker", False):
        preset_overrides["speaker_label"] = "show"
        preset_overrides["show_speaker"] = True

    preset = load_preset(args.preset, overrides=preset_overrides)
    layout = resolve_layout(preset, width=width, height=height)

    inline_words = [w.strip() for w in args.custom_words.split(",") if w.strip()] if args.custom_words else None
    bundle = load_dictionary(
        project_dict_dir=Path(args.project_dict) if args.project_dict else None,
        extra_custom_words=inline_words,
    )

    script_path, script_mode = _resolve_script_path(
        input_path,
        getattr(args, "script", None),
        no_auto_script=bool(getattr(args, "no_auto_script", False)),
    )

    cues = _load_cues_from_input(
        input_path=input_path,
        bundle=bundle,
        layout=layout,
        preset=preset,
        engine=args.engine,
        model=args.model,
        language=args.language,
        script_path=script_path,
        use_cache=not args.no_cache,
    )

    fixes = fix_timing(cues) if not args.no_fix_timing else 0
    ep_json = Path(args.episode_json) if getattr(args, "episode_json", None) else auto_discover_episode_json(input_path)
    if ep_json and ep_json.is_file() and preset.get("speaker_label", "none") != "off":
        assign_speakers_from_episode(cues, ep_json)
    script_text = script_path.read_text(encoding="utf-8") if (script_path and script_path.is_file()) else None
    spell_report = SpellcheckReport()
    for cue in cues:
        cue_words = cue.words
        sub_rep = spellcheck_words(
            cue_words,
            bundle=bundle,
            script_text=script_text,
            auto_fix=not args.no_spellcheck,
        )
        spell_report.changes.extend(sub_rep.changes)
        spell_report.suspect_oov.extend(sub_rep.suspect_oov)
        if sub_rep.changes:
            cue.lines = wrap_tokens_balanced(
                cue_words,
                max_visual_chars=layout["max_visual_chars"],
                max_lines=layout["max_lines"],
            )
    sfx_markers = enrich_cues(
        cues,
        bundle,
        enable_emoji=args.emoji,
        enable_sfx=args.sfx,
        enable_emphasis=not args.no_emphasis,
    )
    qc_report = audit_cues(
        cues,
        max_visual_chars=layout["max_visual_chars"],
        preset=preset,
        aspect_ratio=layout["aspect_ratio"],
    )
    qc_report.fixes_applied = fixes

    stem = input_path.stem
    ass_path = out_dir / f"{stem}.{preset['name']}.ass"
    srt_path = out_dir / f"{stem}.srt"
    json_path = out_dir / f"{stem}.timing.json"

    render_ass(cues, preset, width=width, height=height, out_path=ass_path)
    export_srt(cues, srt_path)
    export_timing_json(cues, json_path, sfx_markers=sfx_markers, qc_report=qc_report, preset_name=preset["name"])

    outputs: dict[str, Any] = {
        "input": str(input_path),
        "preset": preset["name"],
        "resolution": f"{width}x{height}",
        "script_mode": script_mode,
        "script_used": str(script_path) if script_path else None,
        "proofread_required": (script_mode == "live_asr_no_script" and input_path.suffix.lower() in MEDIA_EXTS),
        "cues": len(cues),
        "ass": str(ass_path),
        "srt": str(srt_path),
        "timing_json": str(json_path),
        "spellcheck": spell_report.to_dict(),
        "qc": qc_report.to_dict(),
    }

    if getattr(args, "vtt", False):
        vtt_path = out_dir / f"{stem}.vtt"
        export_vtt(cues, vtt_path)
        outputs["vtt"] = str(vtt_path)

    if getattr(args, "remotion", False):
        rem_path = out_dir / f"{stem}.remotion.captions.json"
        export_remotion_captions(cues, rem_path)
        outputs["remotion_captions"] = str(rem_path)

    if getattr(args, "txt", False):
        txt_path = out_dir / f"{stem}.txt"
        export_txt(cues, txt_path)
        outputs["txt"] = str(txt_path)

    if args.capcut:
        draft_dir = out_dir / f"{stem}_capcut_draft"
        export_capcut_draft(
            cues, draft_dir, preset=preset, width=width, height=height, fps=fps,
            video_path=video_path, sfx_markers=sfx_markers,
        )
        outputs["capcut_draft"] = str(draft_dir)

    if args.preview_sheet:
        sheet_path = out_dir / f"{stem}_contact_sheet.png"
        generate_contact_sheet(cues, sheet_path, video_path=video_path, width=width, height=height)
        outputs["contact_sheet"] = str(sheet_path)

    if args.burn:
        if not video_path or not video_path.is_file():
            raise ValueError("--burn requires a video file (either --input video.mp4 or --video video.mp4)")
        mp4_path = out_dir / f"{stem}.{preset['name']}.mp4"
        burn_subtitles(
            video_path=video_path,
            ass_path=ass_path,
            output_path=mp4_path,
            sfx_markers=sfx_markers if args.sfx else None,
        )
        outputs["mp4"] = str(mp4_path)

    return outputs


def _cmd_build(args: argparse.Namespace) -> int:
    res = _build_single(args, Path(args.input), Path(args.out_dir))
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def _cmd_transcribe(args: argparse.Namespace) -> int:
    media = Path(args.input)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    res = transcribe_media(media, engine=args.engine, model=args.model, language=args.language, use_cache=not args.no_cache)
    out_json = out_dir / f"{media.stem}.timing.json"
    out_json.write_text(json.dumps({"language": res["language"], "timing": res["words"], **res}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"timing_json": str(out_json), "words": len(res.get("words", [])), "engine": res.get("engine")}, ensure_ascii=False, indent=2))
    return 0


def _cmd_qc(args: argparse.Namespace) -> int:
    input_path = Path(args.input)
    preset = load_preset(args.preset)
    layout = resolve_layout(preset, width=args.width, height=args.height)
    bundle = load_dictionary(project_dict_dir=Path(args.project_dict) if args.project_dict else None)
    cues = _load_cues_from_input(input_path, bundle, layout)
    fixes = fix_timing(cues) if args.fix_timing else 0
    report = audit_cues(cues, max_visual_chars=layout["max_visual_chars"], preset=preset, aspect_ratio=layout["aspect_ratio"])
    report.fixes_applied = fixes
    print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    return 0 if report.passed else 2


def _cmd_preview_sheet(args: argparse.Namespace) -> int:
    input_path = Path(args.input)
    video_path = Path(args.video) if args.video else (input_path if input_path.suffix.lower() in VIDEO_EXTS else None)
    width, height = args.width, args.height
    if video_path and video_path.is_file():
        info = probe_video(video_path)
        width, height = info["width"], info["height"]
    preset = load_preset("pop-word")
    layout = resolve_layout(preset, width=width, height=height)
    bundle = load_dictionary(project_dict_dir=Path(args.project_dict) if args.project_dict else None)
    cues = _load_cues_from_input(input_path, bundle, layout, engine=args.engine, model=args.model, language=args.language)
    fix_timing(cues)
    enrich_cues(cues, bundle, enable_emoji=args.emoji, enable_emphasis=True)
    out_png = Path(args.out)
    generate_contact_sheet(cues, out_png, video_path=video_path, sample_time=args.time, width=width, height=height)
    print(json.dumps({"contact_sheet": str(out_png)}, ensure_ascii=False, indent=2))
    return 0


def _cmd_tuner(args: argparse.Namespace) -> int:
    preset = load_preset(args.preset)
    out_html = Path(args.out)
    generate_style_tuner_html(preset, out_html, sample_text=args.text, aspect_ratio=args.aspect)
    print(json.dumps({"tuner_html": str(out_html)}, ensure_ascii=False, indent=2))
    return 0


def _cmd_editor(args: argparse.Namespace) -> int:
    out_html = Path(args.out)
    generate_transcript_editor_html(
        Path(args.timing_json),
        out_html,
        video_path=Path(args.video) if args.video else None,
        preset_name=args.preset,
    )
    print(json.dumps({"editor_html": str(out_html)}, ensure_ascii=False, indent=2))
    return 0


def _cmd_batch(args: argparse.Namespace) -> int:
    in_dir = Path(args.input_dir)
    out_root = Path(args.out_dir)
    exts = {e.strip().lower() for e in args.extensions.split(",") if e.strip()}
    files = sorted(p for p in in_dir.iterdir() if p.is_file() and p.suffix.lower() in exts)
    results = []
    for f in files:
        sub_out = out_root / f.stem
        results.append(_build_single(args, f, sub_out))
    print(json.dumps({"processed": len(results), "results": results}, ensure_ascii=False, indent=2))
    return 0


def _cmd_proofread(args: argparse.Namespace) -> int:
    input_path = Path(args.input)
    preset = load_preset(args.preset)
    layout = resolve_layout(preset, width=args.width, height=args.height)
    inline_words = [w.strip() for w in args.custom_words.split(",") if w.strip()] if args.custom_words else None
    bundle = load_dictionary(
        project_dict_dir=Path(args.project_dict) if args.project_dict else None,
        extra_custom_words=inline_words,
    )
    cues = _load_cues_from_input(
        input_path,
        bundle,
        layout,
        preset=preset,
        engine=args.engine,
        model=args.model,
        language=args.language,
        script_path=Path(args.script) if args.script else None,
    )
    script_text = Path(args.script).read_text(encoding="utf-8") if (args.script and Path(args.script).is_file()) else None
    report = spellcheck_words([w for c in cues for w in c.words], bundle, script_text=script_text, auto_fix=True)
    print(json.dumps({
        "cues": [{"index": c.index, "start": round(c.start, 2), "end": round(c.end, 2), "text": c.text} for c in cues],
        "spellcheck": report.to_dict(),
    }, ensure_ascii=False, indent=2))
    return 0


def _cmd_presets(_: argparse.Namespace) -> int:
    print(json.dumps(list_presets(), ensure_ascii=False, indent=2))
    return 0


def _add_common_build_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--preset", default="pop-word", help="Built-in preset name or path to custom preset JSON")
    p.add_argument("--video", default=None, help="Optional video file to probe/burn when input is SRT/JSON")
    p.add_argument("--script", default=None, help="Optional exact Thai script .txt for script-guided alignment")
    p.add_argument("--episode-json", default=None, help="Optional bstudio episode.json for automatic per-character speaker coloring")
    p.add_argument("--speaker-label", default="none", choices=["none", "show", "off"], help="Character mode: none (ขึ้นแค่ซับแยกสี 1 คน 1 สี), show (ขึ้นชื่อตัวละคร+แยกสี), off (ใช้สีเดียวตามพรีเซ็ต)")
    p.add_argument("--show-speaker", action="store_true", help="Alias for --speaker-label show")
    p.add_argument("--no-auto-script", action="store_true", help="Disable Rule 1 auto-detection of nearby script.txt / voicestudio_script.txt")
    p.add_argument("--engine", default="auto", choices=["auto", "openthai", "bdub", "faster-whisper", "openai"])
    p.add_argument("--model", default="auto", help="Whisper model name or 'auto'")
    p.add_argument("--language", default="th")
    p.add_argument("--project-dict", default=None, help="Directory with project custom_words.txt / replacements.json")
    p.add_argument("--custom-words", default="", help="Comma-separated extra custom Thai words")
    p.add_argument("--font", default=None, help="Override font name (Anuphan, Kanit, Chakra Petch, Sarabun)")
    p.add_argument("--size", default="normal", choices=["normal", "large", "xlarge"], help="Font size tier: normal (ปกติ), large (ใหญ่), xlarge (พิเศษ)")
    p.add_argument("--position", default="lower-safe", choices=["lower-safe", "center", "upper-mid", "top", "bottom"], help="Social-safe subtitle position (default: lower-safe above TikTok/Reels UI)")
    p.add_argument("--margin-v", type=float, default=None, help="Fine-tune vertical margin ratio (e.g. 0.30)")
    p.add_argument("--hook-sec", type=float, default=None, help="Viral Hook intro duration in seconds (e.g. 3.0)")
    p.add_argument("--hook-title", default=None, help="Optional top Hook title banner for the first --hook-sec seconds")
    p.add_argument("--hook-anim", default="pop-in", choices=["pop-in", "zoom", "drop", "glow", "scale-punch", "bounce"], help="Animation style for --hook-title")
    p.add_argument("--width", type=int, default=1080)
    p.add_argument("--height", type=int, default=1920)
    p.add_argument("--emoji", action="store_true", help="Enable Auto-Emoji rules")
    p.add_argument("--sfx", action="store_true", help="Enable SFX cue markers & subtle FFmpeg SFX mix")
    p.add_argument("--no-emphasis", action="store_true", help="Disable automatic keyword/number emphasis")
    p.add_argument("--no-spellcheck", action="store_true", help="Disable pre-render Thai spellcheck & script-vocab auto-fix")
    p.add_argument("--no-fix-timing", action="store_true", help="Disable automatic QC timing repair")
    p.add_argument("--no-cache", action="store_true", help="Bypass transcript cache")
    p.add_argument("--burn", action="store_true", help="Render burned-in MP4 with FFmpeg")
    p.add_argument("--capcut", action="store_true", help="Export CapCut Desktop Draft folder")
    p.add_argument("--vtt", action="store_true", help="Export WebVTT (.vtt) subtitle file")
    p.add_argument("--remotion", action="store_true", help="Export @remotion/captions compatible JSON")
    p.add_argument("--txt", action="store_true", help="Export plain-text transcript (.txt)")
    p.add_argument("--preview-sheet", action="store_true", help="Also generate PNG Visual Style Contact Sheet")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="thaicue", description="Thai subtitle & kinetic captions engine")
    sub = parser.add_subparsers(dest="command", required=True)

    p_build = sub.add_parser("build", help="Generate ASS/SRT/JSON + optional MP4, CapCut Draft, and Contact Sheet")
    p_build.add_argument("input", help="Input video, audio, SRT, VTT, or .timing.json")
    p_build.add_argument("-o", "--out-dir", default="thaicue_out", help="Output directory")
    _add_common_build_args(p_build)
    p_build.set_defaults(func=_cmd_build)

    p_tr = sub.add_parser("transcribe", help="Transcribe media using bdub / faster-whisper / OpenAI with cache")
    p_tr.add_argument("input", help="Audio or video file")
    p_tr.add_argument("-o", "--out-dir", default="thaicue_out")
    p_tr.add_argument("--engine", default="auto", choices=["auto", "openthai", "bdub", "faster-whisper", "openai"])
    p_tr.add_argument("--model", default="auto")
    p_tr.add_argument("--language", default="th")
    p_tr.add_argument("--no-cache", action="store_true")
    p_tr.set_defaults(func=_cmd_transcribe)

    p_qc = sub.add_parser("qc", help="Audit Thai subtitle CPS, overlaps, and safe area")
    p_qc.add_argument("input")
    p_qc.add_argument("--preset", default="pop-word")
    p_qc.add_argument("--project-dict", default=None)
    p_qc.add_argument("--width", type=int, default=1080)
    p_qc.add_argument("--height", type=int, default=1920)
    p_qc.add_argument("--fix-timing", action="store_true")
    p_qc.set_defaults(func=_cmd_qc)

    p_sheet = sub.add_parser("preview-sheet", help="Render Visual Style Contact Sheet PNG across all presets")
    p_sheet.add_argument("input")
    p_sheet.add_argument("-o", "--out", default="thaicue_contact_sheet.png")
    p_sheet.add_argument("--video", default=None)
    p_sheet.add_argument("--time", type=float, default=None, help="Sample timestamp in seconds")
    p_sheet.add_argument("--project-dict", default=None)
    p_sheet.add_argument("--engine", default="auto", choices=["auto", "openthai", "bdub", "faster-whisper", "openai"])
    p_sheet.add_argument("--model", default="auto")
    p_sheet.add_argument("--language", default="th")
    p_sheet.add_argument("--width", type=int, default=1080)
    p_sheet.add_argument("--height", type=int, default=1920)
    p_sheet.add_argument("--emoji", action="store_true")
    p_sheet.set_defaults(func=_cmd_preview_sheet)

    p_tuner = sub.add_parser("tuner", help="Generate interactive Live Safe-Area & Style Tuner HTML")
    p_tuner.add_argument("--preset", default="pop-word")
    p_tuner.add_argument("--aspect", default="9:16", choices=["9:16", "16:9"])
    p_tuner.add_argument("--text", default="สวัสดีครับ วันนี้มาลองใช้ซับเด้งภาษาไทยกัน 990 บาท")
    p_tuner.add_argument("-o", "--out", default="thaicue_tuner.html")
    p_tuner.set_defaults(func=_cmd_tuner)

    p_ed = sub.add_parser("editor", help="Generate Mini Capite interactive HTML transcript & emphasis editor")
    p_ed.add_argument("timing_json", help="Path to .timing.json generated by thaicue")
    p_ed.add_argument("--video", default=None, help="Optional video path for generated render command")
    p_ed.add_argument("--preset", default="pop-word")
    p_ed.add_argument("-o", "--out", default="thaicue_editor.html")
    p_ed.set_defaults(func=_cmd_editor)

    p_batch = sub.add_parser("batch", help="Batch process a folder of videos/SRTs/JSONs")
    p_batch.add_argument("input_dir", help="Folder containing input files")
    p_batch.add_argument("-o", "--out-dir", default="thaicue_batch_out")
    p_batch.add_argument("--extensions", default=".mp4,.mov,.srt,.json")
    _add_common_build_args(p_batch)
    p_batch.set_defaults(func=_cmd_batch)

    p_pr = sub.add_parser("proofread", help="Check & auto-fix Thai spelling against script & Thai dictionary before rendering")
    p_pr.add_argument("input")
    p_pr.add_argument("--script", default=None)
    p_pr.add_argument("--preset", default="pop-word")
    p_pr.add_argument("--engine", default="auto", choices=["auto", "openthai", "bdub", "faster-whisper", "openai"])
    p_pr.add_argument("--model", default="auto")
    p_pr.add_argument("--language", default="th")
    p_pr.add_argument("--project-dict", default=None)
    p_pr.add_argument("--custom-words", default="")
    p_pr.add_argument("--width", type=int, default=1080)
    p_pr.add_argument("--height", type=int, default=1920)
    p_pr.set_defaults(func=_cmd_proofread)

    p_pre = sub.add_parser("presets", help="List available built-in subtitle presets")
    p_pre.set_defaults(func=_cmd_presets)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
