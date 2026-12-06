"""Accurate Thai word segmentation, visual-width measurement, and balanced line wrapping."""

from __future__ import annotations

import re
from pathlib import Path

from pythainlp.tokenize import word_tokenize

from thaicue.dictionary import ThaiDictionaryBundle
from thaicue.models import CueEvent, WordToken, _join_thai_tokens

# Thai combining characters (above/below vowels, tone marks, thanthakhat) have 0 horizontal advance width
_THAI_COMBINING_RE = re.compile(r"[\u0e31\u0e34-\u0e3a\u0e47-\u0e4e]")

# Number + Thai/symbol unit pairs that should stay glued together
_NUM_UNIT_RE = re.compile(
    r"(?:฿|\$)?\d[\d,\.]*\s*(?:บาท|%|เปอร์เซ็นต์|ล้าน|แสน|หมื่น|พัน|ร้อย|วินาที|นาที|ชั่วโมง|วัน|เดือน|ปี|เท่า|กิโล|เมตร|คน|ชิ้น|อัน|ครั้ง)"
)

# Thai particles / prepositions / conjunctions that must NOT dangle at the end of line 1
_NO_ORPHAN_END_WORDS = frozenset({
    "ที่", "และ", "ใน", "ของ", "จะ", "ไม่", "ได้", "ก็", "กับ", "หรือ", "แต่",
    "ว่า", "คือ", "เป็น", "ให้", "เพื่อ", "จาก", "โดย", "เมื่อ", "ถ้า", "เพราะ",
    "ซึ่ง", "อัน", "ผู้", "การ", "ความ", "อย่าง", "แบบ", "แค่", "เพียง", "ยัง",
    "ต้อง", "อาจ", "กำลัง", "เคย", "น่า", "ถูก", "โดน", "ช่วย", "ลอง", "มา", "ไป",
})

# Sentence/clause boundary punctuation
_STRONG_BREAK_RE = re.compile(r"[.!?…。！？]$")
_SOFT_BREAK_RE = re.compile(r"[,;:—–]$")


def thai_visual_length(text: str) -> float:
    """Measure horizontal visual character length, ignoring Thai combining marks."""
    if not text:
        return 0.0
    stripped = _THAI_COMBINING_RE.sub("", text)
    width = 0.0
    for ch in stripped:
        if ch.isspace():
            width += 0.45
        elif ch.isascii():
            width += 0.72 if ch.islower() or ch.isdigit() else 0.85
        elif ord(ch) > 0x1F000:  # Emoji
            width += 1.6
        else:
            width += 1.0
    return width


def measure_text_pixels(text: str, font_path: Path | None, font_size: int) -> float | None:
    """Measure actual rendered pixel width using Pillow if font_path is available."""
    if not font_path or not font_path.is_file():
        return None
    try:
        from PIL import ImageFont

        font = ImageFont.truetype(str(font_path), font_size)
        return float(font.getlength(text))
    except Exception:
        return None


def tokenize_thai_text(text: str, bundle: ThaiDictionaryBundle) -> list[str]:
    """Tokenize Thai text accurately using 3-layer dictionary while preserving protected phrases."""
    cleaned = bundle.apply_replacements(text.strip())
    if not cleaned:
        return []

    # Step 1: Protect custom phrases and number+unit pairs using unique placeholders
    placeholders: dict[str, str] = {}
    working = cleaned

    def _mask(pattern_str: str, is_regex: bool = False) -> None:
        nonlocal working
        pat = re.compile(pattern_str) if is_regex else re.compile(re.escape(pattern_str))

        def _sub(match: re.Match[str]) -> str:
            key = f"«PH{len(placeholders)}»"
            placeholders[key] = match.group(0).strip()
            return f" {key} "

        working = pat.sub(_sub, working)

    for phrase in bundle.protected_phrases:
        if phrase in working:
            _mask(phrase, is_regex=False)
    _mask(_NUM_UNIT_RE.pattern, is_regex=True)

    # Step 2: Tokenize with PyThaiNLP newmm + 3-layer Trie
    raw_tokens = word_tokenize(working, custom_dict=bundle.trie, engine="newmm", keep_whitespace=False)

    # Step 3: Restore placeholders and merge stray punctuation/placeholder fragments
    restored: list[str] = []
    i = 0
    while i < len(raw_tokens):
        tok = raw_tokens[i].strip()
        if not tok:
            i += 1
            continue
        # Reassemble placeholder if split into «, PH0, »
        if tok == "«" and i + 2 < len(raw_tokens) and raw_tokens[i + 2] == "»":
            key = f"«{raw_tokens[i + 1]}»"
            if key in placeholders:
                restored.append(placeholders[key])
                i += 3
                continue
        if tok in placeholders:
            restored.append(placeholders[tok])
        else:
            restored.append(tok)
        i += 1

    return _merge_attached_punctuation(restored)


_TRAILING_PUNCT_RE = re.compile(r"^[!?.,:;…\"'”’)\]\}ๆฯ%]+$")
_LEADING_PUNCT_RE = re.compile(r"^[(\[“‘฿\$]+$")


