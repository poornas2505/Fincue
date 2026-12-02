"""A fixed catalog of finance summaries for the local model.

Every figure is calculated here. The model is asked to read the catalog,
not to add the numbers up again. No street addresses, emails, or account numbers.
"""
import calendar
import re
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import and_, case, func
from sqlalchemy.orm import Session

from app.models import Account, Balance, InvestmentTransaction, Item, Transaction
from app.services.insights import insights_service

_TRANSFER = frozenset({"transfer", "credit card payment", "loan payments"})
_EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.\w+", re.IGNORECASE)
_LONG_NUMBER = re.compile(r"\b\d{8,}\b")


def _money(value) -> str:
    amount = Decimal(str(value or 0))
    if amount < 0:
        return f"-${abs(amount):,.2f}"
    return f"${amount:,.2f}"


def _label(value: str | None, fallback: str, limit: int = 60) -> str:
    text = _LONG_NUMBER.sub("[number]", _EMAIL.sub("[email]", value or ""))
    text = re.sub(r"\s+", " ", text.replace("\n", " ")).strip(" |")
    if not text or text in {"[email]", "[number]"}:
        return fallback
    if len(text) > limit:
        return text[:limit].rstrip() + "…"
    return text


def _user_accounts(user_id):
    return [Item.user_id == user_id, Account.is_active == True]


def _posted(user_id):
    return [
        *_user_accounts(user_id),
        Transaction.is_removed == False,
        Transaction.is_pending == False,
        Transaction.posted_at.isnot(None),
    ]


class _Bucket:
    def __init__(self):
        self.income = Decimal("0")
        self.spending = Decimal("0")
        self.refunds = Decimal("0")
        self.transfer_out = Decimal("0")
        self.transfer_in = Decimal("0")
        self.fees = Decimal("0")
        self.categories: dict[str, Decimal] = defaultdict(Decimal)

    def add(self, category: str | None, money_in: Decimal, money_out: Decimal):
        name = (category or "Uncategorized").strip() or "Uncategorized"
        kind = name.lower()
        if kind in _TRANSFER:
            self.transfer_in += money_in
            self.transfer_out += money_out
            return
        if money_in:
            if kind == "income":
                self.income += money_in
            else:
                self.refunds += money_in
        if money_out:
            self.spending += money_out
            self.categories[name] += money_out
            if kind == "fees & charges":
                self.fees += money_out

    @property
    def net(self) -> Decimal:
        return self.income - self.spending

    def largest_category(self) -> tuple[str, Decimal] | None:
        if not self.categories:
            return None
        name = max(self.categories, key=self.categories.get)
        return name, self.categories[name]


def _category_rows(db: Session, user_id, start: datetime, end: datetime):
    money_in = func.coalesce(
        func.sum(case((Transaction.amount > 0, Transaction.amount), else_=0)), 0
    )
    money_out = func.coalesce(
        func.sum(case((Transaction.amount < 0, -Transaction.amount), else_=0)), 0
    )
    return (
        db.query(Transaction.category, money_in, money_out)
        .join(Account, Transaction.account_pk == Account.id)
        .join(Item, Account.item_id == Item.id)
        .filter(*_posted(user_id), Transaction.posted_at >= start, Transaction.posted_at < end)
        .group_by(Transaction.category)
        .all()
    )


def _bucket_for(db: Session, user_id, start: datetime, end: datetime) -> _Bucket:
    bucket = _Bucket()
    for category, money_in, money_out in _category_rows(db, user_id, start, end):
        bucket.add(category, Decimal(money_in or 0), Decimal(money_out or 0))
    return bucket


