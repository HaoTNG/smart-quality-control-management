"""Configuration and constants for librfid_api backend."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
LIBRARY_PATH = ROOT / "build" / "librfid_api.so"

# C ABI Status Codes
READER_NOT_FOUND = 2
TRANSPORT_FAILED = 4
TIMEOUT = 5
