---
name: thaicue
description: Thai subtitle and kinetic captions engine with accurate PyThaiNLP word segmentation, 3-layer Thai custom dictionaries, balanced no-orphan line wrapping, dual transcription (faster-whisper/OpenAI + D:\Vproject\bdub), 6+ bouncing/pop-up presets, FFmpeg+ASS burn-in, CapCut Draft export, Thai QC auditor, Visual Style Contact Sheet, and Live Safe-Area Style Tuner. Activate whenever the user asks to create Thai subtitles, ซับไทย, ซับเด้ง, karaoke captions, Thai word-wrapped SRT/ASS, CapCut subtitle drafts, or subtitle QC.
---

# `thaicue` — Thai Subtitle & Kinetic Captions Engine

Use this skill whenever the user wants to generate, style, wrap, QC, burn, or export Thai subtitles (`ซับไทย` / `ซับเด้ง`).

## กฎเหล็ก 2 ข้อ (Mandatory Rules — ห้ามข้ามเด็ดขาด)

1. **กฎข้อ 1 — เช็กสคริปต์ก่อนเสมอ (Script-First Rule):**
   - ก่อนทำซับทุกครั้ง ต้องตรวจหาไฟล์สคริปต์ในโฟลเดอร์คลิปหรือโฟลเดอร์โปรเจกต์ก่อนเสมอ (เช่น `voicestudio_script.txt`, `script.txt`, `<ชื่อคลิป>.txt`)
   - **ถ้ามีสคริปต์ ให้ใช้สคริปต์เทียบเลย** (`--script <path>` — และ `thaicue build` จะ auto-detect สคริปต์ในโฟลเดอร์เดียวกันให้อัตโนมัติด้วย) เพื่อให้ได้คำสะกดเป๊ะตามสคริปต์โดยไม่ตัดเสียงพูดส่วนเกินทิ้ง
2. **กฎข้อ 2 — ถ้าถอดสดต้องตรวจคำผิดเสมอ (Live-ASR Proofread Gate):**
   - ถ้าไม่มีสคริปต์และเป็นการถอดเสียงสดจากวิดีโอ/เสียง (`script_mode == "live_asr_no_script"`): **ห้ามสั่ง `--burn` ลง MP4 ทันทีในคำสั่งเดียว**
   - ต้องรัน `thaicue proofread <input>` (หรือ `build` แบบยังไม่ `--burn`) แล้วตรวจทานข้อความซับทุกประโยค + รายการ `spellcheck.suspect_oov` ให้เรียบร้อยก่อน แก้คำผิดทั้งหมดผ่าน `--project-dict` (`replacements.json` / `custom_words.txt`) หรือแก้ไฟล์ `.srt`/`.timing.json` ให้ถูกต้อง 100% แล้วจึงค่อยสั่ง `--burn` เรนเดอร์ MP4 จริง

## Visual Showcase Gallery (เปิดดูตัวอย่าง 12 สไตล์ + 3 ขนาด + 3 ตำแหน่ง + Copy คำสั่ง)

เปิดไฟล์แกลเลอรีในตัวสกิลได้ตลอดเวลาเพื่อดูตัวอย่าง GIF/MP4 พร้อมปุ่ม Copy คำสั่ง:
- `d:\Vproject\VidFac\skill\thaicue\showcase\gallery_1shot.html`

## Quick Entrypoint

Run the bundled CLI script directly (no external cloud required for local workflows):

```bash
python "d:\Vproject\VidFac\skill\thaicue\scripts\thaicue.py" <subcommand> [options]
```

## Core Workflow

