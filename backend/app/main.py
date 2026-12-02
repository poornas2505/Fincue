"""FastAPI application main entry point."""
import logging
from urllib.parse import urlsplit

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routers import auth, link, sync, webhooks, accounts, exports, properties, admin, collaborators  # , drive  # Uncomment when enabling Save to Drive

app = FastAPI(
    title=settings.app_name,
    debug=settings.debug,
    version="0.1.0"
)

logger = logging.getLogger(__name__)

LOCAL_ORIGINS = [
    "http://localhost:3000",
    "http://localhost:3001",
    "http://127.0.0.1:3000",
    "http://127.0.0.1:3001",
]


def _normalize_origin(value: str) -> str | None:
    """Return scheme://host[:port] for a URL, or None when it is not an origin."""
    value = value.strip()
    if not value:
        return None
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.hostname or "*" in value:
        logger.warning("Ignoring origin %r: expected a full http(s) origin, no wildcards", value)
        return None
    return f"{parts.scheme}://{parts.netloc}"


def cors_allowed_origins(frontend_url: str, allowed_origins: str) -> list[str]:
    """
    Exact list of browser origins that may call the API.

    Localhost on the two app ports, FRONTEND_URL, and anything listed in
    ALLOWED_ORIGINS. There is no pattern match: an address on the local
    network is allowed only when it is named.
    """
    origins = list(LOCAL_ORIGINS)
    for candidate in [frontend_url, *allowed_origins.split(",")]:
        origin = _normalize_origin(candidate or "")
        if origin and origin not in origins:
            origins.append(origin)
    return origins


app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_allowed_origins(
        settings.frontend_url,
        f"{settings.allowed_origins},{settings.beewise_lan_origins}",
    ),
    allow_credentials=True,
    # Only what the two frontends send.
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

# Include routers
app.include_router(auth.router)
app.include_router(link.router)
app.include_router(sync.router)
app.include_router(webhooks.router)
app.include_router(accounts.router)
app.include_router(exports.router)
app.include_router(properties.router)
app.include_router(admin.router)
app.include_router(collaborators.router)
# app.include_router(drive.router)  # Uncomment when enabling Save to Drive


@app.on_event("startup")
def _start_hourly_finance_review():
    """Read the full finance catalog once an hour and store the model's note."""
    from app.services.finance_review import start_hourly_reviews

    start_hourly_reviews()


@app.get("/")
def root():
    """Health check."""
    return {"status": "ok", "app": settings.app_name}


@app.get("/health")
def health():
    """Detailed health check."""
    return {
        "status": "healthy",
        "plaid_env": settings.plaid_env,
        "features": {
            "investments": settings.enable_investments,
            "recurring": settings.enable_recurring
        }
    }

