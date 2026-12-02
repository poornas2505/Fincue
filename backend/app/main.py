"""FastAPI application main entry point."""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routers import auth, link, sync, webhooks, accounts, exports, properties, admin, collaborators  # , drive  # Uncomment when enabling Save to Drive

app = FastAPI(
    title=settings.app_name,
    debug=settings.debug,
    version="0.1.0"
)

# Localhost stays allowed. Other computers on a home network may use the LAN address.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://localhost:3001",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:3001",
    ],
    allow_origin_regex=(
        r"^http://(?:10(?:\.\d{1,3}){3}|192\.168(?:\.\d{1,3}){2}"
        r"|172\.(?:1[6-9]|2\d|3[0-1])(?:\.\d{1,3}){2}):(?:3000|3001)$"
    ),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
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