def _month_buckets(db: Session, user_id) -> dict[str, _Bucket]:
    month = func.date_trunc("month", Transaction.posted_at)
    money_in = func.coalesce(
        func.sum(case((Transaction.amount > 0, Transaction.amount), else_=0)), 0
    )
    money_out = func.coalesce(
        func.sum(case((Transaction.amount < 0, -Transaction.amount), else_=0)), 0
    )
    rows = (
        db.query(month, Transaction.category, money_in, money_out)
        .join(Account, Transaction.account_pk == Account.id)
        .join(Item, Account.item_id == Item.id)
        .filter(*_posted(user_id))
        .group_by(month, Transaction.category)
        .all()
    )
    buckets: dict[str, _Bucket] = defaultdict(_Bucket)
    for stamp, category, incoming, outgoing in rows:
        if stamp is None:
            continue
        buckets[stamp.strftime("%Y-%m")].add(
            category, Decimal(incoming or 0), Decimal(outgoing or 0)
        )
    return dict(buckets)


def _flow_lines(title: str, bucket: _Bucket) -> list[str]:
    lines = [
        title,
        f"Income: {_money(bucket.income)}",
        f"Spending: {_money(bucket.spending)}",
        f"Refunds: {_money(bucket.refunds)}",
        f"Transfers out: {_money(bucket.transfer_out)}",
        f"Transfers in: {_money(bucket.transfer_in)}",
        f"Fees and charges, included in spending: {_money(bucket.fees)}",
        f"Net, income minus spending: {_money(bucket.net)}",
    ]
    return lines


def _category_lines(current: _Bucket, prior: _Bucket | None, income: Decimal) -> list[str]:
    names = set(current.categories) | (set(prior.categories) if prior else set())
    ranked = sorted(names, key=lambda name: current.categories.get(name, 0), reverse=True)
    lines = []
    for name in ranked:
        amount = current.categories.get(name, Decimal("0"))
        if amount == 0 and (prior is None or prior.categories.get(name, 0) == 0):
            continue
        share = ""
        if current.spending > 0 and amount > 0:
            share = f", {amount / current.spending * 100:.0f}% of spending"
        income_share = ""
        if income > 0 and amount > 0:
            income_share = f", {amount / income * 100:.0f}% of income"
        change = ""
        if prior is not None:
            before = prior.categories.get(name, Decimal("0"))
            change = f", prior period {_money(before)}, change {_money(amount - before)}"
        lines.append(f"- {name}: {_money(amount)}{share}{income_share}{change}")
    return lines or ["- No spending in this period."]


def _balances(db: Session, user_id) -> list[str]:
    latest = (
        db.query(Balance.account_pk, func.max(Balance.as_of).label("as_of"))
        .group_by(Balance.account_pk)
        .subquery()
    )
    rows = (
        db.query(Account.type, Account.subtype, Balance.current, Balance.credit_limit)
        .join(latest, Account.id == latest.c.account_pk)
        .join(
            Balance,
            and_(Balance.account_pk == latest.c.account_pk, Balance.as_of == latest.c.as_of),
        )
        .join(Item, Account.item_id == Item.id)
        .filter(*_user_accounts(user_id))
        .all()
    )
    groups: dict[tuple[str, str], list] = defaultdict(list)
    for account_type, subtype, current, limit in rows:
        groups[(account_type or "other", subtype or "other")].append(
            (Decimal(current or 0), Decimal(limit or 0))
        )
    lines = ["Balances from the latest snapshot of each account."]
    cash_bits = []
    for subtype in ("checking", "savings", "money market"):
        held = groups.get(("depository", subtype), [])
        total = sum(amount for amount, _limit in held)
        cash_bits.append(f"{subtype}: {_money(total)} across {len(held)}")
    other_cash = [
        amounts
        for (account_type, subtype), amounts in groups.items()
        if account_type == "depository" and subtype not in {"checking", "savings", "money market"}
    ]
    if other_cash:
        flat = [item for group in other_cash for item in group]
        cash_bits.append(
            f"other cash accounts: {_money(sum(amount for amount, _limit in flat))} across {len(flat)}"
        )
    lines.append("Cash by account kind: " + "; ".join(cash_bits) + ".")

    cards = []
    for (account_type, _subtype), amounts in groups.items():
        if account_type == "credit":
            cards.extend(amounts)
    card_balance = sum(amount for amount, _limit in cards)
    card_limit = sum(limit for _amount, limit in cards if limit > 0)
    utilization = f"{card_balance / card_limit * 100:.0f}%" if card_limit > 0 else "no limit on file"
    lines.append(
        f"Credit cards: {len(cards)}, balance owed {_money(card_balance)}, "
        f"limits {_money(card_limit)}, use {utilization}. "
        "A positive card balance is the amount owed."
    )
    mortgages = groups.get(("loan", "mortgage"), [])
    other_loans = [
        amounts
        for (account_type, subtype), amounts in groups.items()
        if account_type == "loan" and subtype != "mortgage"
    ]
    mortgage_total = sum(abs(amount) for amount, _limit in mortgages)
    other_total = sum(abs(amount) for group in other_loans for amount, _limit in group)
    lines.append(
        f"Mortgage balances: {_money(mortgage_total)} across {len(mortgages)}. "
        f"Other loan balances: {_money(other_total)}."
    )
    return lines


