"""Webhook handler."""
import hashlib
import json
import logging

from fastapi import APIRouter, Request, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app import rate_limit
from app.database import get_db
from app.models import EventLog, Item
from app.rate_limit import rate_limit as limit_requests
from app.services.plaid_webhook_verification import (
    WebhookKeyUnavailable,
    WebhookVerificationError,
    plaid_webhook_verifier,
)
from app.worker import sync_transactions_task, sync_investments_task

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks", tags=["webhooks"])

# Plaid webhook bodies are a few hundred bytes. Anything far larger is not from Plaid.
MAX_WEBHOOK_BODY_BYTES = 64 * 1024
# A repeat of the same webhook for the same item inside this window is acknowledged and dropped.
DUPLICATE_WINDOW_SECONDS = 10
# Per sending address. Plaid sends short bursts when many items update together.
WEBHOOK_REQUESTS_PER_MINUTE = 120

# One answer for every accepted webhook, so the response never says whether an item exists.
_ACKNOWLEDGED = {'acknowledged': True}


async def _read_capped_body(request: Request) -> bytes:
    """Read the raw body, refusing early once it passes the size cap."""
    declared = request.headers.get('content-length')
    if declared is not None and declared.isdigit() and int(declared) > MAX_WEBHOOK_BODY_BYTES:
        raise HTTPException(status_code=413, detail="Webhook body too large")
    chunks = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_WEBHOOK_BODY_BYTES:
            raise HTTPException(status_code=413, detail="Webhook body too large")
        chunks.append(chunk)
    return b"".join(chunks)


def _is_duplicate(plaid_item_id: str, webhook_type: str, webhook_code: str) -> bool:
    fingerprint = hashlib.sha256(
        json.dumps([plaid_item_id, webhook_type, webhook_code]).encode("utf-8")
    ).hexdigest()[:32]
    count, _ = rate_limit.limiter.hit(f"webhookseen:{fingerprint}", DUPLICATE_WINDOW_SECONDS)
    return count > 1


@router.post(
    "/plaid",
    dependencies=[Depends(limit_requests("webhooks", WEBHOOK_REQUESTS_PER_MINUTE, 60))],
)
async def handle_plaid_webhook(request: Request, db: Session = Depends(get_db)):
    """Handle Plaid webhooks. Nothing is logged or queued until the signature checks out."""
    body = await _read_capped_body(request)

    try:
        # The first check for a key asks Plaid for it, so keep that off the event loop.
        await run_in_threadpool(
            plaid_webhook_verifier.verify, request.headers.get('plaid-verification'), body
        )
    except WebhookVerificationError as exc:
        logger.warning("Rejected Plaid webhook: %s", exc)
        raise HTTPException(status_code=401, detail="Invalid webhook signature")
    except WebhookKeyUnavailable as exc:
        # Plaid retries on a 5xx, so a short Plaid outage does not lose the webhook.
        logger.error("Could not fetch Plaid webhook verification key: %s", exc)
        raise HTTPException(status_code=503, detail="Webhook verification unavailable")

    try:
        payload = json.loads(body)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid webhook body")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Invalid webhook body")

    webhook_type = payload.get('webhook_type')
    webhook_code = payload.get('webhook_code')
    plaid_item_id = payload.get('item_id')  # This is Plaid's item_id

    if plaid_item_id and _is_duplicate(str(plaid_item_id), str(webhook_type), str(webhook_code)):
        return _ACKNOWLEDGED

    # Log webhook
    event = EventLog(
        event=f'webhook_{webhook_type}_{webhook_code}',
        payload=payload
    )
    db.add(event)
    db.commit()

    # Map Plaid item_id to our database Item
    if not plaid_item_id:
        return _ACKNOWLEDGED

    item = db.query(Item).filter(Item.plaid_item_id == plaid_item_id).first()
    if not item:
        # Item not found - might be from different environment or deleted
        return _ACKNOWLEDGED

    db_item_id = str(item.id)

    # Handle different webhook types
    if webhook_type == 'TRANSACTIONS':
        if webhook_code in ['INITIAL_UPDATE', 'HISTORICAL_UPDATE', 'DEFAULT_UPDATE']:
            # Enqueue transaction sync job
            # Backfill on initial/historical, lighter on default
            backfill_days = 730 if webhook_code in ['INITIAL_UPDATE', 'HISTORICAL_UPDATE'] else 90
            sync_transactions_task.delay(db_item_id, backfill_days)
        elif webhook_code == 'TRANSACTIONS_REMOVED':
            # We rely on /transactions/sync to mark removed items; next sync will reconcile
            sync_transactions_task.delay(db_item_id, 0)

    elif webhook_type == 'HOLDINGS':
        if webhook_code == 'DEFAULT_UPDATE':
            sync_investments_task.delay(db_item_id, False)

    elif webhook_type == 'INVESTMENTS_TRANSACTIONS':
        if webhook_code == 'DEFAULT_UPDATE':
            sync_investments_task.delay(db_item_id, False)

    elif webhook_type == 'ITEM':
        if webhook_code == 'ERROR':
            # TODO: Handle item error (e.g., re-auth required)
            pass

    return _ACKNOWLEDGED
