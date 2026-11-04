"""Environment configuration for Nabux Threads MCP Gateway."""
import os
from pathlib import Path


def _int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    return int(raw) if raw else default

APP_NAME = os.environ.get("APP_NAME", "Threads MCP by Nabux").strip() or "Threads MCP by Nabux"
PUBLIC_BASE_URL = os.environ.get("PUBLIC_BASE_URL", "https://threads.nabuxai.com").strip().rstrip("/")
APP_SECRET_KEY = os.environ.get("APP_SECRET_KEY", "").strip()
DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
DB_PATH = Path(os.environ.get("DB_PATH", "") or (DATA_DIR / "threads-mcp.db"))
MCP_HOST = os.environ.get("MCP_HOST", "0.0.0.0")
MCP_PORT = _int("MCP_PORT", 8000)
MCP_PATH = "/mcp"

TH_APP_ID = os.environ.get("TH_APP_ID", "").strip()
TH_APP_SECRET = os.environ.get("TH_APP_SECRET", "").strip()
TH_REDIRECT_URI = os.environ.get("TH_REDIRECT_URI", "").strip() or f"{PUBLIC_BASE_URL}/threads/callback"
TH_GRAPH_BASE = os.environ.get("TH_GRAPH_BASE", "https://graph.threads.net").strip().rstrip("/")
TH_AUTH_URL = os.environ.get("TH_AUTH_URL", "https://threads.net/oauth/authorize").strip()
TH_TOKEN_URL = os.environ.get("TH_TOKEN_URL", "https://graph.threads.net/oauth/access_token").strip()
TH_SCOPES = [s.strip() for s in os.environ.get(
    "TH_SCOPES",
    "threads_basic,threads_content_publish,threads_read_replies,threads_manage_replies,threads_manage_insights,threads_keyword_search,threads_manage_mentions",
).split(",") if s.strip()]

INTERNAL_SERVICE_TOKEN = os.environ.get("INTERNAL_SERVICE_TOKEN", "").strip()
ACCESS_TOKEN_TTL = _int("ACCESS_TOKEN_TTL", 3600)
REFRESH_TOKEN_TTL = _int("REFRESH_TOKEN_TTL", 90 * 24 * 3600)
AUTH_CODE_TTL = _int("AUTH_CODE_TTL", 600)
COOKIE_TTL = _int("COOKIE_TTL", 30 * 24 * 3600)
META_STATE_TTL = _int("META_STATE_TTL", 900)
HTTP_TIMEOUT = float(os.environ.get("HTTP_TIMEOUT", "45") or 45)
TOKEN_REFRESH_INTERVAL = _int("TOKEN_REFRESH_INTERVAL", 12 * 3600)
TOKEN_REFRESH_BEFORE = _int("TOKEN_REFRESH_BEFORE", 7 * 86400)


def validate() -> None:
    problems = []
    if not TH_APP_ID or not TH_APP_SECRET:
        import logging; logging.getLogger(__name__).warning("TH_APP_ID and TH_APP_SECRET are required for OAuth logins.")
    if not PUBLIC_BASE_URL:
        problems.append("PUBLIC_BASE_URL is required.")
    elif not (PUBLIC_BASE_URL.startswith("https://") or PUBLIC_BASE_URL.startswith("http://localhost")):
        problems.append("PUBLIC_BASE_URL must use HTTPS (localhost may use HTTP).")
    if len(APP_SECRET_KEY) < 32:
        problems.append("APP_SECRET_KEY must be at least 32 characters.")
    if not INTERNAL_SERVICE_TOKEN:
        problems.append("INTERNAL_SERVICE_TOKEN is required.")
    if problems:
        raise SystemExit("Configuration errors:\n- " + "\n- ".join(problems))
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
