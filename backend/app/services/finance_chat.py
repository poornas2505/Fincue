"""Chat with the local finance model.

Every turn sends the same totals summary. Individual charges are not dumped
into the prompt: a short recent sample is included, and a database search
runs when the question names a merchant, category, or date. The model can
also ask for one search with a LOOKUP line; the backend runs it and calls
the model again. The prompt stays inside the default context. num_ctx is
not raised.
"""
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import case, desc, func, or_
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Account, Item, Transaction
from app.services.finance_health import _call_ollama, build_finance_summary

# Stay under the model's 4096-token context, including a 450-token reply,
# without raising num_ctx. 6000 characters is about 3000 tokens at a
# pessimistic 2 characters per token.
PROMPT_CHAR_BUDGET = 6000
DIGEST_LIMIT = 8
MATCH_LIMIT = 8
MAX_HISTORY = 6
MAX_HISTORY_CHARS = 400

_MONTHS = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}
_MONTH_PATTERN = "|".join(_MONTHS)

_STOP = frozenset({
    "a", "an", "the", "i", "me", "my", "our", "we", "you", "your",
    "how", "what", "when", "where", "which", "who", "why", "much", "many",
    "did", "do", "does", "is", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "can", "could", "would", "should", "please",
    "tell", "show", "list", "find", "give", "about", "of", "to", "for",
    "from", "in", "on", "at", "by", "with", "and", "or", "if", "than",
    "then", "that", "this", "these", "those", "it", "its", "they", "them",
    "there", "last", "next", "past", "recent", "month", "months", "week",
    "weeks", "year", "years", "day", "days", "today", "yesterday", "ago",
    "spend", "spent", "spending", "expense", "expenses", "income", "paid",
    "pay", "payment", "payments", "charge", "charges", "transaction",
    "transactions", "merchant", "category", "money", "cash", "out", "bought",
    "purchase", "purchases", "cost", "costs", "total", "totals", "runway",
    "finance", "finances", "financial", "health", "note", "summary",
    "account", "accounts", "card", "cards", "bank", "balance", "net",
    "worth", "compared", "compare", "versus", "higher", "lower", "more",
    "less", "over", "under", "during", "between", "all", "any", "some",
    "just", "only", "also", "too", "very", "really", "like", "get", "got",
    "make", "made", "see", "saw", "know", "need", "want", "ask", "question",
    "answer", "hello", "thanks", "thank", "lookup", "refund", "refunds",
    "deposit", "deposited", "deposits", "received", "paycheck", "salary",
    "earned", "email", "number", "pending", "posted", "sample", "recently",
    "street", "avenue", "road", "drive", "lane", "boulevard", "court",
    "apartment", "suite", "highway", "www", "com",
})
_OUT_WORDS = frozenset({
    "spent", "spend", "spending", "expense", "expenses", "bought",
    "purchase", "purchases",
})
_IN_WORDS = frozenset({
    "income", "deposit", "deposited", "deposits", "refund", "refunds",
    "received", "paycheck", "salary", "earned",
})
_LOOKUP_RE = re.compile(r"^lookup\s*:\s*(.+)$", re.IGNORECASE)


@dataclass(frozen=True)
class ChargeQuery:
    terms: tuple[str, ...]
    start: date | None
    end: date | None
    window_label: str | None
    direction: str | None

    @property
    def searchable(self) -> bool:
        return bool(self.terms or self.window_label)


def _redact(text: str) -> str:
    cleaned = re.sub(
        r"[\w.+-]+@[\w.-]+\.\w+",
        "[email]",
        text or "",
        flags=re.IGNORECASE,
    )
    return re.sub(r"\b\d{8,}\b", "[number]", cleaned)


def _account_masks(db: Session, user_id) -> tuple[str, ...]:
    rows = (
        db.query(Account.mask)
        .join(Item, Account.item_id == Item.id)
        .filter(Item.user_id == user_id, Account.mask.isnot(None))
        .all()
    )
    masks = []
    for (mask,) in rows:
        text = (mask or "").strip()
        if len(text) >= 4 and text.isdigit():
            masks.append(text)
    return tuple(sorted(set(masks), key=len, reverse=True))


def _redact_masks(text: str, masks: tuple[str, ...]) -> str:
    cleaned = text
    for mask in masks:
        cleaned = re.sub(rf"(?<!\d){re.escape(mask)}(?!\d)", "[account]", cleaned)
    return cleaned


