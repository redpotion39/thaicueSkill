"""Tests for Auto-Emoji, SFX cues, keyword emphasis, speaker colors, and Thai QC fixer."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from thaicue.dictionary import load_dictionary
from thaicue.enricher import build_speaker_color_map, enrich_cues
from thaicue.models import CueEvent, WordToken
from thaicue.qc import audit_cues, fix_timing
from thaicue.spellcheck import spellcheck_words


class TestQCAndEnricher(unittest.TestCase):
    def test_enricher_marks_numbers_emoji_and_sfx(self) -> None:
        bundle = load_dictionary()
        cue = CueEvent(
            index=1,
            start=0.0,
            end=2.0,
            lines=[[WordToken("ราคา", 0.0, 0.5), WordToken("990 บาท", 0.5, 1.3), WordToken("ฟรี", 1.3, 2.0)]],
        )
        markers = enrich_cues([cue], bundle, enable_emoji=True, enable_sfx=True, enable_emphasis=True)
        self.assertEqual(cue.emoji, "💰")
        self.assertTrue(cue.words[1].emphasized)
        self.assertTrue(cue.words[2].emphasized)
        self.assertEqual(len(markers), 1)
        self.assertEqual(markers[0]["sfx"], "pop")

    def test_qc_detects_and_fixes_overlap(self) -> None:
        c1 = CueEvent(1, 0.0, 1.5, [[WordToken("สวัสดี", 0.0, 1.5)]])
        c2 = CueEvent(2, 1.2, 2.4, [[WordToken("ครับ", 1.2, 2.4)]])
        report_before = audit_cues([c1, c2])
        self.assertFalse(report_before.passed)
        self.assertTrue(any(i.code == "OVERLAP" for i in report_before.issues))

        fixes = fix_timing([c1, c2])
        self.assertGreater(fixes, 0)
        report_after = audit_cues([c1, c2])
        self.assertTrue(report_after.passed)
        self.assertLess(c1.end, c2.start)

    def test_speaker_color_map_distinct(self) -> None:
        names = ["ลูกค้า", "เจ๊หงส์", "ไอ้เบียร์", "นนท์", "ป้าน้อย", "คุณแพร", "ตัวละคร7"]
        cues = [
            CueEvent(i + 1, float(i), float(i) + 0.9, [[WordToken("คำ", float(i), float(i) + 0.9, speaker=n)]], speaker=n)
            for i, n in enumerate(names)
        ]
        # Even if preset only passed 2 colors, build_speaker_color_map must assign 7 strictly unique colors
        cmap = build_speaker_color_map(cues, ["#FFE600", "#38BDF8"])
        self.assertEqual(len(cmap), 7)
        self.assertEqual(len(set(cmap.values())), 7)

    def test_spellcheck_fixes_script_typos_and_flags_oov(self) -> None:
        bundle = load_dictionary()
        words = [
            WordToken("กระ", 0.0, 0.1),
            WordToken("ดา", 0.1, 0.2),
            WordToken("ท", 0.2, 0.3),
            WordToken("แผน", 0.3, 0.5),
            WordToken("เดียว", 0.5, 0.7),
            WordToken("แค่", 1.5, 1.7),
            WordToken("สำ", 1.7, 1.85),
            WordToken("นาว", 1.85, 2.0),
            WordToken("ตาม", 2.5, 2.7),
            WordToken("ตรา", 2.7, 3.0),
            WordToken("จริงอยู่", 3.5, 3.7),
            WordToken("นี่", 3.7, 3.9),
        ]
        script = "กระดาษแผ่นเดียว / แค่สำเนาครับ / ตามมาตราหนึ่งพัน / ตัวจริงอยู่ในซองนี้"
        report = spellcheck_words(words, bundle, script_text=script, auto_fix=True)
        joined = "".join(w.text for w in words)
        self.assertIn("กระดาษแผ่นเดียว", joined)
        self.assertIn("แค่สำเนา", joined)
        self.assertIn("ตามมาตรา", joined)
        # Valid Thai "จริงอยู่นี่" must NOT be falsely rewritten to "จริงอยู่ใน"
        self.assertIn("จริงอยู่นี่", joined)
        self.assertGreaterEqual(len(report.changes), 4)

    def test_auto_discover_script_rule1(self) -> None:
        import tempfile
        from thaicue.cli import _resolve_script_path

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            clip = p / "demo.mp4"
            clip.write_bytes(b"0")
            # No script yet -> live_asr_no_script
            found, mode = _resolve_script_path(clip, None)
            self.assertIsNone(found)
            self.assertEqual(mode, "live_asr_no_script")

            # Add voicestudio_script.txt -> Rule 1 auto-detects it
            vs = p / "voicestudio_script.txt"
            vs.write_text("สวัสดีครับ", encoding="utf-8")
            found2, mode2 = _resolve_script_path(clip, None)
            self.assertEqual(found2, vs)
            self.assertEqual(mode2, "auto_detected")

    def test_size_tiers_and_social_positions(self) -> None:
        from thaicue.presets import load_preset, resolve_layout

        p_norm = load_preset("pop-word", {"size_tier": "normal", "position": "lower-safe"})
        p_lg = load_preset("pop-word", {"size_tier": "large", "position": "center"})
        p_xl = load_preset("pop-word", {"size_tier": "xlarge", "position": "upper-mid"})

        l_norm = resolve_layout(p_norm, 1080, 1920)
        l_lg = resolve_layout(p_lg, 1080, 1920)
        l_xl = resolve_layout(p_xl, 1080, 1920)

        self.assertLess(l_norm["font_size"], l_lg["font_size"])
        self.assertLess(l_lg["font_size"], l_xl["font_size"])
        # Larger font must shrink max_visual_chars and dampen pop_scale automatically
        self.assertGreater(l_norm["max_visual_chars"], l_xl["max_visual_chars"])
        self.assertGreater(l_norm["pop_scale"], l_xl["pop_scale"])
        self.assertLess(l_norm["outline_width"], l_xl["outline_width"])
        self.assertEqual(l_norm["alignment"], 2)
        self.assertGreaterEqual(l_norm["margin_v_ratio"], 0.28)
        self.assertEqual(l_lg["alignment"], 5)
        self.assertEqual(l_xl["alignment"], 8)


if __name__ == "__main__":
    unittest.main()
