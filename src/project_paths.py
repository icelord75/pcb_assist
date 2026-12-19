"""Absolute paths anchored to the installation, independent of the working directory."""
from pathlib import Path

SRC = Path(__file__).resolve().parent
ROOT = SRC.parent
NATIVE = ROOT / "native"
ASSETS = ROOT / "assets"