def _public_text(value: str | None, fallback: str, limit: int) -> str:
    text = _redact(value or "")
    text = re.sub(r"\s+", " ", text.replace("\n", " ").replace("\r", " ")).strip(" |")
    if not text or text in {"[email]", "[number]"}:
        return fallback
    if len(text) > limit:
        return text[:limit].rstrip() + "…"
    return text


def _signed_money(value) -> str:
    amount = Decimal(str(value or 0))
    if amount < 0:
        return f"-${abs(amount):,.2f}"
    return f"${amount:,.2f}"


def _charge_word(count: int) -> str:
    return "charge" if count == 1 else "charges"


def _month_window(year: int, month: int, label: str) -> tuple[date, date, str]:
    start = date(year, month, 1)
    if month == 12:
        end = date(year, 12, 31)
    else:
        end = date(year, month + 1, 1) - timedelta(days=1)
    return start, end, label


def _resolve_month(month: int, year: int | None, today: date, *, last: bool) -> tuple[date, date, str]:
    if year is None:
        year = today.year
        if month > today.month or (last and month >= today.month):
            year -= 1
    name = next(label for label, number in _MONTHS.items() if number == month)
    return _month_window(year, month, f"{name} {year}")


def _date_window(text: str, today: date, *, allow_bare_month: bool) -> tuple[date | None, date | None, str | None]:
    low = text.lower()
    if "last month" in low or "past month" in low:
        first_this = today.replace(day=1)
        end = first_this - timedelta(days=1)
        return end.replace(day=1), end, "last month"
    if "this month" in low:
        return today.replace(day=1), today, "this month"
    if "last week" in low or "past week" in low or "last 7 days" in low or "past 7 days" in low:
        return today - timedelta(days=7), today, "the last 7 days"
    if "last 30 days" in low or "past 30 days" in low:
        return today - timedelta(days=30), today, "the last 30 days"
    if "last 90 days" in low or "past 90 days" in low:
        return today - timedelta(days=90), today, "the last 90 days"
    if "this year" in low or "year to date" in low or re.search(r"\bytd\b", low):
        return date(today.year, 1, 1), today, "this year"
    if "last year" in low:
        return date(today.year - 1, 1, 1), date(today.year - 1, 12, 31), "last year"

    iso_day = re.search(r"\b(20\d{2})-(\d{2})-(\d{2})\b", low)
    if iso_day:
        try:
            found = date(int(iso_day.group(1)), int(iso_day.group(2)), int(iso_day.group(3)))
        except ValueError:
            found = None
        if found:
            return found, found, found.isoformat()

    iso_month = re.search(r"\b(20\d{2})-(\d{2})\b", low)
    if iso_month:
        year = int(iso_month.group(1))
        month = int(iso_month.group(2))
        if 1 <= month <= 12:
            return _month_window(year, month, f"{year}-{month:02d}")

    named = re.search(
        rf"\blast\s+({_MONTH_PATTERN})\b(?:\s+(20\d{{2}}))?",
        low,
    )
    if named:
        year = int(named.group(2)) if named.group(2) else None
        return _resolve_month(_MONTHS[named.group(1)], year, today, last=True)

    named = re.search(
        rf"\b(?:in|during|for)\s+({_MONTH_PATTERN})\b(?:\s+(20\d{{2}}))?",
        low,
    )
    if named:
        year = int(named.group(2)) if named.group(2) else None
        return _resolve_month(_MONTHS[named.group(1)], year, today, last=False)

    named = re.search(rf"\b({_MONTH_PATTERN})\s+(20\d{{2}})\b", low)
    if named:
        return _resolve_month(_MONTHS[named.group(1)], int(named.group(2)), today, last=False)

    if allow_bare_month:
        named = re.search(rf"\b({_MONTH_PATTERN})\b", low)
        if named:
            return _resolve_month(_MONTHS[named.group(1)], None, today, last=False)

    return None, None, None


def _terms(text: str) -> tuple[str, ...]:
    lowered = text.lower()
    phrases = re.findall(r'"([^"]{2,40})"', lowered)
    scrubbed = re.sub(r'"[^"]*"', " ", lowered)
    found: list[str] = []
    for phrase in phrases:
        piece = re.sub(r"[^a-z0-9&' -]", " ", phrase)
        piece = re.sub(r"\s+", " ", piece).strip()
        words = [word for word in piece.split() if word not in _STOP and word not in _MONTHS]
        if words:
            found.append(" ".join(words))
    for word in re.findall(r"[a-z][a-z0-9'&-]{1,39}", scrubbed):
        if len(word) < 3 or word in _STOP or word in _MONTHS:
            continue
        found.append(word)
    unique: list[str] = []
    seen = set()
    for term in found:
        if term in seen:
            continue
        seen.add(term)
        unique.append(term)
    return tuple(unique[:5])


