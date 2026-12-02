"""Hourly reading of the full finance catalog.

The backend process runs one review per user about once an hour. The note is
stored so the Overview page can show what the model said.
"""
import logging
import threading
import time
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal, engine
from app.models import Account, FinanceReview, Item
from app.services.finance_catalog import build_finance_catalog
from app.services.finance_health import _call_ollama

logger = logging.getLogger(__name__)

_INTERVAL = timedelta(hours=1)
_REPLY_TOKENS = 900
_started = False
_lock = threading.Lock()


def ensure_review_table() -> None:
    FinanceReview.__table__.create(bind=engine, checkfirst=True)


def latest_review(db: Session, user_id) -> FinanceReview | None:
    ensure_review_table()
    return (
        db.query(FinanceReview)
        .filter(FinanceReview.user_id == user_id)
        .order_by(FinanceReview.created_at.desc())
        .first()
    )


def _context_size(catalog: str) -> int:
    estimate = (len(catalog) // 3) + _REPLY_TOKENS + 256
    size = 4096
    while size < estimate and size < 16384:
        size *= 2
    return size


def _users_with_accounts(db: Session):
    return [
        user_id
        for (user_id,) in (
            db.query(Item.user_id)
            .join(Account, Account.item_id == Item.id)
            .filter(Account.is_active == True)
            .distinct()
            .all()
        )
    ]


def run_review(db: Session, user_id) -> FinanceReview:
    """Send the whole catalog and store the note. Raises if the model fails."""
    catalog = build_finance_catalog(db, user_id)
    prompt = (
        "You are a personal-finance reviewer. Use only the catalog below. "
        "Do not invent accounts, charges, merchants, or amounts. "
        "If a section has no data, leave it out. "
        "Write only what is important. Skip anything ordinary. "
        "A point may be a caution, something that is going well, or a change worth making. "
        "Include a kind only when it matters. "
        "The newest month is incomplete. Use the earlier months as the trend, "
        "and judge that month by its pace rather than by treating its partial total as a full month. "
        "Plain sentences. No headings and no fixed sections."
    )
    assessment = _call_ollama(
        [
            {"role": "system", "content": prompt},
            {"role": "user", "content": catalog},
        ],
        num_predict=_REPLY_TOKENS,
        failure_detail="The local model could not write a review.",
        timeout=600,
        num_ctx=_context_size(catalog),
    )
    if not assessment:
        raise HTTPException(status_code=503, detail="The local model returned an empty review.")
    review = FinanceReview(
        user_id=user_id,
        created_at=datetime.utcnow(),
        model=settings.ollama_model,
        assessment=assessment,
        catalog_chars=len(catalog),
    )
    db.add(review)
    db.commit()
    db.refresh(review)
    return review


def run_due_reviews() -> int:
    """Review each user whose latest note is more than an hour old."""
    ensure_review_table()
    db = SessionLocal()
    written = 0
    try:
        now = datetime.utcnow()
        for user_id in _users_with_accounts(db):
            current = latest_review(db, user_id)
            if current is not None and now - current.created_at < _INTERVAL:
                continue
            try:
                review = run_review(db, user_id)
            except Exception:
                logger.exception("Hourly finance review failed")
                db.rollback()
                continue
            written += 1
            logger.info(
                "Hourly finance review saved chars=%s",
                review.catalog_chars,
            )
        return written
    finally:
        db.close()


def _loop() -> None:
    time.sleep(20)
    while True:
        started = time.monotonic()
        try:
            run_due_reviews()
        except Exception:
            logger.exception("Hourly finance review loop failed")
        elapsed = time.monotonic() - started
        time.sleep(max(60, _INTERVAL.total_seconds() - elapsed))


def start_hourly_reviews() -> None:
    """Start the one background loop for this process."""
    global _started
    with _lock:
        if _started:
            return
        _started = True
    thread = threading.Thread(target=_loop, name="finance-review", daemon=True)
    thread.start()
