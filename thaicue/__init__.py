"""thaicue — Thai subtitle & kinetic captions engine."""

from __future__ import annotations

from pathlib import Path

__version__ = "1.0.0"

PACKAGE_ROOT = Path(__file__).resolve().parent.parent
DICTIONARIES_DIR = PACKAGE_ROOT / "dictionaries"
PRESETS_DIR = PACKAGE_ROOT / "presets"
FONTS_DIR = PACKAGE_ROOT / "fonts"
SFX_DIR = PACKAGE_ROOT / "sfx"