def _direction(text: str) -> str | None:
    words = set(re.findall(r"[a-z]+", text.lower()))
    money_out = bool(words & _OUT_WORDS)
    money_in = bool(words & _IN_WORDS)
    if money_out and not money_in:
        return "out"
    if money_in and not money_out:
        return "in"
    return None


def parse_charge_query(text: str, today: date, *, allow_bare_month: bool = False) -> ChargeQuery:
    """Pull merchant, category, and date constraints out of a question or LOOKUP."""
    cleaned = _redact(text or "")
    start, end, label = _date_window(cleaned, today, allow_bare_month=allow_bare_month)
    return ChargeQuery(
        terms=_terms(cleaned),
        start=start,
        end=end,
        window_label=label,
        direction=_direction(cleaned),
    )


def _lookup_query(text: str) -> str | None:
    cleaned = text.strip().strip("`").strip()
    if not cleaned or "\n" in cleaned:
        return None
    match = _LOOKUP_RE.match(cleaned)
    if not match:
        return None
    query = match.group(1).strip().strip("`").strip()
    if not query or len(query) > 160:
        return None
    return query


def _like_pattern(term: str) -> str:
    cleaned = term.replace("%", "").replace("_", "").replace("\\", "").strip()
    return f"%{cleaned}%"


def _term_clause(term: str):
    pattern = _like_pattern(term)
    if pattern == "%%":
        return None
    return or_(
        Transaction.merchant.ilike(pattern),
        Transaction.merchant_normalized.ilike(pattern),
        Transaction.category.ilike(pattern),
    )


def _base_query(db: Session, user_id):
    return (
        db.query(
            Transaction.id,
            Transaction.posted_at,
            Transaction.pending_at,
            Transaction.amount,
            Transaction.merchant,
            Transaction.merchant_normalized,
            Transaction.category,
            Transaction.is_pending,
        )
        .join(Account, Transaction.account_pk == Account.id)
        .join(Item, Account.item_id == Item.id)
        .filter(
            Item.user_id == user_id,
            Account.is_active == True,
            Transaction.is_removed == False,
        )
    )


def _apply_filters(query, plan: ChargeQuery, terms: tuple[str, ...]):
    for term in terms:
        clause = _term_clause(term)
        if clause is not None:
            query = query.filter(clause)
    if plan.start and plan.end:
        effective = func.coalesce(Transaction.posted_at, Transaction.pending_at)
        query = query.filter(
            effective >= datetime.combine(plan.start, datetime.min.time()),
            effective <= datetime.combine(plan.end, datetime.max.time()),
        )
    return query


def _stats(query):
    row = query.with_entities(
        func.count(func.distinct(Transaction.id)),
        func.coalesce(func.sum(case((Transaction.amount < 0, 1), else_=0)), 0),
        func.coalesce(func.sum(case((Transaction.amount < 0, Transaction.amount), else_=0)), 0),
        func.coalesce(func.sum(case((Transaction.amount > 0, 1), else_=0)), 0),
        func.coalesce(func.sum(case((Transaction.amount > 0, Transaction.amount), else_=0)), 0),
    ).one()
    return {
        "match_count": int(row[0] or 0),
        "out_count": int(row[1] or 0),
        "out_total": Decimal(str(row[2] or 0)),
        "in_count": int(row[3] or 0),
        "in_total": Decimal(str(row[4] or 0)),
    }


def _day(posted_at, pending_at) -> str:
    when = posted_at or pending_at
    if when is None:
        return "undated"
    if isinstance(when, datetime):
        return when.date().isoformat()
    return when.isoformat()


def _charge_line(row) -> str:
    merchant = _public_text(row.merchant or row.merchant_normalized, "Unknown merchant", 60)
    category = _public_text(row.category, "uncategorized", 40)
    amount = Decimal(str(row.amount or 0))
    if amount < 0:
        side = "out"
    elif amount > 0:
        side = "in"
    else:
        side = "zero"
    pending = " pending" if row.is_pending else ""
    return (
        f"{_day(row.posted_at, row.pending_at)} | {merchant} | {category} | "
        f"{_signed_money(amount)} {side}{pending}"
    )