1. **Inspect Available Presets** (if the user hasn't chosen a style yet):
   ```bash
   python "d:\Vproject\VidFac\skill\thaicue\scripts\thaicue.py" presets
   ```
   Built-in presets (extensible via any custom JSON path):
   - `pop-word` — ซับเด้งทีละคำ (Hormozi Pop-Word, bounce + color highlight, thick outline)
   - `karaoke-pill` — คาราโอเกะไฮไลต์คำ + แถบพื้นหลัง
   - `news-bar` — ซับข่าว / สารคดี พื้นหลังทึบอ่านง่าย
   - `bilingual` — ซับสองภาษา ไทย-อังกฤษ (รองรับ `TH || EN` หรือ SRT 2 บรรทัด)
   - `cinema-minimal` — ซับมินิมอล / ภาพยนตร์ เงานุ่ม + fade
   - `keyword-emphasis` — เน้นตัวเลข ราคา และคำสำคัญอัตโนมัติ
   - `invisible-deed` — พรีเซ็ตซีรีส์ดราม่า (`Kanit Bold` + Hook 3 วินาทีแรก)
   - `typewriter` — พิมพ์ดีดทีละคำแบบ progressive reveal (`remotion-subtitles`)
   - `neon-glow` — นีออนเรืองแสงขอบเบลอ (`Capite` / `remotion-subtitles`)
   - `slide-up` — เลื่อนขึ้นนุ่มนวลพร้อมเฟด (`remotion-captioneer` / `Capite`)
   - `glitch-punch` — กลิตช์กระแทก+เอียง (`video-subtitle-skill` / `remotion-subtitles`)
   - `wave-bounce` — ซับเด้งสลับสีไวรัลสไตล์ Shorts (`Capite` / Submagic)
   - ฟอนต์ไทยในตัว (`fonts/`): `Anuphan`, `Kanit`, `Chakra Petch`, `Sarabun` (เลือกด้วย `--font`)

2. **Optional Visual Preview Before Full Render** (recommended when choosing styles):
   ```bash
   python "d:\Vproject\VidFac\skill\thaicue\scripts\thaicue.py" preview-sheet input.mp4 -o contact_sheet.png
   ```
   Or generate the interactive Live Safe-Area & Style Tuner HTML:
   ```bash
   python "d:\Vproject\VidFac\skill\thaicue\scripts\thaicue.py" tuner --preset pop-word --aspect 9:16 -o tuner.html
   ```

3. **Build Subtitles (ASS / SRT / `.timing.json` + Optional MP4 Burn-in & CapCut Draft)**:
   ```bash
   python "d:\Vproject\VidFac\skill\thaicue\scripts\thaicue.py" build input.mp4 \
     --preset pop-word \
     --engine auto \
     --emoji --sfx \
     --burn --capcut \
     -o out_dir
   ```

## Key Capabilities & Flags

- **Multi-Engine Transcription (`--engine`)**:
  - `auto` (default): ใช้ `openthai` (`OpenThai2.1-ASR-Edge-20261205` ONNX, ~100x+ real-time CPU) ถ้าติดตั้งไว้ใน `D:\project26\openThocr`, รองลงมาคือ `bdub` (`WhisperASRBackend` GPU/CPU), หรือ standalone `faster-whisper`.
  - `openthai`: เรียก `D:\project26\openThocr\asr.py` (`OpenThai2.1-ASR-Edge` TDT/CTC) เร็วมากบน CPU ไม่ต้องใช้ GPU
  - `bdub`: เรียก `D:\Vproject\bdub` Whisper backend หรือส่งไฟล์ `.timing.json` จาก `bdub` เข้ามาตรงๆ
  - `faster-whisper`: standalone local transcription (โหลด `nvidia-cublas-cu12` GPU อัตโนมัติ และ fallback CPU `int8` อัตโนมัติ)
  - `openai`: OpenAI Whisper API (`OPENAI_API_KEY`)
  - Transcript results are cached automatically in `.thaicue_cache/` (disable with `--no-cache`).
- **ขนาดตัวอักษร 3 ระดับ (`--size`) & ตำแหน่งหลบ UI โซเชียล (`--position`):**
  - `--size`: `normal` (ปกติ 1.0×), `large` (ใหญ่ 1.22×), `xlarge` (พิเศษ 1.45× — ระบบปรับความยาวบรรทัดอัตโนมัติไม่ให้ล้นจอ)
  - `--position`: `lower-safe` (ค่าเริ่มต้น — ล่างเหนือแถบ UI ของ TikTok/Reels/Shorts ที่ 28%), `center` (กลางจอสไตล์ Hormozi), `upper-mid` (ค่อนบน 26%), `top` (บน 14%), `bottom` (ล่างสุด 12% สำหรับแนวนอน/ภาพยนตร์) หรือปรับละเอียดเพิ่มด้วย `--margin-v 0.32`
- **แยกสีตัวละคร 1 คน 1 สี ห้ามซ้ำ (`--speaker-label` + `--episode-json`):**
  - `--speaker-label none` *(ค่าเริ่มต้น)* — ขึ้นแค่ซับ แยกสี 1 ตัวละคร 1 สีไม่ซ้ำ (รองรับ 10–12 ตัวละคร)
  - `--speaker-label show` — ขึ้นชื่อตัวละครสีเดียวกันด้านบนซับ + แยกสีตัวละคร (หรือใช้ `--show-speaker`)
  - `--speaker-label off` — ปิดการแยกสีตัวละคร ใช้สีเดียวตามพรีเซ็ตทั้งคลิป
  - อ่านเวลาพูดของแต่ละตัวละครจาก `episode.json` ของ `bstudio` อัตโนมัติ (หรือระบุ `--episode-json <path>`)
- **Viral Hook 3s Intro (`--hook-sec 3.0 --hook-title "หัวข้อ" --hook-anim bounce`)**:
  - ขยายและเน้นสีซับช่วง Hook แรก + ขึ้นแถบหัวข้อด้านบนพร้อมแอนิเมชัน 6 แบบ (`pop-in`, `zoom`, `drop`, `glow`, `scale-punch`, `bounce`)
- **Universal Export Formats (`--burn --capcut --vtt --remotion --txt`)**:
  - ส่งออกได้ครบ: MP4 ฝังซับ, `.ass`, `.srt`, `.vtt` (WebVTT), `.timing.json` (`bdub`), `.remotion.captions.json` (`@remotion/captions` + `remotion-captioneer`), `.txt`, และ CapCut Desktop Draft
- **Script-Guided Alignment (`--script script.txt`)**:
  - Pass the exact Thai script (supports `[Speaker]: text` tags for multi-speaker color coding) to fix STT typos while keeping word-level timings.
- **3-Layer Thai Dictionary & Custom Words**:
  - Layer 1: PyThaiNLP `thai_words()` (`newmm`).
  - Layer 2: Global skill dictionaries in `dictionaries/` (`custom_words.txt`, `replacements.json`, `protected_phrases.txt`, `emoji_sfx_rules.json`).
  - Layer 3: Pass `--project-dict <dir>` for per-project overrides, or `--custom-words "คำ1,คำ2"` inline.
- **Thai-Aware Wrapping & QC**:
  - Visual width ignores Thai combining vowels/tone marks (`ิ ี ึ ื ุ ู ่ ้ ๊ ๋ ์ ั`).
  - Balanced 2-line DP splitting penalizes dangling Thai particles (`ที่`, `และ`, `ใน`, `ของ`, `จะ`, `ไม่`, `ได้`, `ก็` ฯลฯ) at line ends.
  - Runs automatic timing repair (`fix_timing`) and Thai CPS / overlap / Safe Area QC (`qc` subcommand available standalone).
- **Batch Processing**:
  ```bash
  python "d:\Vproject\VidFac\skill\thaicue\scripts\thaicue.py" batch ./clips --preset pop-word --burn --capcut -o ./out_batch
  ```

## Verification & Pre-Render Proofread Gate (Mandatory)
- **ALWAYS spellcheck & proofread BEFORE burning final MP4**:
  - Run `thaicue proofread input.mp4 --script script.txt` (or inspect `spellcheck.changes` and `spellcheck.suspect_oov` returned by `build`).
  - If a reference script exists (e.g., `voicestudio_script.txt` or user script), ALWAYS pass `--script` so `thaicue` aligns spoken phrases and auto-corrects STT homophones against the script's vocabulary without dropping extra spoken audio.
  - If `spellcheck.suspect_oov` lists any suspected Thai typos, add canonical fixes to `--project-dict` (`replacements.json` / `custom_words.txt`) before burning the final MP4.
- Always inspect the returned JSON (`qc.passed`, `qc.max_cps`, `qc.issues`, `spellcheck.suspect_oov_count`).
- When burning MP4 or generating a contact sheet, visually inspect the output frame or PNG to confirm Thai vowels/tone marks render cleanly with `Anuphan.ttf` and stay inside Safe Area.