def _merge_attached_punctuation(tokens: list[str]) -> list[str]:
    """Attach trailing punctuation (including multi-char ?!, !!, ...) to the preceding token."""
    merged: list[str] = []
    for tok in tokens:
        if merged and _TRAILING_PUNCT_RE.match(tok):
            merged[-1] = merged[-1] + tok
        elif merged and _LEADING_PUNCT_RE.match(merged[-1]):
            merged[-1] = merged[-1] + tok
        else:
            merged.append(tok)
    return merged


def build_char_timeline(words: list[WordToken]) -> tuple[str, list[tuple[float, float]]]:
    """Flatten timed word/subword tokens into a continuous string + per-character (start, end) spans."""
    chars: list[str] = []
    spans: list[tuple[float, float]] = []
    for tok in words:
        raw = tok.text.strip()
        if not raw:
            continue
        # Insert space only between adjacent ASCII/Latin words, never between Thai subwords
        if chars and _needs_ascii_space(chars[-1], raw[0]):
            chars.append(" ")
            prev_end = spans[-1][1]
            spans.append((prev_end, max(prev_end, tok.start)))
        n = len(raw)
        dur = max(0.02, tok.end - tok.start)
        for i, ch in enumerate(raw):
            c_start = tok.start + dur * (i / n)
            c_end = tok.start + dur * ((i + 1) / n)
            chars.append(ch)
            spans.append((c_start, max(c_start + 0.005, c_end)))
    return "".join(chars), spans


def _needs_ascii_space(prev_ch: str, next_ch: str) -> bool:
    if prev_ch.isdigit() and next_ch.isdigit():
        return False
    return prev_ch.isascii() and prev_ch.isalnum() and next_ch.isascii() and next_ch.isalnum()


def _project_tokens_onto_char_timeline(
    target_tokens: list[str],
    src_text: str,
    src_spans: list[tuple[float, float]],
    speaker: str | None = None,
) -> list[WordToken]:
    """Map tokenized target words onto a source character timeline using fuzzy char-level alignment."""
    import difflib

    if not target_tokens or not src_spans:
        return []

    # Build target string (spaces only where needed) and record each token's char range
    tgt_chars: list[str] = []
    tok_ranges: list[tuple[int, int, str]] = []
    for tok in target_tokens:
        if tgt_chars and _needs_ascii_space(tgt_chars[-1], tok[0]):
            tgt_chars.append(" ")
        start_i = len(tgt_chars)
        tgt_chars.extend(tok)
        tok_ranges.append((start_i, len(tgt_chars), tok))
    tgt_text = "".join(tgt_chars)

    # Map every target char index -> (start_sec, end_sec) via SequenceMatcher on characters
    matcher = difflib.SequenceMatcher(None, src_text, tgt_text, autojunk=False)
    tgt_char_spans: list[tuple[float, float] | None] = [None] * len(tgt_text)

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if j1 == j2:
            continue
        if tag == "equal":
            for si, tj in zip(range(i1, i2), range(j1, j2)):
                tgt_char_spans[tj] = src_spans[si]
        elif tag in ("replace", "insert"):
            if i1 < i2:
                span_start = src_spans[i1][0]
                span_end = src_spans[i2 - 1][1]
            else:
                ref_i = min(max(0, i1 - 1), len(src_spans) - 1)
                span_start = src_spans[ref_i][1]
                next_i = min(i1, len(src_spans) - 1)
                span_end = max(span_start + 0.04, src_spans[next_i][0])
            count = j2 - j1
            dur = max(0.005, span_end - span_start)
            for k, tj in enumerate(range(j1, j2)):
                cs = span_start + dur * (k / count)
                ce = span_start + dur * ((k + 1) / count)
                tgt_char_spans[tj] = (cs, max(cs + 0.005, ce))

    # Build WordTokens from each target token's mapped character span
    result: list[WordToken] = []
    last_end = src_spans[0][0]
    for s_idx, e_idx, tok in tok_ranges:
        mapped = [tgt_char_spans[k] for k in range(s_idx, e_idx) if tgt_char_spans[k] is not None]
        if mapped:
            w_start = max(last_end - 0.005, mapped[0][0])
            raw_end = max(w_start + 0.04, mapped[-1][1])
            # Clamp runaway single-word stretches across silence gaps (e.g. a 2-char word cannot take 3.5s)
            max_word_dur = max(0.75, thai_visual_length(tok) * 0.18)
            w_end = min(raw_end, w_start + max_word_dur)
        else:
            w_start = last_end
            w_end = last_end + 0.12
        result.append(WordToken(text=tok, start=round(w_start, 3), end=round(w_end, 3), speaker=speaker))
        last_end = w_end
    return result