def _search_description(plan: ChargeQuery, terms: tuple[str, ...]) -> str:
    parts = []
    if terms:
        parts.append("matching " + " and ".join(terms))
    if plan.window_label:
        parts.append("during " + plan.window_label)
    return ", ".join(parts) if parts else "the requested charges"


def _search_charges(db: Session, user_id, plan: ChargeQuery) -> dict | None:
    if not plan.searchable:
        return None
    terms = plan.terms
    filtered = _apply_filters(_base_query(db, user_id), plan, terms)
    stats = _stats(filtered)
    if stats["match_count"] == 0 and len(terms) > 1:
        terms = (max(terms, key=len),)
        filtered = _apply_filters(_base_query(db, user_id), plan, terms)
        stats = _stats(filtered)
    effective = func.coalesce(Transaction.posted_at, Transaction.pending_at)
    rows = (
        _apply_filters(_base_query(db, user_id), plan, terms)
        .order_by(desc(effective))
        .limit(MATCH_LIMIT)
        .all()
    )
    return {
        "description": _search_description(plan, terms),
        "direction": plan.direction,
        "lines": [_charge_line(row) for row in rows],
        **stats,
    }


def _recent_digest(db: Session, user_id) -> dict:
    total = (
        _base_query(db, user_id)
        .with_entities(func.count(func.distinct(Transaction.id)))
        .scalar()
        or 0
    )
    effective = func.coalesce(Transaction.posted_at, Transaction.pending_at)
    rows = (
        _base_query(db, user_id)
        .filter(effective.isnot(None))
        .order_by(desc(effective))
        .limit(DIGEST_LIMIT)
        .all()
    )
    return {"total": int(total), "lines": [_charge_line(row) for row in rows]}


def _format_digest(digest: dict, line_limit: int) -> str:
    total = digest["total"]
    lines = digest["lines"][:line_limit]
    if total == 0:
        return "No transactions are on file."
    if not lines:
        return (
            f"Transactions on file: {total}. "
            "A recent sample was left out to keep this message short."
        )
    body = "\n".join(f"- {line}" for line in lines)
    return (
        f"Transactions on file: {total}. "
        f"Newest {len(lines)} follow (not the full list). "
        "Pending rows are marked pending and are separate from the cashflow totals above.\n"
        f"{body}"
    )


def _format_search(search: dict | None, line_limit: int, *, allow_lookup: bool) -> str:
    if search is None:
        if allow_lookup:
            return (
                "No charge search was run for this question. "
                "Reply with LOOKUP: and a merchant, category, or month to search every transaction."
            )
        return "No extra charge search was available. Answer from the summary and the recent sample."

    lines = search["lines"][:line_limit]
    header = f"Search of every transaction {search['description']}."
    totals = (
        f"Money out: {search['out_count']} {_charge_word(search['out_count'])}, "
        f"signed total {_signed_money(search['out_total'])}. "
        f"Money in: {search['in_count']} {_charge_word(search['in_count'])}, "
        f"signed total {_signed_money(search['in_total'])}. "
        "These totals count every match. Negative means money out and positive means money in."
    )
    if search["direction"] == "out":
        totals += " The question is about money out. Prefer the money-out total."
    elif search["direction"] == "in":
        totals += " The question is about money in. Prefer the money-in total."
    if search["match_count"] == 0:
        return f"{header}\nNo matching charges.\n{totals}"
    shown = "\n".join(f"- {line}" for line in lines)
    return (
        f"{header}\n{totals}\n"
        f"Showing {len(lines)} of {search['match_count']} matches, newest first:\n{shown}"
    )


def _system_message(summary: str, digest_text: str, search_text: str, *, allow_lookup: bool) -> str:
    if allow_lookup:
        lookup_rule = (
            "If these rows do not answer the question, reply with exactly one line and nothing else:\n"
            "LOOKUP: merchant, category, or month\n"
            "The app will search every transaction and ask you again. "
            "Do not use LOOKUP when the summary or the rows already answer the question."
        )
    else:
        lookup_rule = "Answer now in a few short sentences. Do not reply with LOOKUP."
    return "\n\n".join([
        "You are a personal-finance assistant. Use only the figures in this message. "
        "Do not invent accounts, charges, merchants, dates, or amounts. "
        "If a figure was not provided, say that you do not have it.",
        "Amount sign on individual charges: negative means money out, positive means money in.",
        "The finance summary below is included on every turn. The app calculated it. "
        "Do not recompute those totals.",
        summary,
        "Recent transactions, when they fit. This is not the full history.",
        digest_text,
        search_text,
        lookup_rule,
        "Answer in a few short sentences. No headings.",
    ])


