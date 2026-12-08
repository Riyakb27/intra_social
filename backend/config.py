"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


@dataclass
class Settings:
    """Runtime settings for IntraSocial backend."""

    app_name: str = os.getenv("APP_NAME", "IntraSocial")
    database_path: str = os.getenv("DATABASE_PATH", str(BASE_DIR / "intrasocial.db"))
    secret_key: str = os.getenv("SECRET_KEY", "dev-lan-secret-change-in-env-file-please")
    session_ttl_hours: int = int(os.getenv("SESSION_TTL_HOURS", "24"))
    backend_host: str = os.getenv("BACKEND_HOST", "0.0.0.0")
    backend_port: int = int(os.getenv("BACKEND_PORT", "8000"))
    ssl_cert_file: str = os.getenv("SSL_CERT_FILE", str(BASE_DIR / "certs" / "cert.pem"))
    ssl_key_file: str = os.getenv("SSL_KEY_FILE", str(BASE_DIR / "certs" / "key.pem"))


settings = Settings()
