"""Pre-render Thai spellcheck & script-vocabulary verification (bigram + unigram + OOV audit)."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from typing import Any

from pythainlp.corpus.common import thai_words

from thaicue.dictionary import ThaiDictionaryBundle
from thaicue.models import WordToken
from thaicue.segmenter import tokenize_thai_text

_THAI_ONLY_RE = re.compile(r"^[\u0e00-\u0e7f]+$")
_THAI_WORDS_CACHE: frozenset[str] | None = None


def _get_thai_vocab() -> frozenset[str]:
    global _THAI_WORDS_CACHE
    if _THAI_WORDS_CACHE is None:
        _THAI_WORDS_CACHE = frozenset(thai_words())
    return _THAI_WORDS_CACHE


@dataclass
class SpellcheckChange:
    original: str
    corrected: str
    source: str  # "script_bigram" | "script_unigram" | "dict_fuzzy"
    start: float
    end: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "original": self.original,
            "corrected": self.corrected,
            "source": self.source,
            "start": round(self.start, 3),
            "end": round(self.end, 3),
        }


@dataclass
class SpellcheckReport:
    changes: list[SpellcheckChange] = field(default_factory=list)
    suspect_oov: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "auto_fixed_count": len(self.changes),
            "suspect_oov_count": len(self.suspect_oov),
            "changes": [c.to_dict() for c in self.changes],
            "suspect_oov": self.suspect_oov,
        }


def _levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i]
        for j, cb in enumerate(b, start=1):
            curr.append(min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + (0 if ca == cb else 1)))
        prev = curr
    return prev[-1]


def extract_script_vocab(
    script_text: str | None,
    bundle: ThaiDictionaryBundle,
) -> tuple[set[str], dict[str, list[str]]]:
    """Extract canonical Thai unigrams and bigrams from a reference script."""
    if not script_text or not script_text.strip():
        return set(), {}

    from thaicue.transcriber import _clean_script_lines

    unigrams: set[str] = set()
    bigrams: dict[str, list[str]] = {}

    for _, body in _clean_script_lines(script_text):
        toks = tokenize_thai_text(body, bundle)
        for t in toks:
            if _THAI_ONLY_RE.match(t):
                unigrams.add(t)
        for i in range(len(toks) - 1):
            a, b = toks[i], toks[i + 1]
            if _THAI_ONLY_RE.match(a) and _THAI_ONLY_RE.match(b):
                joined = a + b
                if len(joined) >= 5:
                    bigrams[joined] = [a, b]
    return unigrams, bigrams


def _is_subsequence(short: str, long: str) -> bool:
    it = iter(long)
    return all(ch in it for ch in short)


def spellcheck_words(
    words: list[WordToken],
    bundle: ThaiDictionaryBundle,
    script_text: str | None = None,
    auto_fix: bool = True,
) -> SpellcheckReport:
    """Verify and auto-correct Thai word tokens against script vocabulary and Thai dictionary before rendering."""
    report = SpellcheckReport()
    if not words:
        return report

    base_vocab = _get_thai_vocab() | bundle.custom_words
    script_unigrams, script_bigrams = extract_script_vocab(script_text, bundle)
    known_vocab = base_vocab | script_unigrams

    # Pass 0: Merge 2..3 fragments containing an OOV or 1-char piece into a matching script unigram (e.g. กระ+ดา+ท -> กระดาษ, สำ+นาว -> สำเนา)
    if auto_fix and script_unigrams:
        i = 0
        while i < len(words):
            for span in (3, 2):
                if i + span > len(words):
                    continue
                chunk = words[i : i + span]
                if not all(_THAI_ONLY_RE.match(t.text) for t in chunk):
                    continue
                if any((chunk[k + 1].start - chunk[k].end) >= 0.35 for k in range(span - 1)):
                    continue
                has_frag_or_oov = any(len(t.text) == 1 or t.text not in base_vocab for t in chunk)
                all_short_pair = span == 2 and all(len(t.text) <= 3 for t in chunk)
                if not (has_frag_or_oov or all_short_pair):
                    continue
                joined = "".join(t.text for t in chunk)
                if joined in known_vocab or len(joined) < 4:
                    continue
                cand = _find_closest_word(joined, script_unigrams, max_dist=2, min_ratio=0.78 if all_short_pair and not has_frag_or_oov else 0.75)
                max_len_diff = 0 if (all_short_pair and not has_frag_or_oov) else 1
                if cand and abs(len(joined) - len(cand)) <= max_len_diff:
                    chunk[0].text = cand
                    chunk[0].end = chunk[-1].end
                    del words[i + 1 : i + span]
                    report.changes.append(
                        SpellcheckChange(joined, cand, "script_unigram_merge", chunk[0].start, chunk[0].end)
                    )
                    break
            i += 1

    # Pass 1: Bigram context check against script bigrams (strict on all-valid pairs to prevent false rewrites)
    if auto_fix and script_bigrams:
        i = 0
        while i < len(words) - 1:
            w1, w2 = words[i], words[i + 1]
            if (w2.start - w1.end) < 0.35 and _THAI_ONLY_RE.match(w1.text) and _THAI_ONLY_RE.match(w2.text):
                pair_str = w1.text + w2.text
                if pair_str not in script_bigrams and len(pair_str) >= 5:
                    best_bg, best_ratio = _find_best_bigram(pair_str, script_bigrams)
                    if best_bg:
                        bg_joined = "".join(best_bg)
                        has_oov = (w1.text not in base_vocab) or (w2.text not in base_vocab)
                        allow = (
                            (has_oov and best_ratio >= 0.78)
                            or best_ratio >= 0.88
                            or (best_ratio >= 0.85 and _is_subsequence(pair_str, bg_joined))
                        )
                        if allow:
                            w1.text, w2.text = best_bg[0], best_bg[1]
                            report.changes.append(
                                SpellcheckChange(pair_str, bg_joined, "script_bigram", w1.start, w2.end)
                            )
                            i += 2
                            continue
            i += 1

    # Pass 2: Unigram OOV check against script unigrams + Thai dictionary
    for w in words:
        txt = w.text.strip()
        if not _THAI_ONLY_RE.match(txt) or len(txt) < 3:
            continue
        if txt in known_vocab:
            continue

        # 2a. Check script unigrams first (highest precision for this video's domain)
        if script_unigrams:
            cand = _find_closest_word(txt, script_unigrams, max_dist=1 if len(txt) <= 4 else 2, min_ratio=0.75)
            if cand and auto_fix:
                report.changes.append(SpellcheckChange(txt, cand, "script_unigram", w.start, w.end))
                w.text = cand
                continue

        # 2b. Check script bigrams in case ASR merged 2 words into 1 typo token (e.g. "ตามตรา" -> "ตามมาตรา")
        if script_bigrams and len(txt) >= 5:
            best_bg, best_ratio = _find_best_bigram(txt, script_bigrams)
            if best_bg and best_ratio >= 0.80 and auto_fix:
                fixed = "".join(best_bg)
                report.changes.append(SpellcheckChange(txt, fixed, "script_bigram", w.start, w.end))
                w.text = fixed
                continue

        # 2c. Flag remaining Out-Of-Vocabulary (OOV) Thai words as suspect typos for human/agent review
        suggestion = _find_closest_word(txt, base_vocab, max_dist=1, min_ratio=0.80) if len(txt) >= 4 else None
        report.suspect_oov.append({
            "word": txt,
            "suggestion": suggestion,
            "start": round(w.start, 3),
            "end": round(w.end, 3),
        })

    return report


def _find_best_bigram(pair_str: str, script_bigrams: dict[str, list[str]]) -> tuple[list[str] | None, float]:
    best_bg: list[str] | None = None
    best_ratio = 0.0
    plen = len(pair_str)
    for joined, parts in script_bigrams.items():
        if abs(len(joined) - plen) > 3:
            continue
        ratio = difflib.SequenceMatcher(None, pair_str, joined, autojunk=False).ratio()
        if ratio > best_ratio:
            best_ratio = ratio
            best_bg = parts
    return best_bg, best_ratio


def _find_closest_word(
    word: str,
    vocab: set[str] | frozenset[str],
    max_dist: int = 1,
    min_ratio: float = 0.78,
) -> str | None:
    best_cand: str | None = None
    best_score = (max_dist + 1, 0.0)
    wlen = len(word)
    first_ch = word[0]

    for cand in vocab:
        if abs(len(cand) - wlen) > max_dist:
            continue
        # Require same first consonant for base dictionary speed & precision
        if cand[0] != first_ch and len(vocab) > 500:
            continue
        dist = _levenshtein(word, cand)
        if dist <= max_dist:
            ratio = difflib.SequenceMatcher(None, word, cand, autojunk=False).ratio()
            if ratio >= min_ratio and (dist < best_score[0] or (dist == best_score[0] and ratio > best_score[1])):
                best_score = (dist, ratio)
                best_cand = cand
    return best_cand
