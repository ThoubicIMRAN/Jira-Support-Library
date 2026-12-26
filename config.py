"""Application configuration.

Loads from environment (and .env in development). All values have safe
defaults for development; production-critical values are validated and
emit warnings (or raise) if misconfigured.
"""

from __future__ import annotations

import json
import logging
import os
import warnings
from pathlib import Path

from dotenv import load_dotenv

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# Environment detection
# --------------------------------------------------------------------------- #
ENV = os.getenv("ENV", "development").strip().lower()
APP_ENV = os.getenv("APP_ENV", ENV).strip().lower()
IS_PRODUCTION = APP_ENV == "production"

if APP_ENV not in {"development", "production", "test"}:
    APP_ENV = "development"


# --------------------------------------------------------------------------- #
# Base directory + .env
# --------------------------------------------------------------------------- #
BASE_DIR = Path(__file__).resolve().parent
_ENV_FILE = BASE_DIR / ".env"
if _ENV_FILE.exists():
    load_dotenv(_ENV_FILE)


# --------------------------------------------------------------------------- #
# Typed env readers
# --------------------------------------------------------------------------- #
def _bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name, "").strip().lower()
    if not raw:
        return default
    if raw in ("1", "true", "t", "yes", "y", "on"):
        return True
    if raw in ("0", "false", "f", "no", "n", "off"):
        return False
    warnings.warn(
        f"{name}={raw!r} is not a boolean; using default {default}.",
        stacklevel=2,
    )
    return default


def _int_env(name: str, default: int, *, min_value: int = 0) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        warnings.warn(
            f"{name}={raw!r} is not an integer; using default {default}.",
            stacklevel=2,
        )
        return default
    return max(min_value, value)


def _csv_env(name: str, *, strip_at: bool = False) -> tuple[str, ...]:
    raw = os.getenv(name, "")
    values = (x.strip().lower() for x in raw.split(","))
    if strip_at:
        values = (v.lstrip("@") for v in values)
    return tuple(v for v in values if v)


# --------------------------------------------------------------------------- #
# App identity
# --------------------------------------------------------------------------- #
APP_NAME = "Jira Support Library"
APP_VERSION = "2.7.0"
APP_BUILD_LABEL = "2026-11-30 · Jira dialog · Compact layout · Link fields"

_raw_root = os.getenv("APP_ROOT_PATH", "").strip().strip("/")
APP_ROOT_PATH = _raw_root
if APP_ROOT_PATH:
    os.environ.setdefault("STREAMLIT_SERVER_BASE_URL_PATH", f"/{APP_ROOT_PATH}")

_default_app_url = "http://localhost:8501" + (
    f"/{APP_ROOT_PATH}" if APP_ROOT_PATH else ""
)
APP_URL = os.getenv("APP_URL", _default_app_url).rstrip("/")


# --------------------------------------------------------------------------- #
# Database
# --------------------------------------------------------------------------- #
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    f"sqlite:///{BASE_DIR / 'data' / 'jira_support_library.db'}",
)

if DATABASE_URL.startswith("sqlite:///"):
    _db_path = Path(DATABASE_URL.removeprefix("sqlite:///"))
    _db_path.parent.mkdir(parents=True, exist_ok=True)


# --------------------------------------------------------------------------- #
# Security
# --------------------------------------------------------------------------- #
_raw_secret = os.getenv("APP_SECRET_KEY", "").strip()
if not _raw_secret:
    if IS_PRODUCTION:
        _raw_secret = "development-only-change-me"
    else:
        warnings.warn(
            "APP_SECRET_KEY is not set; using an insecure development default. "
            "Do not deploy this to production.",
            stacklevel=2,
        )
        _raw_secret = "development-only-change-me"
APP_SECRET_KEY = _raw_secret

# Public "Create an account" screen. Off by default in production (use invitations instead).
ALLOW_SELF_REGISTRATION = _bool_env("ALLOW_SELF_REGISTRATION", not IS_PRODUCTION)
ALLOW_DEFAULT_BOOTSTRAP_ADMIN = _bool_env(
    "ALLOW_DEFAULT_BOOTSTRAP_ADMIN", not IS_PRODUCTION
)
# Required by auth.py — do not remove
BOOTSTRAP_ADMIN_USERNAME = (
    os.getenv("BOOTSTRAP_ADMIN_USERNAME", "admin").strip() or "admin"
)

SESSION_TIMEOUT_MINUTES = _int_env(
    "SESSION_TIMEOUT_MINUTES", 60, min_value=0
)  # 0 = no idle timeout
SESSION_ABSOLUTE_HOURS = _int_env("SESSION_ABSOLUTE_HOURS", 12, min_value=1)
# "Remember me" on the sign-in page: longer absolute lifetime, optional separate idle timeout (0 = none).
REMEMBER_ME_DAYS = _int_env("REMEMBER_ME_DAYS", 30, min_value=1)
REMEMBER_ME_IDLE_TIMEOUT_MINUTES = _int_env("REMEMBER_ME_IDLE_TIMEOUT_MINUTES", 0, min_value=0)

