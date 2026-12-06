# thaicue

Thai subtitle & kinetic captions engine designed as an Agent Skill (Antigravity, Claude Code, Codex) and standalone Python CLI.

## Features
- **3-Layer Thai Dictionary**: PyThaiNLP (`newmm`) + Global `dictionaries/` + Project-level `custom_words.txt`, `replacements.json`, `protected_phrases.txt`.
- **Accurate Thai Wrapping**: Thai-aware visual width (ignores zero-width combining vowels/tones) + balanced 2-line DP split + no dangling Thai particles.
- **Dual ASR + Cache**: Seamless `D:\Vproject\bdub` integration (`WhisperASRBackend` + `.timing.json`) AND standalone `faster-whisper` / OpenAI Whisper, plus SHA-256 transcript cache and `--script` forced text alignment.
- **6 Built-in Extensible Presets**: `pop-word`, `karaoke-pill`, `news-bar`, `bilingual`, `cinema-minimal`, `keyword-emphasis` (add/edit JSON files in `presets/`).
- **Hybrid Exports**: Burned-in **MP4** (FFmpeg + `libass` with bundled `Anuphan.ttf`), **`.ass`**, **`.srt`**, **`.timing.json`**, and **CapCut Desktop Draft**.
- **Workflow Extras**: Visual Style Contact Sheet PNG, Live Safe-Area & Style Tuner HTML, Auto-Emoji & SFX cues, Speaker-Aware Multi-Color, Thai QC & Auto-Timing Fixer, Batch Processing.

## Examples
```bash
# 1. List presets
python scripts/thaicue.py presets

# 2. Build bouncing Thai subtitles from a video or bdub .timing.json
python scripts/thaicue.py build sample.mp4 --preset pop-word --emoji --sfx --burn --capcut -o out

# 3. Build from SRT + exact script + custom words
python scripts/thaicue.py build raw.srt --video clip.mp4 --script script.txt --custom-words "แอนติกราวิตี้,ซับเด้ง" --burn -o out

# 4. Generate Visual Style Contact Sheet PNG
python scripts/thaicue.py preview-sheet sample.mp4 -o sheet.png

# 5. Open Live Safe-Area & Style Tuner HTML
python scripts/thaicue.py tuner --preset pop-word --aspect 9:16 -o tuner.html
```
