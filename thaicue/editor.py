"""Mini Capite Studio — Interactive local HTML transcript proofreader & keyword emphasis editor."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from thaicue import PACKAGE_ROOT


def generate_transcript_editor_html(
    timing_json_path: Path,
    out_html: Path,
    video_path: Path | None = None,
    preset_name: str = "pop-word",
) -> Path:
    """Generate a standalone HTML transcript editor for proofreading & toggling word emphasis."""
    data: dict[str, Any] = json.loads(timing_json_path.read_text(encoding="utf-8"))
    out_html.parent.mkdir(parents=True, exist_ok=True)
    payload_json = json.dumps(data, ensure_ascii=False)
    cli_path = str((PACKAGE_ROOT / "scripts" / "thaicue.py").resolve())
    vid_arg = f' --video "{video_path.resolve()}"' if video_path else ' --video "clip.mp4"'
    out_name = f"{timing_json_path.stem}.edited.json"

    html = f"""<!DOCTYPE html>
<html lang="th">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>thaicue — Mini Transcript & Emphasis Editor</title>
<style>
  :root {{ --bg:#0b1120; --panel:#111827; --border:#1f2937; --text:#f8fafc; --muted:#94a3b8; --accent:#facc15; --emph:#ef4444; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; padding:24px; background:var(--bg); color:var(--text); font-family:'Anuphan','Kanit','Tahoma',sans-serif; }}
  .wrap {{ max-width:1050px; margin:0 auto; }}
  header {{ display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:12px; border-bottom:1px solid var(--border); padding-bottom:16px; margin-bottom:20px; }}
  h1 {{ margin:0; font-size:21px; }}
  .sub {{ color:var(--muted); font-size:13px; margin-top:4px; }}
  .actions {{ display:flex; gap:8px; flex-wrap:wrap; }}
  button {{ border:0; border-radius:8px; padding:9px 14px; font-weight:700; cursor:pointer; font-family:inherit; background:var(--accent); color:#0b1120; }}
  button.sec {{ background:#1e293b; color:var(--text); border:1px solid #334155; }}
  .cue {{ background:var(--panel); border:1px solid var(--border); border-radius:12px; padding:14px; margin-bottom:12px; }}
  .cue-head {{ display:flex; justify-content:space-between; align-items:center; font-size:12px; color:var(--muted); margin-bottom:10px; }}
  .words {{ display:flex; flex-wrap:wrap; gap:8px; }}
  .chip {{ display:inline-flex; align-items:center; gap:6px; background:#020617; border:1px solid #334155; border-radius:8px; padding:6px 8px; }}
  .chip.emph {{ border-color:var(--emph); background:rgba(239,68,68,0.16); }}
  .chip input {{ background:transparent; border:0; color:var(--text); font-family:inherit; font-size:15px; font-weight:600; width:auto; min-width:36px; outline:none; }}
  .chip .t {{ font-size:10px; color:var(--muted); }}
  .star {{ background:transparent; color:#64748b; padding:2px 4px; font-size:14px; }}
  .chip.emph .star {{ color:#facc15; }}
  pre {{ background:#020617; border:1px solid var(--border); border-radius:8px; padding:10px; font-size:12px; color:#93c5fd; white-space:pre-wrap; word-break:break-all; }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>thaicue — Mini Transcript &amp; Emphasis Editor</h1>
      <div class="sub">คลิกแก้คำผิดได้ทันที • กด ★ เพื่อเน้นสีคำสำคัญ (Emphasis) • เสร็จแล้วกดดาวน์โหลด JSON ไปเรนเดอร์ MP4</div>
    </div>
    <div class="actions">
      <button id="dlBtn">Download {out_name}</button>
      <button class="sec" id="copyCmdBtn">Copy คำสั่ง Render MP4</button>
    </div>
  </header>

  <pre id="cmdBox"></pre>
  <div id="list"></div>
</div>
<script>
const DATA = {payload_json};
const CLI = String.raw`{cli_path}`;
const OUT_NAME = {json.dumps(out_name)};
const CMD = `python "${{CLI}}" build "${{OUT_NAME}}"{vid_arg} --preset {preset_name} --size large --position lower-safe --burn -o out_edited`;
document.getElementById('cmdBox').textContent = CMD;

function render() {{
  const root = document.getElementById('list');
  root.innerHTML = '';
  const cues = DATA.cues || [];
  cues.forEach((cue, cIdx) => {{
    const card = document.createElement('div');
    card.className = 'cue';
    card.innerHTML = `<div class="cue-head"><span>#${{cue.index || cIdx + 1}} • ${{cue.start.toFixed(2)}}s – ${{cue.end.toFixed(2)}}s</span><span>${{cue.speaker ? 'Speaker: ' + cue.speaker : ''}}</span></div>`;
    const box = document.createElement('div');
    box.className = 'words';
    (cue.lines || []).forEach(line => {{
      line.forEach(w => {{
        const chip = document.createElement('span');
        chip.className = 'chip' + (w.emphasized ? ' emph' : '');
        const inp = document.createElement('input');
        inp.value = w.text;
        inp.size = Math.max(2, w.text.length + 1);
        inp.addEventListener('input', e => {{
          w.text = e.target.value;
          inp.size = Math.max(2, w.text.length + 1);
        }});
        const star = document.createElement('button');
        star.className = 'star';
        star.title = 'สลับเน้นคำสำคัญ (Emphasis)';
        star.textContent = '★';
        star.addEventListener('click', () => {{
          w.emphasized = !w.emphasized;
          chip.classList.toggle('emph', !!w.emphasized);
        }});
        const ts = document.createElement('span');
        ts.className = 't';
        ts.textContent = w.start.toFixed(2);
        chip.append(inp, star, ts);
        box.append(chip);
      }});
    }});
    card.append(box);
    root.append(card);
  }});
}}

function syncFlatTiming() {{
  const flat = [];
  (DATA.cues || []).forEach(c => {{
    const lineTexts = [];
    (c.lines || []).forEach(ln => {{
      lineTexts.push(ln.map(w => w.text).join(''));
      ln.forEach(w => flat.push({{ text: w.text, start: w.start, end: w.end, ...(w.emphasized ? {{ emphasized: true }} : {{}}), ...(w.speaker ? {{ speaker: w.speaker }} : {{}}) }}));
    }});
    c.text = lineTexts.join('\\n');
  }});
  DATA.timing = flat;
}}

document.getElementById('dlBtn').addEventListener('click', () => {{
  syncFlatTiming();
  const blob = new Blob([JSON.stringify(DATA, null, 2)], {{ type: 'application/json' }});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = OUT_NAME;
  a.click();
}});

document.getElementById('copyCmdBtn').addEventListener('click', () => {{
  navigator.clipboard.writeText(CMD);
  const b = document.getElementById('copyCmdBtn');
  b.textContent = 'Copied!';
  setTimeout(() => b.textContent = 'Copy คำสั่ง Render MP4', 1200);
}});

render();
</script>
</body>
</html>
"""
    out_html.write_text(html, encoding="utf-8")
    return out_html
