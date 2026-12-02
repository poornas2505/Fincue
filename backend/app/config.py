"""Application configuration."""
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings."""
    
    # Database
    database_url: str = "postgresql://localhost/beewise"
    
    # Plaid
    plaid_client_id: str
    plaid_secret: str
    plaid_env: str = "sandbox"  # sandbox, development, production
    plaid_products: str = "transactions,investments"
    plaid_redirect_uri: str | None = None
    plaid_webhook_url: str | None = None
    
    # Security
    encryption_key: str  # 32-byte base64 encoded key
    # Older encryption keys, comma-separated, newest first. Only used to read
    # data written before a key rotation. See scripts/rotate_encryption_key.py.
    encryption_key_previous: str = ""
    jwt_secret: str
    # Kept only so an existing .env with JWT_ALGORITHM still loads. It is not
    # used: the algorithm is fixed to HS256 in app/security.py.
    jwt_algorithm: str = "HS256"
    # Session lifetimes. The access token is short; the refresh token is rotated
    # on every use and the whole session ends refresh_token_days after sign-in.
    access_token_minutes: int = 30
    refresh_token_days: int = 7

    @field_validator("jwt_secret")
    @classmethod
    def _jwt_secret_is_long_enough(cls, value: str) -> str:
        if len(value.encode("utf-8")) < 32:
            raise ValueError(
                "JWT_SECRET must be at least 32 bytes. "
                "Generate one with: python3 scripts/generate_keys.py"
            )
        return value
    
    # Redis/Celery
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"

    # Request rate limits on sign-in, sync and webhooks. Counted in Redis, or in
    # the API process when Redis is unreachable.
    rate_limit_enabled: bool = True
    
    # Feature Flags
    enable_investments: bool = True
    enable_recurring: bool = True
    dry_run_link: bool = False
    
    # App
    app_name: str = "BeeWise"
    debug: bool = False
    # Admin: comma-separated emails allowed to access /admin (set in .env only, never commit)
    admin_emails: str = ""
    
    # OpenAI (for transaction categorization only)
    openai_api_key: str | None = None
    openai_model: str = "gpt-6-luna"
    # Off by default: when on, merchant names and descriptions of transactions
    # that no built-in rule matches are sent to OpenAI.
    enable_ai_categorization: bool = False

    # Local model for the finance health note. Runs on this computer through Ollama.
    ollama_base_url: str = "http://127.0.0.1:11434"
    # Same weights as qwen3:30b-a3b, with the thinking block closed so it answers directly.
    ollama_model: str = "beewise-health"
    
    # Google OAuth
    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_redirect_uri: str = "http://localhost:8000/auth/google/callback"
    
    # Alpha Vantage API
    alpha_vantage_api_key: str | None = None
    
    # Finnhub API
    finnhub_api_key: str | None = None
    
    # Polygon.io API
    polygon_api_key: str | None = None
    
    # Zillow API
    zillow_api_key: str | None = None
    
    # Email (SMTP)
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from_email: str | None = None
    smtp_from_name: str = "BeeWise"
    smtp_use_tls: bool = True
    frontend_url: str = "http://localhost:3000"  # For invitation links
    # Extra browser origins allowed to call the API, comma-separated, for example
    # http://192.168.1.20:3000,http://192.168.1.20:3001. Localhost and
    # FRONTEND_URL are always allowed. Wildcards are not accepted.
    allowed_origins: str = ""
    # Set by ./start.sh when BEEWISE_HOST shares the app over plain HTTP: this
    # computer's own network address on the two app ports. Not for .env.
    beewise_lan_origins: str = ""
    
    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False)


settings = Settings()

