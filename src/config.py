"""Settings shared by the app, the seeding script and the evaluation."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / "data"
DB_PATH = Path(os.getenv("DESK_DB_PATH", DATA_DIR / "desk.sqlite"))
CACHE_PATH = DATA_DIR / "embedding_cache.sqlite"

# The only AI model in the product. Both values come from the event email.
API_URL = os.getenv("BHARATGEN_API_URL", "")
API_KEY = os.getenv("BHARATGEN_API_KEY", "")
MODEL = "param2-embedding"
DIM = 1024

# What each complaint is embedded for. Reference texts are embedded with no instruction.
ROUTING_INSTRUCTION = "Retrieve text based on user query."
INCIDENT_INSTRUCTION = "Retrieve citizen complaints that report the same incident at the same place"

# Chosen on the development split by evaluation/run_eval.py (see evaluation/RESULTS.md).
REVIEW_MARGIN = 0.02        # top two departments closer than this: an officer checks the routing
MIN_MATCH = 0.60            # best catalogue match below this: nothing fits well, an officer checks
DUPLICATE_THRESHOLD = 0.81  # incident similarity at or above this, in the same ward: a repeat
URGENT_THRESHOLD = 0.59     # similarity to an urgent signal at or above this: flagged urgent

MAX_TEXT_CHARS = 4000