def _bound_history(history, question: str) -> list[dict]:
    turns = []
    for item in history or []:
        role = item.role if hasattr(item, "role") else item.get("role")
        content = item.content if hasattr(item, "content") else item.get("content")
        if role not in ("user", "assistant"):
            continue
        text = _redact(str(content or "")).strip()
        if not text:
            continue
        if len(text) > MAX_HISTORY_CHARS:
            text = text[:MAX_HISTORY_CHARS].rstrip() + "…"
        turns.append({"role": role, "content": text})
    turns = turns[-MAX_HISTORY:]
    if turns and turns[-1]["role"] == "user" and turns[-1]["content"] == question:
        turns = turns[:-1]
    return turns


def _bounded_messages(
    summary: str,
    digest: dict,
    search: dict | None,
    history: list[dict],
    question: str,
    *,
    allow_lookup: bool,
) -> list[dict]:
    digest_limit = DIGEST_LIMIT
    match_limit = MATCH_LIMIT
    prior = list(history)
    question_text = question
    while True:
        system = _system_message(
            summary,
            _format_digest(digest, digest_limit),
            _format_search(search, match_limit, allow_lookup=allow_lookup),
            allow_lookup=allow_lookup,
        )
        messages = [{"role": "system", "content": system}, *prior, {"role": "user", "content": question_text}]
        size = sum(len(message["content"]) for message in messages)
        if size <= PROMPT_CHAR_BUDGET:
            return messages
        if prior:
            prior = prior[1:]
        elif digest_limit > 3:
            digest_limit = max(3, digest_limit - 2)
        elif search is not None and match_limit > 3:
            match_limit = max(3, match_limit - 2)
        elif len(question_text) > 500:
            question_text = question_text[:500].rstrip() + "…"
        else:
            return messages


def _ask(summary, digest, search, history, question: str, *, allow_lookup: bool, masks: tuple[str, ...]) -> str:
    messages = _bounded_messages(
        summary,
        digest,
        search,
        history,
        question,
        allow_lookup=allow_lookup,
    )
    messages = [
        {**message, "content": _redact_masks(message["content"], masks)}
        for message in messages
    ]
    return _call_ollama(
        messages,
        num_predict=450,
        failure_detail="The local model could not answer.",
    )


def finance_chat(db: Session, user_id, message: str, history) -> dict:
    question = _redact((message or "").strip())
    if not question or question == "[email]":
        raise HTTPException(status_code=400, detail="Enter a question.")

    today = datetime.utcnow().date()
    masks = _account_masks(db, user_id)
    summary = _redact_masks(_redact(build_finance_summary(db, user_id)), masks)
    digest = _recent_digest(db, user_id)
    digest["lines"] = [_redact_masks(line, masks) for line in digest["lines"]]
    prior = _bound_history(history, question)
    prior = [{**turn, "content": _redact_masks(turn["content"], masks)} for turn in prior]
    question = _redact_masks(question, masks)
    plan = parse_charge_query(question, today)
    search = _search_charges(db, user_id, plan)
    if search is not None:
        search["lines"] = [_redact_masks(line, masks) for line in search["lines"]]

    reply = _ask(summary, digest, search, prior, question, allow_lookup=True, masks=masks)
    followup = _lookup_query(reply)
    if followup:
        follow_plan = parse_charge_query(followup, today, allow_bare_month=True)
        if not follow_plan.searchable:
            raise HTTPException(
                status_code=503,
                detail="The local model could not answer. Name a merchant, category, or month and try again.",
            )
        follow_search = _search_charges(db, user_id, follow_plan)
        if follow_search is not None:
            follow_search["lines"] = [_redact_masks(line, masks) for line in follow_search["lines"]]
        reply = _ask(
            summary,
            digest,
            follow_search,
            prior,
            question,
            allow_lookup=False,
            masks=masks,
        )
        if not reply or _lookup_query(reply):
            raise HTTPException(
                status_code=503,
                detail="The local model could not answer. Try asking again.",
            )
    if not reply:
        raise HTTPException(status_code=503, detail="The local model returned an empty reply.")
    return {"reply": reply, "model": settings.ollama_model}
