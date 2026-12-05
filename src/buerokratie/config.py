"""Single source of truth for tunable constants.

Keep this file dependency-free — anything that imports it should not pull
heavy modules in turn.

The LLM settings default to a local LM Studio server but every value can be
overridden with an environment variable (``BK_LLM_*``), so the same code can
point at any OpenAI-compatible backend without edits.
"""
import os
import secrets
from pathlib import Path

# repo-relative paths
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
RULES_DIR = PROJECT_ROOT / "rules"
DEMO_DIR = PROJECT_ROOT / "demo"

# Accounts (user credentials + saved profiles). SQLite file; override the
# path in Docker to point at a mounted volume so it survives restarts.
DB_PATH = os.getenv("BK_DB_PATH", str(PROJECT_ROOT / "buerokratie.db"))
# Signs the session cookie. Set BK_SECRET_KEY on any deployed instance. Without
# it (or if it is empty) a random key is generated, so logins end on restart.
SECRET_KEY = os.getenv("BK_SECRET_KEY") or secrets.token_hex(32)
# Marks the session cookie Secure (HTTPS-only). Off by default so local dev
# over plain http:// still works — a Secure cookie is silently dropped by
# the browser over non-HTTPS. Set BK_SECURE_COOKIES=1 on any instance that's
# actually served over HTTPS (e.g. behind Render/Cloudflare).
SECURE_COOKIES = os.getenv("BK_SECURE_COOKIES", "0") in ("1", "true", "True")

# largest request (all files together) the web server accepts
MAX_UPLOAD_MB = 32

# LLM backend (OpenAI-compatible). Defaults target a local LM Studio server.
LLM_BASE_URL = os.getenv("BK_LLM_BASE_URL", "http://localhost:1234/v1")
# LM Studio extension endpoint used only for the context-length check below.
LLM_MODELS_URL = os.getenv("BK_LLM_MODELS_URL", "http://localhost:1234/api/v0/models")
LLM_MODEL = os.getenv("BK_LLM_MODEL", "google/gemma-4-e4b")
LLM_API_KEY = os.getenv("BK_LLM_API_KEY", "lm-studio")  # dummy; LM Studio ignores it

# the model must be loaded at >= this context length (batching assumes it)
LLM_CONTEXT_WINDOW = int(os.getenv("BK_LLM_CONTEXT_WINDOW", "8192"))

# Verify the loaded context length via LM Studio's /api/v0/models endpoint
# before the first real call. This is LM Studio-specific; set
# BK_LLM_VERIFY_CONTEXT=0 when pointing at another OpenAI-compatible backend.
LLM_VERIFY_CONTEXT = os.getenv("BK_LLM_VERIFY_CONTEXT", "1") not in ("0", "false", "False", "")

# fields per single LLM call (see docs/design-decisions.md #15)
LLM_BATCH_SIZE = int(os.getenv("BK_LLM_BATCH_SIZE", "5"))

# response cap per batch (tokens); leaves headroom inside the context window
LLM_MAX_RESPONSE_TOKENS = int(os.getenv("BK_LLM_MAX_RESPONSE_TOKENS", "1024"))

# deterministic sampling for reproducibility in the PoC
LLM_TEMPERATURE = float(os.getenv("BK_LLM_TEMPERATURE", "0.0"))
