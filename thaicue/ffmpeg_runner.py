"""FFprobe inspection, FFmpeg ASS burn-in with bundled Thai fonts, and procedural SFX mixing."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from thaicue import FONTS_DIR, SFX_DIR


def escape_ffmpeg_filter_path(path: Path) -> str:
    """Escape a Windows or POSIX path for FFmpeg filter options (ass='...':fontsdir='...')."""
    s = str(path.resolve()).replace("\\", "/")
    s = s.replace(":", "\\:")
    s = s.replace("'", "\\'")
    return s


def probe_video(video_path: Path) -> dict[str, Any]:
    """Read video resolution, duration, fps, and audio stream presence via ffprobe."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_streams",
        "-show_format",
        "-of",
        "json",
        str(video_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed on {video_path}: {proc.stderr}")

    data = json.loads(proc.stdout)
    width, height, fps = 1080, 1920, 30.0
    has_audio = False

    for stream in data.get("streams", []):
        ctype = stream.get("codec_type")
        if ctype == "video":
            width = int(stream.get("width", width))
            height = int(stream.get("height", height))
            rfr = stream.get("r_frame_rate", "30/1")
            if "/" in rfr:
                num, den = rfr.split("/", 1)
                if float(den) > 0:
                    fps = round(float(num) / float(den), 3)
        elif ctype == "audio":
            has_audio = True

    duration = float(data.get("format", {}).get("duration", 0.0) or 0.0)
    return {
        "width": width,
        "height": height,
        "fps": fps,
        "duration": duration,
        "has_audio": has_audio,
    }


def burn_subtitles(
    video_path: Path,
    ass_path: Path,
    output_path: Path,
    fonts_dir: Path | None = FONTS_DIR,
    crf: int = 18,
    encode_preset: str = "veryfast",
    sfx_markers: list[dict[str, Any]] | None = None,
) -> Path:
    """Burn ASS subtitles into MP4 with FFmpeg, optionally mixing subtle procedural SFX cues."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    ass_esc = escape_ffmpeg_filter_path(ass_path)
    vf = f"ass='{ass_esc}'"
    if fonts_dir and fonts_dir.is_dir():
        vf += f":fontsdir='{escape_ffmpeg_filter_path(fonts_dir)}'"

    # Optional subtle procedural SFX mix (pop/ding/whoosh/alert) when sfx_markers are present
    if sfx_markers:
        info = probe_video(video_path)
        if info["has_audio"]:
            return _burn_with_sfx(video_path, vf, output_path, sfx_markers, crf, encode_preset)

    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-y",
        "-i",
        str(video_path),
        "-vf",
        vf,
        "-c:v",
        "libx264",
        "-crf",
        str(crf),
        "-preset",
        encode_preset,
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "copy",
        "-movflags",
        "+faststart",
        str(output_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg burn-in failed: {proc.stderr}")
    return output_path


def _burn_with_sfx(
    video_path: Path,
    vf: str,
    output_path: Path,
    sfx_markers: list[dict[str, Any]],
    crf: int,
    encode_preset: str,
) -> Path:
    """Mix realistic WAV SFX assets from thaicue/sfx/ at marker timestamps with original audio."""
    capped = sfx_markers[:20]
    inputs: list[str] = ["-i", str(video_path)]
    filter_parts: list[str] = []
    mix_inputs = ["[0:a]"]
    freq_map = {"pop": 520, "ding": 1040, "whoosh": 320, "alert": 760}

    for idx, marker in enumerate(capped):
        ms = max(0, int(round(float(marker["time"]) * 1000)))
        sfx_name = str(marker.get("sfx", "pop"))
        wav_file = SFX_DIR / f"{sfx_name}.wav"
        lbl = f"[sfx{idx}]"
        if wav_file.is_file():
            in_idx = len(inputs) // 2
            inputs.extend(["-i", str(wav_file)])
            filter_parts.append(
                f"[{in_idx}:a]aformat=sample_rates=44100:channel_layouts=stereo,"
                f"volume=0.35,adelay={ms}|{ms}{lbl}"
            )
        else:
            freq = freq_map.get(sfx_name, 520)
            filter_parts.append(
                f"sine=frequency={freq}:duration=0.075,"
                f"afade=t=in:st=0:d=0.01,afade=t=out:st=0.03:d=0.045,"
                f"volume=0.14,adelay={ms}|{ms}{lbl}"
            )
        mix_inputs.append(lbl)

    filter_parts.append(f"{''.join(mix_inputs)}amix=inputs={len(mix_inputs)}:duration=first:normalize=0[aout]")
    filter_parts.append(f"[0:v:0]{vf}[vout]")
    filter_complex = ";".join(filter_parts)

    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-y",
        *inputs,
        "-filter_complex",
        filter_complex,
        "-map",
        "[vout]",
        "-map",
        "[aout]",
        "-c:v",
        "libx264",
        "-crf",
        str(crf),
        "-preset",
        encode_preset,
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        str(output_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg SFX burn-in failed: {proc.stderr}")
    return output_path
