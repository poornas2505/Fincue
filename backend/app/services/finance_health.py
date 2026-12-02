"""Ask the local model for a short finance health note.

The model sees totals BeeWise already calculated. It does not see individual charges.
"""
import re
from decimal import Decimal
from typing import Any

import requests
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.services.insights import insights_service


def _money(value: Any) -> str:
    amount = Decimal(str(value or 0))
    return f"${amount:,.2f}"


def build_finance_summary(db: Session, user_id) -> str:
    """Totals for the local model. No street addresses, emails, or account numbers."""
    return _build_summary(db, user_id)


def _build_summary(db: Session, user_id) -> str:
    overview = insights_service.get_overview(db, user_id)
    cash = overview["cashflow_30d"]
    quarter = overview["cashflow_90d"]
    property_equity = overview.get("property_equity") or {}
    lines = [
        "Figures already calculated by the app. Do not recompute them.",
        f"Cash: {_money(overview.get('total_cash'))}",
        f"Investments: {_money(overview.get('total_investments'))}",
    ]
    if property_equity.get("property_count"):
        lines.append(
            "Property: "
            f"{property_equity.get('property_count')} property, "
            f"value {_money(property_equity.get('total_property_value'))}, "
            f"mortgage {_money(property_equity.get('total_mortgage_balance'))}, "
            f"equity {_money(property_equity.get('total_equity'))}"
        )
    lines.extend([
        f"Last 30 days income: {_money(cash.get('income'))}",
        f"Last 30 days spending: {_money(cash.get('expenses'))}",
        f"Last 30 days net: {_money(cash.get('net'))}",
        f"Last 90 days income: {_money(quarter.get('income'))}",
        f"Last 90 days spending: {_money(quarter.get('expenses'))}",
        f"Last 90 days net: {_money(quarter.get('net'))}",
    ])
    runway = overview.get("runway_months")
    if runway is None:
        lines.append("Cash runway: not being drawn down. Recent cashflow covers spending.")
    else:
        lines.append(f"Cash runway: {float(runway):.1f} months of cash at the recent spending rate.")

    categories = overview.get("top_categories") or []
    if categories:
        lines.append("Largest spending categories in the last 30 days:")
        for row in categories:
            lines.append(
                f"- {row.get('category')}: {_money(row.get('amount'))} "
                f"across {row.get('transaction_count')} charges"
            )

    payments = overview.get("upcoming_payments") or []
    if payments:
        lines.append("Payments due in the next 7 days:")
        for payment in payments:
            due = payment.get("next_payment_due_date") or "unknown date"
            minimum = payment.get("minimum_payment_amount")
            minimum_text = f", minimum {_money(minimum)}" if minimum is not None else ""
            lines.append(f"- {payment.get('account_name')} due {due}{minimum_text}")
    else:
        lines.append("No loan or card payments are due in the next 7 days.")

    try:
        subscriptions = insights_service.get_subscriptions(db, user_id, min_months=6)
    except Exception:
        subscriptions = []
    if subscriptions:
        monthly = sum(Decimal(str(item.get("monthly_cost") or 0)) for item in subscriptions)
        lines.append(f"Detected recurring charges, monthly equivalent: {_money(monthly)}")
        for item in subscriptions[:5]:
            name = item.get("original_merchant") or item.get("merchant") or "Recurring charge"
            lines.append(f"- {name}: {_money(item.get('monthly_cost'))} per month")

    return "\n".join(lines)


def _strip_think(text: str) -> str:
    cleaned = re.sub(
        r"<think>.*?</think>",
        "",
        text or "",
        flags=re.DOTALL | re.IGNORECASE,
    )
    cleaned = re.sub(r"<think>.*", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"</think>", "", cleaned, flags=re.IGNORECASE)
    return cleaned.strip()


def _call_ollama(
    messages: list[dict],
    *,
    num_predict: int,
    failure_detail: str,
    timeout: int = 180,
    num_ctx: int | None = None,
) -> str:
    """POST one non-streaming chat call. Raises HTTPException on failure."""
    url = settings.ollama_base_url.rstrip("/") + "/api/chat"
    options: dict = {"temperature": 0.2, "num_predict": num_predict, "num_thread": 4}
    if num_ctx is not None:
        options["num_ctx"] = num_ctx
    try:
        response = requests.post(
            url,
            json={
                "model": settings.ollama_model,
                "stream": False,
                "think": False,
                "keep_alive": "10m",
                "messages": messages,
                # Eight threads is the server default and crawls on this machine.
                # Four threads is the measured setting for every chat call.
                "options": options,
            },
            timeout=timeout,
        )
    except requests.Timeout:
        raise HTTPException(
            status_code=503,
            detail="The local model is still loading. Try again in a minute.",
        )
    except requests.RequestException:
        raise HTTPException(
            status_code=503,
            detail="The local model is not running on this computer.",
        )

    if response.status_code == 404:
        raise HTTPException(
            status_code=503,
            detail="The finance model is not installed on this computer.",
        )
    if not response.ok:
        raise HTTPException(status_code=503, detail=failure_detail)

    try:
        payload = response.json()
    except ValueError:
        raise HTTPException(status_code=503, detail=failure_detail)

    message = (payload or {}).get("message") or {}
    content = message.get("content") or ""
    if isinstance(content, list):
        content = "".join(
            part.get("text", "") if isinstance(part, dict) else str(part)
            for part in content
        )
    return _strip_think(str(content))


def finance_health_note(db: Session, user_id) -> dict:
    summary = _build_summary(db, user_id)
    prompt = (
        "You are a personal-finance reviewer. Use only the figures below. "
        "Do not invent accounts, charges, or amounts. "
        "Write two or three short paragraphs on how healthy these finances look: "
        "spending compared with income, cash runway, upcoming payments, and the largest categories. "
        "Plain sentences. No headings and no restatement of every figure."
    )
    assessment = _call_ollama(
        [
            {"role": "system", "content": prompt},
            {"role": "user", "content": summary},
        ],
        num_predict=450,
        failure_detail="The local model could not write a note.",
    )
    if not assessment:
        raise HTTPException(status_code=503, detail="The local model returned an empty note.")
    return {"assessment": assessment, "model": settings.ollama_model}
