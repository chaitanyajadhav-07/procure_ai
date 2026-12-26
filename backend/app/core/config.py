"""Application configuration loaded from environment variables."""

from __future__ import annotations

import hashlib
import hmac
import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[3]
# Never load local .env in production or when explicitly disabled (e.g. isolated tests).
if os.getenv("APP_ENV", "").strip().lower() != "production" and os.getenv("PROCUREAI_NO_DOTENV", "").strip().lower() not in {"1", "true", "yes"}:
    load_dotenv(PROJECT_ROOT / ".env")

DEFAULT_DEV_JWT_SECRET = "procureai-dev-secret-change-in-production-9f8e7d6c5b4a"


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


class Settings:
    """Centralized application settings."""

    def __init__(self) -> None:
        self.project_root: Path = PROJECT_ROOT
        self.app_name: str = "ProcureAI"
        self.app_version: str = "1.1.0"
        self.app_env: str = os.getenv("APP_ENV", "development").lower()

        # TrueForge Harness
        self.trueforge_base_url: str = os.getenv("TRUEFORGE_BASE_URL", "http://localhost:8790").rstrip("/")
        self.trueforge_api_key: str = os.getenv("TRUEFORGE_API_KEY", "")
        self.trueforge_model_provider: str = os.getenv("TRUEFORGE_MODEL_PROVIDER", "google-gemini")
        self.trueforge_model_id: str = os.getenv("TRUEFORGE_MODEL_ID", "gemini-3.5-flash")
        self.trueforge_model_name: str = os.getenv("TRUEFORGE_MODEL_NAME", "gemini-3-5-flash")
        self.trueforge_model_api_key: str = os.getenv("TRUEFORGE_MODEL_API_KEY", "")
        self.trueforge_custom_base_url: str = os.getenv("TRUEFORGE_CUSTOM_BASE_URL", "")
        self.daytona_api_key: str = os.getenv("DAYTONA_API_KEY", "")
        self.zep_api_key: str = os.getenv("ZEP_API_KEY", "")

        # Backend Server (Render sets PORT; local uses BACKEND_PORT)
        self.backend_host: str = os.getenv("BACKEND_HOST", "0.0.0.0")
        self.backend_port: int = int(os.getenv("PORT") or os.getenv("BACKEND_PORT", "8000"))

        # Multi-Provider LLM Failover Router
        self.llm_router_targets_json: str = os.getenv("LLM_ROUTER_TARGETS", "")
        self.gemini_api_keys: str = os.getenv("GEMINI_API_KEYS", "")
        self.groq_api_keys: str = os.getenv("GROQ_API_KEYS", "")
        self.openrouter_api_keys: str = os.getenv("OPENROUTER_API_KEYS", "")
        self.freeai_api_keys: str = os.getenv("FREEAI_API_KEYS", "")
        self.openai_api_keys: str = os.getenv("OPENAI_API_KEYS", "")
        self.freeai_model_id: str = os.getenv("FREEAI_MODEL_ID", "cheaperinference/toolcall")
        self.groq_model_id: str = os.getenv("GROQ_MODEL_ID", "llama-3.3-70b-versatile")
        self.openrouter_model_id: str = os.getenv("OPENROUTER_MODEL_ID", "openrouter/free")
        self.gemini_openai_model_id: str = os.getenv("GEMINI_OPENAI_MODEL_ID", "gemini-2.5-flash")
        self.openai_model_id: str = os.getenv("OPENAI_MODEL_ID", "gpt-4o-mini")

        raw_db_url = os.getenv("DATABASE_URL", f"sqlite:///{(PROJECT_ROOT / 'data' / 'procureai.db').as_posix()}")
        if raw_db_url.startswith("sqlite:///./"):
            rel_path = raw_db_url.replace("sqlite:///./", "", 1)
            raw_db_url = f"sqlite:///{(PROJECT_ROOT / rel_path).as_posix()}"
        self.database_url: str = raw_db_url

        # Security
        self.jwt_secret_key: str = os.getenv("JWT_SECRET_KEY", DEFAULT_DEV_JWT_SECRET)
        self.jwt_algorithm: str = os.getenv("JWT_ALGORITHM", "HS256")
        self.jwt_issuer: str = os.getenv("JWT_ISSUER", "procureai-api")
        self.jwt_audience: str = os.getenv("JWT_AUDIENCE", "procureai-client")
        self.jwt_expire_minutes: int = int(os.getenv("JWT_EXPIRE_MINUTES", "720"))
        self.cors_origins: list[str] = [
            o.strip()
            for o in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
            if o.strip()
        ]
        render_url = os.getenv("RENDER_EXTERNAL_URL", "").strip()
        if render_url and render_url not in self.cors_origins:
            self.cors_origins.append(render_url)
        explicit_router_token = os.getenv("LLM_ROUTER_TOKEN", "").strip()
        self.llm_router_token: str = explicit_router_token or hmac.new(
            self.jwt_secret_key.encode("utf-8"),
            b"procureai-llm-router-v1",
            hashlib.sha256,
        ).hexdigest()
        self.llm_router_base_url: str = os.getenv(
            "LLM_ROUTER_BASE_URL",
            f"http://127.0.0.1:{self.backend_port}/api/llm/v1",
        ).rstrip("/")

        # Custom MCP Server
        self.mcp_server_host: str = os.getenv("MCP_SERVER_HOST", "127.0.0.1")
        self.mcp_server_port: int = int(os.getenv("MCP_SERVER_PORT", "8001"))
        self.mcp_server_url: str = os.getenv("MCP_SERVER_URL", "http://127.0.0.1:8001/mcp")
        self.mcp_server_name: str = os.getenv("MCP_SERVER_NAME", "procureai-mcp")
        self.mcp_auth_token: str = os.getenv("MCP_AUTH_TOKEN", "")

        # Storage
        upload_dir_raw = os.getenv("UPLOAD_DIR", "./data/quotations")
        self.upload_dir: Path = (
            (PROJECT_ROOT / upload_dir_raw) if not Path(upload_dir_raw).is_absolute() else Path(upload_dir_raw)
        )
        reports_dir_raw = os.getenv("REPORTS_DIR", "./reports")
        self.reports_dir: Path = (
            (PROJECT_ROOT / reports_dir_raw) if not Path(reports_dir_raw).is_absolute() else Path(reports_dir_raw)
        )
        self.max_upload_size_mb: int = int(os.getenv("MAX_UPLOAD_SIZE_MB", "10"))

        # Account / access policy
        is_prod = self.app_env == "production"
        self.allow_public_registration: bool = _env_bool("ALLOW_PUBLIC_REGISTRATION", True)
        # Demo accounts are on by default in development, off by default in production.
        self.allow_demo_users: bool = _env_bool("ALLOW_DEMO_USERS", not is_prod)
        self.demo_admin_password: str = os.getenv("DEMO_ADMIN_PASSWORD", "")
        self.demo_officer_password: str = os.getenv("DEMO_OFFICER_PASSWORD", "")
        self.demo_viewer_password: str = os.getenv("DEMO_VIEWER_PASSWORD", "")
        self.min_password_length: int = int(os.getenv("MIN_PASSWORD_LENGTH", "8"))
        self.login_max_failures: int = int(os.getenv("LOGIN_MAX_FAILURES", "5"))
        self.login_lockout_seconds: int = int(os.getenv("LOGIN_LOCKOUT_SECONDS", "900"))
        # Separation of duties: a Procurement Officer may not approve a request they created.
        self.enforce_separation_of_duties: bool = _env_bool("ENFORCE_SEPARATION_OF_DUTIES", is_prod)

        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        (PROJECT_ROOT / "data").mkdir(parents=True, exist_ok=True)

    def validate_production_security(self) -> None:
        """Fail fast in production if insecure default JWT secrets are active."""
        if self.app_env == "production":
            if self.jwt_secret_key == DEFAULT_DEV_JWT_SECRET or len(self.jwt_secret_key) < 32:
                raise RuntimeError(
                    "Production startup blocked: JWT_SECRET_KEY must be a non-default secret of >= 32 characters."
                )
            if self.allow_demo_users and not (
                self.demo_admin_password and self.demo_officer_password and self.demo_viewer_password
            ):
                raise RuntimeError(
                    "Production startup blocked: ALLOW_DEMO_USERS=true requires DEMO_ADMIN_PASSWORD, "
                    "DEMO_OFFICER_PASSWORD and DEMO_VIEWER_PASSWORD to be set (no well-known default passwords)."
                )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
