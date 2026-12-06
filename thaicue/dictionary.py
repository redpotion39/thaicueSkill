"""3-layer Thai dictionary loader (PyThaiNLP + Global Skill + Project Override)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pythainlp.corpus.common import thai_words
from pythainlp.util import Trie

from thaicue import DICTIONARIES_DIR


@dataclass
class ThaiDictionaryBundle:
    """Merged 3-layer Thai dictionary, replacements, protected phrases, and emoji/SFX rules."""

    trie: Trie
    custom_words: set[str] = field(default_factory=set)
    replacements: dict[str, str] = field(default_factory=dict)
    protected_phrases: list[str] = field(default_factory=list)
    emoji_rules: list[dict[str, Any]] = field(default_factory=list)
    emphasis_patterns: list[re.Pattern[str]] = field(default_factory=list)
    emphasis_keywords: set[str] = field(default_factory=set)

    def apply_replacements(self, text: str) -> str:
        """Apply STT canonical replacements longest-first without corrupting substrings."""
        if not self.replacements or not text:
            return text
        result = text
        for src in sorted(self.replacements.keys(), key=len, reverse=True):
            dst = self.replacements[src]
            if src in result:
                result = result.replace(src, dst)
        return result


def _read_word_list(path: Path | None) -> list[str]:
    if not path or not path.is_file():
        return []
    words: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line and not line.startswith("#"):
            words.append(line)
    return words


def _read_json(path: Path | None) -> dict[str, Any]:
    if not path or not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def load_dictionary(
    project_dict_dir: Path | None = None,
    extra_custom_words: list[str] | None = None,
    extra_custom_dict_file: Path | None = None,
    extra_replacements_file: Path | None = None,
    extra_protected_file: Path | None = None,
    extra_emoji_rules_file: Path | None = None,
) -> ThaiDictionaryBundle:
    """Load and merge all 3 dictionary layers."""
    # Layer 1: PyThaiNLP base Thai dictionary
    base_words: set[str] = set(thai_words())

    # Layer 2: Global skill dictionaries
    global_custom = _read_word_list(DICTIONARIES_DIR / "custom_words.txt")
    global_repl = _read_json(DICTIONARIES_DIR / "replacements.json")
    global_protected = _read_word_list(DICTIONARIES_DIR / "protected_phrases.txt")
    global_emoji_cfg = _read_json(DICTIONARIES_DIR / "emoji_sfx_rules.json")

    # Layer 3: Project-level overrides
    proj_custom: list[str] = []
    proj_repl: dict[str, str] = {}
    proj_protected: list[str] = []
    proj_emoji_cfg: dict[str, Any] = {}

    if project_dict_dir and project_dict_dir.is_dir():
        proj_custom.extend(_read_word_list(project_dict_dir / "custom_words.txt"))
        proj_repl.update(_read_json(project_dict_dir / "replacements.json"))
        proj_protected.extend(_read_word_list(project_dict_dir / "protected_phrases.txt"))
        proj_emoji_cfg = _read_json(project_dict_dir / "emoji_sfx_rules.json")

    if extra_custom_dict_file:
        proj_custom.extend(_read_word_list(extra_custom_dict_file))
    if extra_custom_words:
        proj_custom.extend(w.strip() for w in extra_custom_words if w.strip())
    if extra_replacements_file:
        proj_repl.update(_read_json(extra_replacements_file))
    if extra_protected_file:
        proj_protected.extend(_read_word_list(extra_protected_file))
    if extra_emoji_rules_file:
        proj_emoji_cfg = _read_json(extra_emoji_rules_file)

    merged_custom = set(global_custom) | set(proj_custom)
    merged_repl = {**global_repl, **proj_repl}
    merged_protected = list(dict.fromkeys(proj_protected + global_protected))
    # Sort protected phrases longest-first so compound phrases match before sub-phrases
    merged_protected.sort(key=len, reverse=True)

    # Also register replacement targets and protected phrases into the Trie so tokenizer respects them
    trie_words = base_words | merged_custom | set(merged_repl.values())
    for phrase in merged_protected:
        if " " not in phrase:
            trie_words.add(phrase)
    trie = Trie(trie_words)

    emoji_rules = list(global_emoji_cfg.get("emoji_rules", []))
    if proj_emoji_cfg.get("emoji_rules"):
        emoji_rules = list(proj_emoji_cfg["emoji_rules"]) + emoji_rules

    raw_patterns = list(global_emoji_cfg.get("emphasis_patterns", [])) + list(
        proj_emoji_cfg.get("emphasis_patterns", [])
    )
    emphasis_patterns = [re.compile(p) for p in raw_patterns]

    emphasis_keywords = set(global_emoji_cfg.get("emphasis_keywords", [])) | set(
        proj_emoji_cfg.get("emphasis_keywords", [])
    )

    return ThaiDictionaryBundle(
        trie=trie,
        custom_words=merged_custom,
        replacements=merged_repl,
        protected_phrases=merged_protected,
        emoji_rules=emoji_rules,
        emphasis_patterns=emphasis_patterns,
        emphasis_keywords=emphasis_keywords,
    )
