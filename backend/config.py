"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_csv(value: str | None, default: list[str]) -> list[str]:
    if value is None:
        return default
    return [item.strip().lower() for item in value.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    app_name: str = "Capital — Gestão Patrimonial"
    gcp_project: str = field(
        default_factory=lambda: os.getenv("GCP_PROJECT", "annular-haven-371112")
    )
    # "firestore" (Google Cloud Firestore / Emulator) or "local" (file-backed NoSQL doc store)
    db_backend: str = field(
        default_factory=lambda: os.getenv("DB_BACKEND", "auto").strip().lower()
    )
    local_data_dir: Path = field(
        default_factory=lambda: Path(
            os.getenv("LOCAL_DATA_DIR", str(BASE_DIR / "data" / "firestore_local"))
        )
    )
    firestore_database: str = field(
        default_factory=lambda: os.getenv("FIRESTORE_DATABASE", "(default)")
    )

    # Authentication (Google Identity Services / OAuth2 ID Tokens)
    google_client_id: str = field(
        default_factory=lambda: os.getenv("GOOGLE_CLIENT_ID", "").strip()
    )
    # Empty list allows any verified Google account (auto-created in `users` on first login).
    # Set ALLOWED_EMAILS="a@gmail.com,b@gmail.com" to restrict to specific accounts.
    allowed_emails: list[str] = field(
        default_factory=lambda: _parse_csv(os.getenv("ALLOWED_EMAILS"), default=[])
    )
    default_owner_email: str = field(
        default_factory=lambda: os.getenv(
            "DEFAULT_OWNER_EMAIL", "viniciusmayer@gmail.com"
        )
        .strip()
        .lower()
    )
    session_secret: str = field(
        default_factory=lambda: os.getenv("SESSION_SECRET")
        or _load_or_create_local_secret(BASE_DIR / "data" / ".session_secret")
    )
    session_ttl_hours: int = field(
        default_factory=lambda: int(os.getenv("SESSION_TTL_HOURS", "168"))
    )
    dev_auth_bypass: bool = field(
        default_factory=lambda: _parse_bool(
            os.getenv("DEV_AUTH_BYPASS"),
            default=not bool(os.getenv("GOOGLE_CLIENT_ID", "").strip()),
        )
    )
    cookie_secure: bool = field(
        default_factory=lambda: _parse_bool(os.getenv("COOKIE_SECURE"), default=False)
    )

    # Portfolio defaults
    birth_year: int = field(
        default_factory=lambda: int(os.getenv("PORTFOLIO_BIRTH_YEAR", "1984"))
    )
    currency: str = "BRL"


def _load_or_create_local_secret(secret_path: Path) -> str:
    try:
        secret_path.parent.mkdir(parents=True, exist_ok=True)
        if secret_path.exists():
            val = secret_path.read_text(encoding="utf-8").strip()
            if len(val) >= 32:
                return val
        val = secrets.token_urlsafe(48)
        secret_path.write_text(val, encoding="utf-8")
        return val
    except OSError:
        return secrets.token_urlsafe(48)


settings = Settings()
