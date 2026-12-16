import os
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
DATA = Path(os.getenv("DATA_DIR", ROOT / "data"))
STORE_PORT = int(os.getenv("STORE_PORT", "4174"))
ORIGIN = os.getenv("PUBLIC_STORE", f"http://127.0.0.1:{STORE_PORT}").rstrip("/")
MODEL_KEY = os.getenv("MODEL_KEY", "")
MODEL_BASE = os.getenv("MODEL_BASE", "https://api.openai.com/v1").rstrip("/")
MODEL_NAME = os.getenv("MODEL_NAME", "gpt-4.1-mini")


def event(source, *parts):
    # One write per event keeps concurrent HTTP and worker log lines intact.
    sys.stdout.write(f"[{source}] " + " ".join(map(str, parts)) + "\n")
    sys.stdout.flush()
