#!/usr/bin/env python3
"""Entrypoint wrapper for the thaicue CLI."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from thaicue.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
