"""Environment-backed settings, including seller company details."""

from decimal import Decimal
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Process configuration loaded from the environment and an optional ``.env`` file."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Invox"
    app_env: str = "development"
    log_level: str = "INFO"
    port: int = 7860

    database_url: str = "postgresql+asyncpg://invox:invox@localhost:5432/invox"

    basic_auth_username: str = "admin"
    basic_auth_password: str = "change-me"
    jwt_secret: str = "change-me"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60

    company_name: str = ""
    company_address: str = ""
    company_gstin: str = ""
    company_state_code: str = ""
    company_bank_name: str = ""
    company_bank_account: str = ""
    company_bank_ifsc: str = ""
    company_bank_branch: str = ""
    company_signatory: str = ""

    r2_account_id: str = ""
    r2_access_key_id: str = ""
    r2_secret_access_key: str = ""
    r2_bucket: str = "invox"
    r2_endpoint_url: str = "http://localhost:9000"
    r2_region: str = "auto"
    pdflatex_timeout_seconds: float = 30
    allowed_gst_rates: tuple[Decimal, ...] = (
        Decimal("0"),
        Decimal("0.25"),
        Decimal("3"),
        Decimal("5"),
        Decimal("18"),
        Decimal("40"),
    )
    round_off_to_rupee: bool = True


@lru_cache
def get_settings() -> Settings:
    """Return the cached settings instance."""
    return Settings()
