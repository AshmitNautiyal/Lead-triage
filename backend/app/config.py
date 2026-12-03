"""All settings are read from environment variables, so no secret lives in the code."""
import os

from dotenv import load_dotenv

load_dotenv()

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "")
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "*").split(",")

MAX_TEXT_CHARS = 5000
MAX_CSV_BYTES = 1_000_000
MAX_CSV_ROWS = 100
BATCH_CONCURRENCY = 2
ROW_ATTEMPTS = 3          # first try plus two repeats
LLM_MIN_INTERVAL = 2.5   # seconds between LLM calls
HTTP_TIMEOUT = 5.0
