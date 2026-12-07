"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(PROJECT_ROOT / ".env")

DEFAULT_DEV_JWT_SECRET = "procureai-dev-secret-change-in-production-9f8e7d6c5b4a"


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

        # Backend Server
        self.backend_host: str = os.getenv("BACKEND_HOST", "0.0.0.0")
        self.backend_port: int = int(os.getenv("BACKEND_PORT", "8000"))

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


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