def _investing(db: Session, user_id, start) -> list[str]:
    rows = (
        db.query(
            InvestmentTransaction.txn_type,
            func.coalesce(func.sum(InvestmentTransaction.amount), 0),
            func.coalesce(func.sum(InvestmentTransaction.fees), 0),
            func.count(),
        )
        .join(Account, InvestmentTransaction.account_pk == Account.id)
        .join(Item, Account.item_id == Item.id)
        .filter(
            *_user_accounts(user_id),
            InvestmentTransaction.trade_date.isnot(None),
            InvestmentTransaction.trade_date >= start.date(),
        )
        .group_by(InvestmentTransaction.txn_type)
        .all()
    )
    if not rows:
        return ["Investment trades in the last 12 months: none on file."]
    lines = ["Investment trades in the last 12 months. Amounts keep the sign stored for that trade."]
    for txn_type, amount, fees, count in rows:
        lines.append(
            f"- {_label(txn_type, 'trade')}: {count}, amount {_money(amount)}, fees {_money(fees)}"
        )
    return lines


def _income_sources(db: Session, user_id, start: datetime) -> list[str]:
    rows = (
        db.query(
            Transaction.merchant_normalized,
            func.coalesce(func.sum(Transaction.amount), 0),
            func.count(),
        )
        .join(Account, Transaction.account_pk == Account.id)
        .join(Item, Account.item_id == Item.id)
        .filter(
            *_posted(user_id),
            Transaction.posted_at >= start,
            Transaction.amount > 0,
            func.lower(Transaction.category) == "income",
        )
        .group_by(Transaction.merchant_normalized)
        .order_by(func.sum(Transaction.amount).desc())
        .limit(12)
        .all()
    )
    if not rows:
        return ["Income by source, last 12 months: none categorized as Income."]
    lines = ["Income by source, last 12 months:"]
    for merchant, amount, count in rows:
        lines.append(f"- {_label(merchant, 'Income')}: {_money(amount)} across {count}")
    return lines


def _largest_charges(db: Session, user_id, start: datetime) -> list[str]:
    rows = (
        db.query(
            Transaction.posted_at,
            Transaction.merchant_normalized,
            Transaction.category,
            Transaction.amount,
        )
        .join(Account, Transaction.account_pk == Account.id)
        .join(Item, Account.item_id == Item.id)
        .filter(
            *_posted(user_id),
            Transaction.posted_at >= start,
            Transaction.amount < 0,
            func.lower(func.coalesce(Transaction.category, "")).notin_(_TRANSFER),
        )
        .order_by(Transaction.amount.asc())
        .limit(12)
        .all()
    )
    if not rows:
        return ["Largest spending charges in the last 90 days: none."]
    lines = ["Largest spending charges in the last 90 days, transfers excluded:"]
    for posted_at, merchant, category, amount in rows:
        when = posted_at.strftime("%Y-%m-%d")
        lines.append(
            f"- {when} {_label(merchant, 'Charge')} "
            f"({_label(category, 'Uncategorized')}): {_money(abs(amount))}"
        )
    return lines


