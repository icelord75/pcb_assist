#!/usr/bin/env python3
"""Public entry point for src/assist.py."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from src.assist import *  # Preserve existing imports from the project root.

if __name__ == "__main__":
    sys.exit(main())
