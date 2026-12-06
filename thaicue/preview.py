"""Visual Style Contact Sheet (PNG grid) and interactive Live Safe-Area & Style Tuner (HTML)."""

from __future__ import annotations

import json
import math
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from thaicue import FONTS_DIR
from thaicue.ass_renderer import render_ass
from thaicue.ffmpeg_runner import escape_ffmpeg_filter_path, probe_video
from thaicue.models import CueEvent
from thaicue.presets import list_presets, load_preset


def generate_contact_sheet(
    cues: list[CueEvent],
    out_png: Path,
    video_path: Path | None = None,
    preset_names: list[str] | None = None,
    sample_time: float | None = None,
    width: int = 1080,
    height: int = 1920,
) -> Path:
    """Render every preset onto a real video frame (or dark canvas) and stitch into a PNG contact sheet."""
    if video_path and video_path.is_file():
        info = probe_video(video_path)
        width, height = info["width"], info["height"]

    names = preset_names or [p["name"] for p in list_presets()]
    if not cues:
        raise ValueError("Cannot generate contact sheet without at least one cue.")

    # Pick a sample time right in the middle of the first (or selected) cue
    if sample_time is None:
        target_cue = cues[min(len(cues) - 1, 0)]
        sample_time = round((target_cue.start + target_cue.end) / 2.0, 3)

    out_png.parent.mkdir(parents=True, exist_ok=True)
    tile_images: list[tuple[str, Image.Image]] = []

    with tempfile.TemporaryDirectory(prefix="thaicue_sheet_") as tmp:
        tmp_dir = Path(tmp)
        base_frame = tmp_dir / "base.png"

        if video_path and video_path.is_file():
            proc = subprocess.run(
                [
                    "ffmpeg", "-v", "error", "-y",
                    "-ss", str(sample_time),
                    "-i", str(video_path),
                    "-frames:v", "1",
                    str(base_frame),
                ],
                capture_output=True, text=True, check=False,
            )
            if proc.returncode != 0 or not base_frame.is_file():
                _create_studio_canvas(base_frame, width, height)
        else:
            _create_studio_canvas(base_frame, width, height)

        fonts_esc = escape_ffmpeg_filter_path(FONTS_DIR)
        for name in names:
            preset = load_preset(name)
            ass_file = tmp_dir / f"{name}.ass"
            tile_png = tmp_dir / f"{name}.png"
            render_ass(cues, preset, width=width, height=height, out_path=ass_file)

            ass_esc = escape_ffmpeg_filter_path(ass_file)
            # Render a single frame at sample_time via setpts so libass draws the exact active word state fast
            cmd = [
                "ffmpeg", "-v", "error", "-y",
                "-i", str(base_frame),
                "-vf", f"setpts=PTS+{sample_time:.3f}/TB,ass='{ass_esc}':fontsdir='{fonts_esc}'",
                "-frames:v", "1",
                str(tile_png),
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=60)
            if proc.returncode == 0 and tile_png.is_file():
                with Image.open(tile_png) as im:
                    tile_images.append((name, im.convert("RGB").copy()))

    if not tile_images:
        raise RuntimeError("Failed to render any preset tiles for contact sheet.")

    cols = min(3, len(tile_images))
    rows = math.ceil(len(tile_images) / cols)
    tile_w = 360 if height >= width else 480
    tile_h = int(round(tile_w * (height / width)))
    label_h = 44
    pad = 20

    sheet_w = cols * tile_w + (cols + 1) * pad
    sheet_h = rows * (tile_h + label_h) + (rows + 1) * pad
    sheet = Image.new("RGB", (sheet_w, sheet_h), (18, 20, 26))
    draw = ImageDraw.Draw(sheet)

    font_path = FONTS_DIR / "Anuphan.ttf"
    try:
        label_font = ImageFont.truetype(str(font_path), 22) if font_path.is_file() else ImageFont.load_default()
    except Exception:
        label_font = ImageFont.load_default()

    for idx, (name, im) in enumerate(tile_images):
        r, c = divmod(idx, cols)
        x = pad + c * (tile_w + pad)
        y = pad + r * (tile_h + label_h + pad)
        resized = im.resize((tile_w, tile_h), Image.Resampling.LANCZOS)
        sheet.paste(resized, (x, y))
        draw.rectangle([x, y + tile_h, x + tile_w, y + tile_h + label_h], fill=(30, 34, 44))
        draw.text((x + 12, y + tile_h + 10), f"{idx + 1}. {name}", fill=(248, 250, 252), font=label_font)

    sheet.save(out_png)
    return out_png