def _irregular(db: Session, user_id, start: datetime) -> list[str]:
    month = func.date_trunc("month", Transaction.posted_at)
    rows = (
        db.query(
            Transaction.merchant_normalized,
            func.count(func.distinct(month)),
            func.coalesce(func.sum(-Transaction.amount), 0),
        )
        .join(Account, Transaction.account_pk == Account.id)
        .join(Item, Account.item_id == Item.id)
        .filter(
            *_posted(user_id),
            Transaction.posted_at >= start,
            Transaction.amount < 0,
            func.lower(func.coalesce(Transaction.category, "")).notin_(_TRANSFER),
        )
        .group_by(Transaction.merchant_normalized)
        .having(func.count(func.distinct(month)) <= 2)
        .order_by(func.sum(-Transaction.amount).desc())
        .limit(8)
        .all()
    )
    if not rows:
        return ["Charges that appear in only one or two months of the last year: none."]
    lines = ["Largest charges that appear in only one or two months of the last year:"]
    for merchant, months, total in rows:
        lines.append(
            f"- {_label(merchant, 'Charge')}: {_money(total)} across {int(months)} month"
            + ("" if int(months) == 1 else "s")
        )
    return lines


def _subscriptions(db: Session, user_id) -> list[str]:
    try:
        found = insights_service.get_subscriptions(db, user_id, min_months=6)
    except Exception:
        return ["Recurring charges: could not be calculated."]
    if not found:
        return ["Recurring charges detected from the last 6 months: none."]
    monthly = sum(Decimal(str(item.get("monthly_cost") or 0)) for item in found)
    lines = [f"Recurring charges, monthly equivalent: {_money(monthly)}"]
    for item in found[:20]:
        name = _label(item.get("original_merchant") or item.get("merchant"), "Recurring charge")
        due = item.get("next_expected_date")
        due_text = f", next around {due}" if due else ""
        lines.append(
            f"- {name}: {_money(item.get('monthly_cost'))} per month, "
            f"{item.get('cadence') or 'recurring'}{due_text}"
        )
    return lines


def _upcoming(db: Session, user_id) -> list[str]:
    try:
        payments = insights_service.get_upcoming_payments(db, user_id, days=7)
    except Exception:
        payments = []
    lines = []
    if payments:
        lines.append("Payments due in the next 7 days:")
        for payment in payments:
            kind = payment.get("account_subtype") or payment.get("account_type") or "account"
            due = payment.get("next_payment_due_date") or "unknown date"
            minimum = payment.get("minimum_payment_amount")
            minimum_text = f", minimum {_money(minimum)}" if minimum is not None else ""
            overdue = ", overdue" if payment.get("is_overdue") else ""
            lines.append(f"- {kind} due {due}{minimum_text}{overdue}")
    else:
        lines.append("No loan or card payments are due in the next 7 days.")
    return lines


def _overdue_count(db: Session, user_id) -> int:
    from app.models import AccountLiability

    return int(
        db.query(func.count(AccountLiability.id))
        .join(Account, AccountLiability.account_pk == Account.id)
        .join(Item, Account.item_id == Item.id)
        .filter(*_user_accounts(user_id), AccountLiability.is_overdue == True)
        .scalar()
        or 0
    )


