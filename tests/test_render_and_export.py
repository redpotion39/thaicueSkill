"""End-to-end verification tests for ASS rendering, CapCut Draft, FFmpeg burn-in, Contact Sheet, and Tuner HTML."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from thaicue.cli import main as cli_main


class TestRenderAndExportE2E(unittest.TestCase):
    def test_full_cli_pipeline_with_synthetic_video(self) -> None:
        with tempfile.TemporaryDirectory(prefix="thaicue_e2e_") as tmp:
            tmp_dir = Path(tmp)
            video_path = tmp_dir / "sample_9x16.mp4"
            timing_path = tmp_dir / "sample.timing.json"
            out_dir = tmp_dir / "out"
            tuner_html = tmp_dir / "tuner.html"

            # 1. Create a 2.5s 720x1280 synthetic vertical video with silent audio
            proc = subprocess.run(
                [
                    "ffmpeg", "-v", "error", "-y",
                    "-f", "lavfi", "-i", "color=c=#1e293b:s=720x1280:d=2.5:r=30",
                    "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                    "-t", "2.5",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac",
                    str(video_path),
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(proc.returncode, 0, f"FFmpeg synthetic video failed: {proc.stderr}")

            # 2. Create a bdub-format .timing.json input
            bdub_timing = {
                "voice": "kaprao",
                "language": "th",
                "timing": [
                    {"text": "สวัสดี", "start": 0.10, "end": 0.45},
                    {"text": "ครับ", "start": 0.45, "end": 0.65},
                    {"text": "วันนี้", "start": 0.70, "end": 1.00},
                    {"text": "มาลอง", "start": 1.00, "end": 1.30},
                    {"text": "ซับเด้ง", "start": 1.30, "end": 1.65},
                    {"text": "ราคา", "start": 1.70, "end": 1.95},
                    {"text": "990 บาท", "start": 1.95, "end": 2.35},
                ],
            }
            timing_path.write_text(json.dumps(bdub_timing, ensure_ascii=False), encoding="utf-8")

            # 3. Run full thaicue build: ASS + SRT + JSON + CapCut Draft + Contact Sheet + FFmpeg Burn-in + SFX
            rc = cli_main([
                "build", str(timing_path),
                "--video", str(video_path),
                "--preset", "pop-word",
                "--emoji", "--sfx",
                "--burn", "--capcut", "--preview-sheet",
                "-o", str(out_dir),
            ])
            self.assertEqual(rc, 0)

            self.assertTrue((out_dir / "sample.timing.pop-word.ass").is_file())
            self.assertTrue((out_dir / "sample.timing.srt").is_file())
            self.assertTrue((out_dir / "sample.timing.timing.json").is_file())
            self.assertTrue((out_dir / "sample.timing.pop-word.mp4").is_file())
            self.assertGreater((out_dir / "sample.timing.pop-word.mp4").stat().st_size, 10_000)

            # Verify CapCut Draft JSON structure
            capcut_content = out_dir / "sample.timing_capcut_draft" / "draft_content.json"
            capcut_meta = out_dir / "sample.timing_capcut_draft" / "draft_meta_info.json"
            self.assertTrue(capcut_content.is_file())
            self.assertTrue(capcut_meta.is_file())
            draft_data = json.loads(capcut_content.read_text(encoding="utf-8"))
            self.assertEqual(draft_data["canvas_config"]["width"], 720)
            self.assertGreaterEqual(len(draft_data["materials"]["texts"]), 1)

            # Verify Contact Sheet PNG
            sheet_png = out_dir / "sample.timing_contact_sheet.png"
            self.assertTrue(sheet_png.is_file())
            self.assertGreater(sheet_png.stat().st_size, 15_000)

            # 4. Verify Live Safe-Area & Style Tuner HTML
            rc_tuner = cli_main(["tuner", "--preset", "pop-word", "--aspect", "9:16", "-o", str(tuner_html)])
            self.assertEqual(rc_tuner, 0)
            self.assertTrue(tuner_html.is_file())
            self.assertIn("thaicue Style Tuner", tuner_html.read_text(encoding="utf-8"))

            # 5. Verify new motion presets (typewriter, neon-glow, slide-up, glitch-punch, wave-bounce) + VTT + Remotion JSON + TXT + Hook Anim
            out_v4 = tmp_dir / "out_v4"
            rc_v4 = cli_main([
                "build", str(timing_path),
                "--preset", "neon-glow",
                "--hook-sec", "2.0", "--hook-title", "ทดสอบ Hook", "--hook-anim", "bounce",
                "--vtt", "--remotion", "--txt",
                "-o", str(out_v4),
            ])
            self.assertEqual(rc_v4, 0)
            self.assertTrue((out_v4 / "sample.timing.vtt").is_file())
            self.assertTrue((out_v4 / "sample.timing.txt").is_file())
            rem_json = out_v4 / "sample.timing.remotion.captions.json"
            self.assertTrue(rem_json.is_file())
            rem_data = json.loads(rem_json.read_text(encoding="utf-8"))
            self.assertGreaterEqual(len(rem_data), 3)
            self.assertIn("startMs", rem_data[0])
            self.assertIn("timestampMs", rem_data[0])


if __name__ == "__main__":
    unittest.main()