LOGIN_MAX_FAILURES = _int_env("LOGIN_MAX_FAILURES", 5, min_value=1)
LOGIN_LOCK_MINUTES = _int_env("LOGIN_LOCK_MINUTES", 15, min_value=1)
RESET_TOKEN_MINUTES = _int_env("RESET_TOKEN_MINUTES", 60, min_value=1)
INVITATION_TOKEN_HOURS = _int_env("INVITATION_TOKEN_HOURS", 24, min_value=1)


# --------------------------------------------------------------------------- #
# Roles
# --------------------------------------------------------------------------- #
ROLES: tuple[str, ...] = ("superadmin", "admin", "manager", "user")
ROLE_SET: frozenset[str] = frozenset(ROLES)
PRIVILEGED_ROLES: frozenset[str] = frozenset({"superadmin", "admin"})


# --------------------------------------------------------------------------- #
# OAuth — Microsoft
# --------------------------------------------------------------------------- #
MS_CLIENT_ID = os.getenv("MS_CLIENT_ID", "").strip()
MS_CLIENT_SECRET = os.getenv("MS_CLIENT_SECRET", "").strip()
MS_TENANT_ID = os.getenv("MS_TENANT_ID", "organizations").strip()
MS_REDIRECT_URI = os.getenv("MS_REDIRECT_URI", APP_URL).rstrip("/")
MS_ALLOWED_TENANT_IDS = _csv_env("MS_ALLOWED_TENANT_IDS")

_raw_role_map = os.getenv("MS_APP_ROLE_MAP", "").strip()
if _raw_role_map:
    try:
        MS_APP_ROLE_MAP: dict[str, str] = json.loads(_raw_role_map)
    except json.JSONDecodeError:
        warnings.warn("MS_APP_ROLE_MAP is not valid JSON; ignoring.", stacklevel=2)
        MS_APP_ROLE_MAP = {}
else:
    MS_APP_ROLE_MAP = {}

if bool(MS_CLIENT_ID) != bool(MS_CLIENT_SECRET):
    warnings.warn(
        "MS_CLIENT_ID and MS_CLIENT_SECRET must both be set or both be "
        "empty. Microsoft sign-in will be unavailable.",
        stacklevel=2,
    )


# --------------------------------------------------------------------------- #
# OAuth — Google
# --------------------------------------------------------------------------- #
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "").strip()
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
GOOGLE_REDIRECT_URI = os.getenv("GOOGLE_REDIRECT_URI", APP_URL).rstrip("/")

if bool(GOOGLE_CLIENT_ID) != bool(GOOGLE_CLIENT_SECRET):
    warnings.warn(
        "GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET must both be set or "
        "both be empty. Google sign-in will be unavailable.",
        stacklevel=2,
    )


# --------------------------------------------------------------------------- #
# OAuth — common
# --------------------------------------------------------------------------- #
OAUTH_AUTO_CREATE = _bool_env("OAUTH_AUTO_CREATE", True)
OAUTH_ALLOWED_DOMAINS = _csv_env("OAUTH_ALLOWED_DOMAINS", strip_at=True)


# --------------------------------------------------------------------------- #
# Health
# --------------------------------------------------------------------------- #
HEALTH_TOKEN = os.getenv("HEALTH_TOKEN", "").strip()


# --------------------------------------------------------------------------- #
# Backups
# --------------------------------------------------------------------------- #
BACKUP_DIR = str(Path(os.getenv("BACKUP_DIR", str(BASE_DIR / "backups"))).expanduser())
BACKUP_RETENTION_DAYS = _int_env("BACKUP_RETENTION_DAYS", 30, min_value=1)


# --------------------------------------------------------------------------- #
# Startup report
# --------------------------------------------------------------------------- #
def validate_production_settings() -> None:
    if APP_ENV != "production":
        return
    if not APP_SECRET_KEY or APP_SECRET_KEY == "development-only-change-me":
        raise RuntimeError("APP_SECRET_KEY must be set explicitly in production.")
    _fernet = os.getenv("FERNET_KEY", "").strip()
    if not _fernet:
        raise RuntimeError(
            "FERNET_KEY must be set in production (encrypts Jira/SMTP secrets). "
            'Generate: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"'
        )
    if APP_URL.startswith("http://") and "localhost" not in APP_URL:
        warnings.warn(
            "APP_URL is not HTTPS in production — session cookies may lack Secure flag.",
            stacklevel=2,
        )
    if os.getenv("ALLOW_URL_SESSION", "").strip().lower() in ("1", "true", "yes"):
        raise RuntimeError("ALLOW_URL_SESSION must be disabled in production.")
    if os.getenv("ALLOW_SEED_DATA", "").strip().lower() in ("1", "true", "yes"):
        warnings.warn(
            "ALLOW_SEED_DATA is enabled in production — disable after bootstrap.",
            stacklevel=2,
        )
    _db = os.getenv("DATABASE_URL", "") or os.getenv("POSTGRES_PASSWORD", "")
    if "StrongPassword123" in _db or "CHANGE_ME" in _db:
        raise RuntimeError(
            "Default/placeholder database password detected — set a strong POSTGRES_PASSWORD."
        )


