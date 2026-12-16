import os
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
DATA = Path(os.getenv("DATA_DIR", ROOT / "data"))
STORE_PORT = int(os.getenv("STORE_PORT", os.getenv("OBJECT_PORT", "4274")))
ORIGIN = os.getenv("PUBLIC_STORE", f"http://127.0.0.1:{STORE_PORT}").rstrip("/")
MODEL_KEY = os.getenv("DEEPSEEK_API_KEY") or os.getenv("MODEL_KEY", "")
MODEL_BASE = os.getenv("MODEL_BASE", "https://api.deepseek.com").rstrip("/")
MODEL_NAME = os.getenv("MODEL_NAME", "deepseek-flash")


def event(source, *parts):
    # One write per event keeps concurrent HTTP and worker log lines intact.
    sys.stdout.write(f"[{source}] " + " ".join(map(str, parts)) + "\n")
    sys.stdout.flush()

MODEL_API = os.getenv("MODEL_API", "chat")
VISION = os.getenv("MODEL_VISION", "0") == "1"
INPUT_RATE = os.getenv("INPUT_USD_PER_M", "")
OUTPUT_RATE = os.getenv("OUTPUT_USD_PER_M", "")
QA_DIR = os.getenv("QA_DIR", "")
