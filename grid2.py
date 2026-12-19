#!/usr/bin/env python3
"""Public entry point for src/grid2.py."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from src.grid2 import *  # Preserve existing imports from the project root.

if __name__ == "__main__":
    sys.exit(main())