def build_finance_catalog(db: Session, user_id) -> str:
    """Every summary block, in a stable order, with the rules stated once."""
    now = datetime.utcnow()
    today = now.date()
    days_in_month = calendar.monthrange(today.year, today.month)[1]
    current_key = now.strftime("%Y-%m")
    months = _month_buckets(db, user_id)

    sections = [
        "\n".join([
            f"Finance catalog as of {today.isoformat()}.",
            "These figures are already calculated. Do not recompute them.",
            "Spending, transfers out, fees, and refunds are shown as positive totals.",
            "Income is money in categorized as Income.",
            "Spending is money out except Transfer, Credit Card Payment, and Loan Payments.",
            "Those three categories are transfers, not spending.",
            "Refunds are money in on any category other than Income or a transfer.",
            "Net is income minus spending. Refunds are not added to income.",
            f"The newest month is incomplete: day {today.day} of {days_in_month}. "
            "Judge it by its pace against the trend of the earlier months, "
            "not by comparing its partial total with a full month.",
        ])
    ]

    overview = insights_service.get_overview(db, user_id)
    property_equity = overview.get("property_equity") or {}
    balance_lines = [
        "What is held and what is owed",
        f"Cash, depository accounts: {_money(overview.get('total_cash'))}",
        f"Investments: {_money(overview.get('total_investments'))}",
    ]
    if property_equity.get("property_count"):
        balance_lines.append(
            f"Property: {property_equity.get('property_count')}, "
            f"value {_money(property_equity.get('total_property_value'))}, "
            f"mortgage {_money(property_equity.get('total_mortgage_balance'))}, "
            f"equity {_money(property_equity.get('total_equity'))}"
        )
    else:
        balance_lines.append("Property: none on file.")
    balance_lines.extend(_balances(db, user_id))
    runway = overview.get("runway_months")
    if runway is None:
        balance_lines.append("Cash runway from the app: recent cashflow covers spending.")
    else:
        balance_lines.append(
            f"Cash runway from the app: {float(runway):.1f} months of cash at the recent spending rate."
        )
    sections.append("\n".join(balance_lines))

    windows = [
        ("Last 30 days", now - timedelta(days=30), now - timedelta(days=60)),
        ("Last 90 days", now - timedelta(days=90), now - timedelta(days=180)),
        ("Last 12 months", now - timedelta(days=365), now - timedelta(days=730)),
    ]
    for title, start, prior_start in windows:
        current = _bucket_for(db, user_id, start, now)
        prior = _bucket_for(db, user_id, prior_start, start)
        block = _flow_lines(title, current)
        block.append("Spending by category, compared with the period just before:")
        block.extend(_category_lines(current, prior, current.income))
        sections.append("\n".join(block))

    month_lines = ["Every month on file, oldest first."]
    if not months:
        month_lines.append("No posted transactions.")
    for key in sorted(months):
        bucket = months[key]
        largest = bucket.largest_category()
        largest_text = (
            f", largest category {largest[0]} {_money(largest[1])}" if largest else ""
        )
        incomplete = (
            f" Incomplete, day {today.day} of {days_in_month}."
            if key == current_key else ""
        )
        month_lines.append(
            f"- {key}: income {_money(bucket.income)}, spending {_money(bucket.spending)}, "
            f"transfers out {_money(bucket.transfer_out)}, refunds {_money(bucket.refunds)}, "
            f"net {_money(bucket.net)}{largest_text}.{incomplete}"
        )
    sections.append("\n".join(month_lines))

    complete = [key for key in sorted(months) if key != current_key]
    last_twelve = complete[-12:]
    over = [key for key in last_twelve if months[key].spending > months[key].income]
    fee_year = sum((months[key].fees for key in last_twelve), Decimal("0"))
    flag_lines = [
        "Flags already decided",
        f"Complete months on file: {len(complete)}.",
        f"Of the last {len(last_twelve)} complete months, {len(over)} had spending above income.",
    ]
    if over:
        flag_lines.append("Those months: " + ", ".join(over) + ".")
    flag_lines.append(f"Fees and charges in those months: {_money(fee_year)}.")
    flag_lines.append(f"Accounts marked overdue: {_overdue_count(db, user_id)}.")
    sections.append("\n".join(flag_lines))

    year_ago = now - timedelta(days=365)
    sections.append("\n".join(_income_sources(db, user_id, year_ago)))
    sections.append("\n".join(_subscriptions(db, user_id)))
    sections.append("\n".join(_upcoming(db, user_id)))
    sections.append("\n".join(_largest_charges(db, user_id, now - timedelta(days=90))))
    sections.append("\n".join(_irregular(db, user_id, year_ago)))
    sections.append("\n".join(_investing(db, user_id, year_ago)))
    return "\n\n".join(sections)
