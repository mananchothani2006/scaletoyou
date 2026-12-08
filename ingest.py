#!/usr/bin/env python3
"""Convenience top-level entry point: `python ingest.py <song_file>`."""

from __future__ import annotations

import sys
from pathlib import Path

# Allow running directly without editable install if desired
_BACKEND_DIR = Path(__file__).resolve().parent / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from scaletoyou.ingest import main

if __name__ == "__main__":
    raise SystemExit(main())