def log_config_summary() -> None:
    """Log the effective configuration (no secrets). Call after logging setup."""
    logger.info(
        "Config loaded",
        extra={
            "env": APP_ENV,
            "app_url": APP_URL,
            "root_path": APP_ROOT_PATH or "/",
            "database_backend": DATABASE_URL.split("://", 1)[0],
            "microsoft_oauth": bool(MS_CLIENT_ID and MS_CLIENT_SECRET),
            "google_oauth": bool(GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET),
            "session_timeout_minutes": SESSION_TIMEOUT_MINUTES,
            "oauth_allowed_domains": len(OAUTH_ALLOWED_DOMAINS),
        },
    )


validate_production_settings()

# --------------------------------------------------------------------------- #
# Local AI (Ollama – Docker service hostname "ollama")
# --------------------------------------------------------------------------- #
OLLAMA_BASE = os.getenv("OLLAMA_BASE", "http://ollama:11434").rstrip("/")
OLLAMA_CHAT_MODEL = os.getenv("OLLAMA_CHAT_MODEL", "llama3.2")
OLLAMA_EMBED_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text")
AI_SIMILARITY_THRESHOLD = float(os.getenv("AI_SIMILARITY_THRESHOLD", "0.82"))
AI_REQUEST_TIMEOUT = float(os.getenv("AI_REQUEST_TIMEOUT", "180"))

# --------------------------------------------------------------------------- #
# Jira integration (one site, many projects; per-user credentials)
# --------------------------------------------------------------------------- #
JIRA_ENABLED = _bool_env("JIRA_ENABLED", True)
JIRA_PRODUCT = os.getenv("JIRA_PRODUCT", "cloud").strip().lower()  # cloud | server

# Jira Service Management: statuses that mean "waiting for the customer". Comma separated.
JSM_WAITING_STATUSES = tuple(
    s.strip() for s in os.getenv("JSM_WAITING_STATUSES", "Waiting for customer").split(",") if s.strip()
)

# Reminder window: reminders are only recorded inside this window (local time of the zone).
REMINDER_TIMEZONE = os.getenv("REMINDER_TIMEZONE", "UTC").strip() or "UTC"
REMINDER_START_HOUR = int(os.getenv("REMINDER_START_HOUR", "9"))
REMINDER_END_HOUR = int(os.getenv("REMINDER_END_HOUR", "17"))
# A ticket moved to a Done status needs a resolution note (root cause and fix) before posting.
RESOLUTION_NOTE_REQUIRED = _bool_env("RESOLUTION_NOTE_REQUIRED", True)
if JIRA_PRODUCT not in {"cloud", "server"}:
    JIRA_PRODUCT = "cloud"
JIRA_BASE_URL = os.getenv("JIRA_BASE_URL", "").strip().rstrip("/")
JIRA_REQUEST_TIMEOUT = float(os.getenv("JIRA_REQUEST_TIMEOUT", "30"))
if IS_PRODUCTION and JIRA_BASE_URL and not JIRA_BASE_URL.startswith("https://"):
    logger.warning("JIRA_BASE_URL is not HTTPS; Jira tokens would be sent unencrypted.")

CONFLUENCE_BASE_URL = os.getenv("CONFLUENCE_BASE_URL", "").strip().rstrip("/")
CONFLUENCE_EMAIL = os.getenv("CONFLUENCE_EMAIL", "").strip()
CONFLUENCE_API_TOKEN = os.getenv("CONFLUENCE_API_TOKEN", "").strip()

# --------------------------------------------------------------------------- #
# Safety limits for Jira write operations
# --------------------------------------------------------------------------- #
BULK_MAX_TICKETS = max(1, int(os.getenv("BULK_MAX_TICKETS", "25")))
BULK_DELAY_SECONDS = max(0.0, float(os.getenv("BULK_DELAY_SECONDS", "0.3")))
JIRA_MAX_ATTACHMENT_MB = max(1, int(os.getenv("JIRA_MAX_ATTACHMENT_MB", "10")))

# Background sender (services/outbox_worker.py, run by scripts/run_outbox_worker.py)
OUTBOX_INTERVAL_SECONDS = int(os.getenv("OUTBOX_INTERVAL_SECONDS", "300"))
OUTBOX_MAX_ATTEMPTS = int(os.getenv("OUTBOX_MAX_ATTEMPTS", "3"))
# Satisfaction request after a ticket is resolved: first request now, one reminder next business day.
SATISFACTION_REQUESTS_ENABLED = _bool_env("SATISFACTION_REQUESTS_ENABLED", True)
# A waiting ticket is stale after this many days (or once the nudge cap is reached).
STALE_WAITING_DAYS = int(os.getenv("STALE_WAITING_DAYS", "7"))

# Footer credit shown on every page and on the sign-in page.
APP_FOOTER_OWNER = "Thoubic Imran"
APP_FOOTER_LAB = "TI Labs (Thoubic Imran Labs)"
