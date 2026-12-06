"""Tests for 3-layer Thai dictionary, visual-width measurement, tokenization, and balanced wrapping."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from thaicue.dictionary import load_dictionary
from thaicue.models import WordToken
from thaicue.segmenter import (
    chunk_words_to_cues,
    refine_word_timings,
    thai_visual_length,
    tokenize_thai_text,
    wrap_tokens_balanced,
)
from thaicue.transcriber import align_words_to_script


class TestSegmenterAndDictionary(unittest.TestCase):
    def test_thai_visual_length_ignores_combining_marks(self) -> None:
        # "พี่" has 1 base consonant (พ) + 2 combining marks (ี, ่) -> width == 1.0
        self.assertAlmostEqual(thai_visual_length("พี่"), 1.0)
        self.assertAlmostEqual(thai_visual_length("พ"), 1.0)
        self.assertAlmostEqual(thai_visual_length("กิ๊บ"), 2.0)

    def test_three_layer_dictionary_and_replacements(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp)
            (pdir / "custom_words.txt").write_text("ไทยคิวโปร\n", encoding="utf-8")
            (pdir / "replacements.json").write_text('{"ไทยคิ้ว": "ไทยคิวโปร"}', encoding="utf-8")

            bundle = load_dictionary(project_dict_dir=pdir, extra_custom_words=["ซุปเปอร์ซับ"])
            tokens = tokenize_thai_text("ลองใช้แคปคัดกับไทยคิ้วและซุปเปอร์ซับราคา 990 บาท", bundle)

            self.assertIn("CapCut", tokens)
            self.assertIn("ไทยคิวโปร", tokens)
            self.assertIn("ซุปเปอร์ซับ", tokens)
            self.assertIn("990 บาท", tokens)

    def test_no_dangling_thai_particle_on_line_wrap(self) -> None:
        bundle = load_dictionary()
        raw_tokens = tokenize_thai_text("วันนี้เราจะมาดูวิธีทำซับเด้งภาษาไทยที่สวยมาก", bundle)
        words = [WordToken(text=t, start=i * 0.2, end=(i + 1) * 0.2) for i, t in enumerate(raw_tokens)]
        lines = wrap_tokens_balanced(words, max_visual_chars=18, max_lines=2)
        self.assertEqual(len(lines), 2)
        # Line 1 must not end on a dangling Thai connector like "ที่" or "จะ"
        self.assertNotIn(lines[0][-1].text, {"ที่", "และ", "ใน", "ของ", "จะ", "ไม่"})

    def test_script_guided_alignment_and_speakers(self) -> None:
        bundle = load_dictionary()
        asr_words = [
            WordToken("สวัสดี", 0.0, 0.4),
            WordToken("ครับ", 0.4, 0.7),
            WordToken("แคปคัด", 0.7, 1.2),
            WordToken("เจ๋งมาก", 1.2, 1.8),
        ]
        script = "[Host]: สวัสดีครับ\n[Guest]: CapCut เจ๋งมาก"
        aligned = align_words_to_script(asr_words, script, bundle)
        texts = [w.text for w in aligned]
        self.assertIn("CapCut", texts)
        speakers = {w.speaker for w in aligned}
        self.assertEqual(speakers, {"Host", "Guest"})

    def test_chunk_words_splits_on_speaker_change(self) -> None:
        words = [
            WordToken("สวัสดี", 0.0, 0.4, speaker="A"),
            WordToken("ครับ", 0.4, 0.7, speaker="A"),
            WordToken("หวัดดี", 0.75, 1.1, speaker="B"),
        ]
        cues = chunk_words_to_cues(words, max_visual_chars=20, max_lines=2)
        self.assertEqual(len(cues), 2)
        self.assertEqual(cues[0].speaker, "A")
        self.assertEqual(cues[1].speaker, "B")

    def test_refine_word_timings_preserves_span(self) -> None:
        bundle = load_dictionary()
        coarse = [WordToken("ทำซับเด้งภาษาไทย", 1.0, 2.5)]
        refined = refine_word_timings(coarse, bundle)
        self.assertGreater(len(refined), 1)
        self.assertAlmostEqual(refined[0].start, 1.0, places=2)
        self.assertAlmostEqual(refined[-1].end, 2.5, places=2)

    def test_reconstruct_whisper_thai_subwords_exact_timing(self) -> None:
        bundle = load_dictionary()
        # Real Whisper Thai BPE subword pieces from preview_shotids.mp4
        subwords = [
            WordToken("ก", 2.40, 2.56),
            WordToken("ระ", 2.56, 2.60),
            WordToken("ด", 2.60, 2.68),
            WordToken("า", 2.68, 2.76),
            WordToken("ษ", 2.76, 2.78),
            WordToken("แ", 2.78, 2.88),
            WordToken("ผ", 2.88, 2.90),
            WordToken("่", 2.90, 2.92),
            WordToken("น", 2.92, 3.00),
        ]
        refined = refine_word_timings(subwords, bundle)
        self.assertEqual([w.text for w in refined], ["กระดาษ", "แผ่น"])
        self.assertAlmostEqual(refined[0].start, 2.40, places=2)
        self.assertAlmostEqual(refined[0].end, 2.78, places=2)
        self.assertAlmostEqual(refined[1].start, 2.78, places=2)
        self.assertAlmostEqual(refined[1].end, 3.00, places=2)

    def test_multichar_punctuation_never_standalone(self) -> None:
        bundle = load_dictionary()
        tokens = tokenize_thai_text("ทำลายสิบปีได้ยังไง?! จริงเหรอ...", bundle)
        self.assertNotIn("?!", tokens)
        self.assertNotIn("...", tokens)
        self.assertTrue(any(t.endswith("?!") for t in tokens))

    def test_fuzzy_script_alignment_strips_voicestudio_metadata(self) -> None:
        bundle = load_dictionary()
        asr_subwords = [
            WordToken("ก", 2.40, 2.56),
            WordToken("ระ", 2.56, 2.60),
            WordToken("ด", 2.60, 2.68),
            WordToken("า", 2.68, 2.76),
            WordToken("ท", 2.76, 2.78),
            WordToken("แ", 2.78, 2.88),
            WordToken("ผ่น", 2.88, 3.00),
        ]
        script = (
            "# VoiceStudio Script\n"
            "[Shot 01 | 10.0s | Emotion: angry]\n"
            "กระดาษแผ่น\n"
            "  SFX/ASMR: paper rip\n"
        )
        aligned = align_words_to_script(asr_subwords, script, bundle)
        self.assertEqual([w.text for w in aligned], ["กระดาษ", "แผ่น"])
        self.assertAlmostEqual(aligned[0].start, 2.40, places=2)
        self.assertAlmostEqual(aligned[0].end, 2.78, places=2)

    def test_script_alignment_never_drops_unmatched_spoken_phrases(self) -> None:
        bundle = load_dictionary()
        asr_words = [
            # Extra intro phrase NOT in script
            WordToken("แค่สำเนาตัวจริงอยู่นี่", 1.0, 2.5),
            # Main spoken phrase that IS in script (with STT typo "ชิค" -> "ฉีก")
            WordToken("ที่พี่ชิคไปเมื่อกี้แค่สำเนาครับ", 4.0, 6.0),
        ]
        script = "ที่พี่ฉีกไปเมื่อกี้แค่สำเนาครับ"
        aligned = align_words_to_script(asr_words, script, bundle)
        full_text = "".join(w.text for w in aligned)
        # Must keep the extra intro phrase AND fix the typo in the matched phrase!
        self.assertIn("ตัวจริง", full_text)
        self.assertIn("ฉีก", full_text)
        self.assertLessEqual(aligned[0].start, 1.05)

    def test_prehook_cannot_steal_main_script_clause(self) -> None:
        bundle = load_dictionary()
        asr_words = [
            # Pre-hook shares "กระดาษแผ่นเดียว" with Clause 1, must NOT steal Clause 1!
            WordToken("กระดาษแผ่นเดียวทำลายสิบปี", 2.48, 4.40),
            # Full main dialogue must keep ALL 3 clauses from 5.04s to 9.76s with zero gap!
            WordToken("กระดาษแผ่นเดียวใครก็พิมพ์มาหลอกได้แค่ใบขอต่อนิเตอร์มันจะทำลายสิบปีที่กูอยู่ได้ไงวะ", 5.04, 9.76),
        ]
        script = "กระดาษแผ่นเดียวใครก็พิมพ์มาหลอกได้ / แค่ใบขอต่อมิเตอร์ / มันจะทำลายสิบปีที่กูอยู่ได้ไงวะ"
        aligned = align_words_to_script(asr_words, script, bundle)
        # Verify coverage in both 2.48-4.40 AND 5.04-7.28!
        hook_words = [w for w in aligned if w.start < 4.5]
        mid_words = [w for w in aligned if 5.0 <= w.start <= 7.2]
        self.assertIn("ทำลาย", "".join(w.text for w in hook_words))
        self.assertIn("ใคร", "".join(w.text for w in mid_words))
        self.assertIn("มิเตอร์", "".join(w.text for w in aligned))


if __name__ == "__main__":
    unittest.main()