def _create_studio_canvas(path: Path, width: int, height: int) -> None:
    im = Image.new("RGB", (width, height), (28, 33, 44))
    draw = ImageDraw.Draw(im)
    # Subtle grid lines for alignment reference
    for gx in range(0, width, max(60, width // 9)):
        draw.line([(gx, 0), (gx, height)], fill=(38, 44, 58), width=1)
    for gy in range(0, height, max(60, height // 16)):
        draw.line([(0, gy), (width, gy)], fill=(38, 44, 58), width=1)
    im.save(path)


def generate_style_tuner_html(
    preset: dict[str, Any],
    out_html: Path,
    sample_text: str = "สวัสดีครับ วันนี้มาลองใช้ซับเด้งภาษาไทยกัน 990 บาท",
    aspect_ratio: str = "9:16",
) -> Path:
    """Generate a standalone interactive HTML Safe-Area & Style Tuner that exports Preset JSON."""
    out_html.parent.mkdir(parents=True, exist_ok=True)
    preset_json = json.dumps(preset, ensure_ascii=False, indent=2)
    is_vertical = aspect_ratio == "9:16"
    stage_w, stage_h = (360, 640) if is_vertical else (640, 360)

    html = f"""<!DOCTYPE html>
<html lang="th">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>thaicue — Live Safe-Area & Style Tuner</title>
<style>
  :root {{ --bg: #0f172a; --panel: #1e293b; --border: #334155; --text: #f8fafc; --muted: #94a3b8; --accent: #facc15; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: 'Anuphan', 'Tahoma', system-ui, sans-serif; background: var(--bg); color: var(--text); display: grid; grid-template-columns: 380px 1fr; min-height: 100vh; }}
  aside {{ background: var(--panel); border-right: 1px solid var(--border); padding: 20px; overflow-y: auto; }}
  h1 {{ font-size: 18px; margin: 0 0 4px; }}
  p.sub {{ font-size: 12px; color: var(--muted); margin: 0 0 18px; }}
  .field {{ margin-bottom: 14px; }}
  label {{ display: flex; justify-content: space-between; font-size: 13px; color: #cbd5e1; margin-bottom: 6px; }}
  input[type="range"], input[type="text"], textarea {{ width: 100%; }}
  input[type="text"], textarea {{ background: #0f172a; border: 1px solid var(--border); color: var(--text); border-radius: 6px; padding: 8px; font-family: inherit; }}
  .colors {{ display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 8px; }}
  .color-box {{ background: #0f172a; border: 1px solid var(--border); border-radius: 6px; padding: 6px; text-align: center; font-size: 11px; }}
  .color-box input {{ width: 100%; height: 28px; border: 0; background: none; cursor: pointer; }}
  button {{ width: 100%; padding: 10px 14px; border: 0; border-radius: 8px; background: var(--accent); color: #0f172a; font-weight: 700; cursor: pointer; margin-top: 8px; }}
  button.sec {{ background: #334155; color: var(--text); }}
  main {{ display: flex; align-items: center; justify-content: center; padding: 24px; }}
  .stage {{ position: relative; width: {stage_w}px; height: {stage_h}px; background: #1e2433; border: 1px solid var(--border); border-radius: 14px; overflow: hidden; box-shadow: 0 20px 50px rgba(0,0,0,0.45); }}
  .safe-top, .safe-bottom, .safe-right {{ position: absolute; pointer-events: none; background: rgba(239,68,68,0.16); border: 1px dashed rgba(248,113,113,0.7); font-size: 10px; color: #fca5a5; display: flex; align-items: center; justify-content: center; }}
  .safe-top {{ top: 0; left: 0; right: 0; height: 11%; }}
  .safe-bottom {{ bottom: 0; left: 0; right: 0; height: 18%; }}
  .safe-right {{ right: 0; top: 32%; bottom: 20%; width: 14%; writing-mode: vertical-rl; }}
  .hidden {{ display: none !important; }}
  .caption-wrap {{ position: absolute; left: 6%; right: 6%; text-align: center; line-height: 1.3; font-weight: 700; transition: bottom 0.08s; }}
  .word {{ display: inline-block; padding: 0 2px; transition: transform 0.12s; }}
  .word.active {{ transform: scale(var(--pop, 1.15)); }}
  pre {{ background: #0b1120; border: 1px solid var(--border); border-radius: 6px; padding: 10px; font-size: 11px; max-height: 180px; overflow: auto; color: #93c5fd; }}
</style>
</head>
<body>
<aside>
  <h1>thaicue Style Tuner</h1>
  <p class="sub">ปรับตำแหน่ง Safe Area, ฟอนต์, สี แล้วคัดลอก Preset JSON ไปใช้เรนเดอร์จริง</p>
  <div class="field">
    <label>ข้อความตัวอย่าง</label>
    <input type="text" id="sampleText" value="{sample_text}" />
  </div>
  <div class="field">
    <label>ขนาดฟอนต์ <span id="vFont"></span></label>
    <input type="range" id="fontSize" min="32" max="110" step="2" />
  </div>
  <div class="field">
    <label>ระยะห่างขอบล่าง (margin_v_ratio) <span id="vMargin"></span></label>
    <input type="range" id="marginV" min="0.06" max="0.45" step="0.01" />
  </div>
  <div class="field">
    <label>ความหนาขอบ (outline_width) <span id="vOutline"></span></label>
    <input type="range" id="outlineW" min="0" max="12" step="0.5" />
  </div>
  <div class="field">
    <label>แรงเด้งคำ (pop_scale %) <span id="vPop"></span></label>
    <input type="range" id="popScale" min="100" max="140" step="2" />
  </div>
  <div class="field colors">
    <div class="color-box">สีหลัก<input type="color" id="cPrimary" /></div>
    <div class="color-box">สีคำเด้ง<input type="color" id="cActive" /></div>
    <div class="color-box">สีขอบ<input type="color" id="cOutline" /></div>
  </div>
  <div class="field">
    <label><input type="checkbox" id="toggleSafe" checked /> แสดงกรอบ Safe Area (TikTok / Reels / Shorts)</label>
  </div>
  <button id="copyBtn">Copy Preset JSON</button>
  <button class="sec" id="playBtn">เล่นจำลองซับเด้ง</button>
  <pre id="jsonOut"></pre>
</aside>
<main>
  <div class="stage" id="stage">
    <div class="safe-top safe">TOP SAFE ZONE</div>
    <div class="safe-right safe">UI ICONS</div>
    <div class="safe-bottom safe">BOTTOM UI / CAPTION SAFE ZONE</div>
    <div class="caption-wrap" id="caption"></div>
  </div>
</main>
<script>
const preset = {preset_json};
const isVert = {str(is_vertical).lower()};
const scaleRatio = {stage_w} / 1080;
let activeIdx = 2;
let timer = null;

const el = id => document.getElementById(id);
el('fontSize').value = isVert ? (preset.font_size_vertical || 72) : (preset.font_size_horizontal || 54);
el('marginV').value = preset.margin_v_ratio || 0.22;
el('outlineW').value = preset.outline_width || 5;
el('popScale').value = preset.pop_scale || 118;
el('cPrimary').value = preset.primary_color || '#FFFFFF';
el('cActive').value = preset.active_color || '#FFE600';
el('cOutline').value = preset.outline_color || '#000000';

function sync() {{
  const fs = Number(el('fontSize').value);
  const mv = Number(el('marginV').value);
  const ow = Number(el('outlineW').value);
  const ps = Number(el('popScale').value);
  if (isVert) preset.font_size_vertical = fs; else preset.font_size_horizontal = fs;
  preset.margin_v_ratio = mv;
  preset.outline_width = ow;
  preset.pop_scale = ps;
  preset.primary_color = el('cPrimary').value.toUpperCase();
  preset.active_color = el('cActive').value.toUpperCase();
  preset.outline_color = el('cOutline').value.toUpperCase();

  el('vFont').textContent = fs + 'px';
  el('vMargin').textContent = Math.round(mv * 100) + '%';
  el('vOutline').textContent = ow + 'px';
  el('vPop').textContent = ps + '%';

  const cap = el('caption');
  cap.style.bottom = (mv * 100) + '%';
  cap.style.fontSize = Math.max(14, Math.round(fs * scaleRatio)) + 'px';
  cap.style.color = preset.primary_color;
  cap.style.setProperty('--pop', (ps / 100).toFixed(2));
  const sw = Math.max(1, ow * scaleRatio * 1.4).toFixed(1);
  cap.style.webkitTextStroke = sw + 'px ' + preset.outline_color;
  cap.style.paintOrder = 'stroke fill';
  cap.style.textShadow = '0 2px 6px rgba(0,0,0,0.85)';

  const words = el('sampleText').value.trim().split(/\\s+/);
  cap.innerHTML = words.map((w, i) => `<span class="word ${{i === (activeIdx % words.length) ? 'active' : ''}}" style="color:${{i === (activeIdx % words.length) ? preset.active_color : preset.primary_color}}">${{w}}</span>`).join(' ');
  el('jsonOut').textContent = JSON.stringify(preset, null, 2);
}}

['sampleText','fontSize','marginV','outlineW','popScale','cPrimary','cActive','cOutline'].forEach(id => el(id).addEventListener('input', sync));
el('toggleSafe').addEventListener('change', e => {{
  document.querySelectorAll('.safe').forEach(n => n.classList.toggle('hidden', !e.target.checked));
}});
el('copyBtn').addEventListener('click', () => {{
  navigator.clipboard.writeText(JSON.stringify(preset, null, 2));
  el('copyBtn').textContent = 'Copied JSON!';
  setTimeout(() => el('copyBtn').textContent = 'Copy Preset JSON', 1500);
}});
el('playBtn').addEventListener('click', () => {{
  if (timer) {{ clearInterval(timer); timer = null; el('playBtn').textContent = 'เล่นจำลองซับเด้ง'; return; }}
  el('playBtn').textContent = 'หยุดจำลอง';
  timer = setInterval(() => {{ activeIdx++; sync(); }}, 420);
}});
sync();
</script>
</body>
</html>
"""
    out_html.write_text(html, encoding="utf-8")
    return out_html