def refine_word_timings(
    words: list[WordToken],
    bundle: ThaiDictionaryBundle,
    phrase_gap: float = 0.35,
) -> list[WordToken]:
    """Reconstruct Whisper Thai BPE subwords (or coarse chunks) into true Thai words with exact audio timing."""
    if not words:
        return []

    # Group contiguous tokens (same speaker, gap < phrase_gap) into speech phrases
    phrases: list[list[WordToken]] = []
    cur: list[WordToken] = [words[0]]
    for w in words[1:]:
        prev = cur[-1]
        if w.speaker != prev.speaker or (w.start - prev.end) >= phrase_gap:
            phrases.append(cur)
            cur = [w]
        else:
            cur.append(w)
    phrases.append(cur)

    refined: list[WordToken] = []
    for phrase in phrases:
        src_text, src_spans = build_char_timeline(phrase)
        if not src_text or not src_spans:
            continue
        true_tokens = tokenize_thai_text(src_text, bundle)
        if not true_tokens:
            continue
        speaker = phrase[0].speaker
        refined.extend(_project_tokens_onto_char_timeline(true_tokens, src_text, src_spans, speaker=speaker))
    return refined


def wrap_tokens_balanced(
    tokens: list[WordToken],
    max_visual_chars: float,
    max_lines: int = 2,
) -> list[list[WordToken]]:
    """Wrap tokens into 1..max_lines balanced lines, penalizing dangling Thai particles."""
    if not tokens:
        return []
    full_width = thai_visual_length(_join_thai_tokens(tokens))
    if full_width <= max_visual_chars or len(tokens) == 1 or max_lines <= 1:
        return [tokens]

    # Optimal 2-line balanced split
    if max_lines == 2:
        best_split = _find_best_two_line_split(tokens, max_visual_chars)
        if best_split is not None:
            return [tokens[:best_split], tokens[best_split:]]

    # General greedy-balanced fallback for >2 lines
    lines: list[list[WordToken]] = []
    current: list[WordToken] = []
    for tok in tokens:
        candidate = current + [tok]
        if current and thai_visual_length(_join_thai_tokens(candidate)) > max_visual_chars:
            lines.append(current)
            current = [tok]
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


def _find_best_two_line_split(tokens: list[WordToken], max_visual_chars: float) -> int | None:
    best_idx: int | None = None
    best_cost = float("inf")
    n = len(tokens)

    for split in range(1, n):
        left = tokens[:split]
        right = tokens[split:]
        w_left = thai_visual_length(_join_thai_tokens(left))
        w_right = thai_visual_length(_join_thai_tokens(right))

        # Overflow penalty
        overflow = max(0.0, w_left - max_visual_chars) + max(0.0, w_right - max_visual_chars)
        cost = overflow * 25.0

        # Balance penalty (prefer slightly wider bottom or equal width)
        cost += abs(w_left - w_right) * 1.4

        # Strong penalty for leaving a dangling Thai connector/particle at end of line 1
        last_left = left[-1].text
        if last_left in _NO_ORPHAN_END_WORDS:
            cost += 12.0

        # Penalty for single tiny orphan word on line 2
        if len(right) == 1 and w_right < 3.0:
            cost += 8.0

        # Bonus for breaking after punctuation
        if _STRONG_BREAK_RE.search(last_left) or _SOFT_BREAK_RE.search(last_left):
            cost -= 4.0

        if cost < best_cost:
            best_cost = cost
            best_idx = split

    return best_idx


def chunk_words_to_cues(
    words: list[WordToken],
    max_visual_chars: float,
    max_lines: int = 2,
    max_duration: float = 3.2,
    pause_gap: float = 0.45,
) -> list[CueEvent]:
    """Group a stream of WordTokens into well-paced CueEvents with balanced Thai line breaks."""
    if not words:
        return []

    max_cue_chars = max_visual_chars * max_lines * 0.92
    cues: list[CueEvent] = []
    buf: list[WordToken] = []

    def _flush() -> None:
        nonlocal buf
        if not buf:
            return
        lines = wrap_tokens_balanced(buf, max_visual_chars=max_visual_chars, max_lines=max_lines)
        speaker = buf[0].speaker
        cues.append(
            CueEvent(
                index=len(cues) + 1,
                start=buf[0].start,
                end=buf[-1].end,
                lines=lines,
                speaker=speaker,
            )
        )
        buf = []

    for tok in words:
        if not buf:
            buf.append(tok)
            continue

        prev = buf[-1]
        gap = tok.start - prev.end
        speaker_changed = tok.speaker != prev.speaker
        candidate_text = _join_thai_tokens(buf + [tok])
        candidate_width = thai_visual_length(candidate_text)
        candidate_dur = tok.end - buf[0].start

        should_break = (
            speaker_changed
            or gap >= pause_gap
            or candidate_width > max_cue_chars
            or candidate_dur > max_duration
            or bool(_STRONG_BREAK_RE.search(prev.text))
        )

        # Avoid breaking right after a dangling Thai particle unless hard limit hit
        if (
            should_break
            and not speaker_changed
            and gap < pause_gap
            and prev.text in _NO_ORPHAN_END_WORDS
            and candidate_width <= max_visual_chars * max_lines * 1.05
            and len(buf) > 1
        ):
            # Move the dangling particle to the next cue instead
            dangling = buf.pop()
            _flush()
            buf = [dangling, tok]
            continue

        if should_break:
            _flush()
            buf = [tok]
        else:
            buf.append(tok)

    _flush()
    return cues
