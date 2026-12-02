#!/usr/bin/env python3
"""Fill a local database with a synthetic demo household.

Creates one user with a year of made-up bank, card, mortgage and brokerage
activity, a home, two confirmed trips and a finance note, so every page of the
app has something to show without linking a real bank through Plaid. All
names, accounts, amounts and addresses are invented.

Run from the backend folder, against a local development database only:

    python scripts/seed_demo_data.py            # create the demo user (fails if it exists)
    python scripts/seed_demo_data.py --reset    # delete the demo user's data first

Then sign in at http://localhost:3000 with the printed email and password.

The script creates the tables with SQLAlchemy if the database has none, so it
also works on a fresh database. The data is generated from a fixed random seed,
relative to today's date, so screenshots stay comparable between runs.
"""
import argparse
import os
import random
import sys
import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dateutil.relativedelta import relativedelta  # noqa: E402
from sqlalchemy import inspect  # noqa: E402

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.models import (  # noqa: E402
    Account, AccountLiability, Balance, EventLog, FinanceReview, Holding,
    InvestmentTransaction, Item, Property, RefreshToken, SubscriptionState,
    Transaction, Trip, User,
)
from app.security import encryption, hash_password  # noqa: E402

DEMO_EMAIL = "demo@example.com"
DEMO_PASSWORD = "fincue-demo-2026"
DEMO_NAME = "Riley Parker"
HOME_CITY, HOME_STATE, HOME_ZIP = "San Mateo", "CA", "94401"

# Institution ids the app already knows how to name without calling Plaid.
CHASE, BOFA, ETRADE = "ins_109508", "ins_109509", "ins_129473"

rng = random.Random(20261202)
TODAY = date.today()
NOW = datetime.now(timezone.utc).replace(tzinfo=None)
START = (TODAY - relativedelta(months=11)).replace(day=1)


def money(value) -> Decimal:
    return Decimal(str(round(value, 2)))


def at(day: date, hour: int = 12) -> datetime:
    return datetime.combine(day, time(hour, rng.randint(0, 59)))


def days_between(start: date, end: date):
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


def month_starts(start: date, end: date):
    current = start.replace(day=1)
    while current <= end:
        yield current
        current += relativedelta(months=1)


class Seeder:
    def __init__(self, db, user):
        self.db = db
        self.user = user
        self.txn_counter = 0

    # ---- accounts ---------------------------------------------------------

    def item(self, institution_id: str) -> Item:
        item = Item(
            user_id=self.user.id,
            institution_id=institution_id,
            plaid_item_id=f"demo-item-{institution_id}",
            access_token_enc=encryption.encrypt(f"access-demo-{uuid.uuid4()}", self.user.id),
            status="active",
            last_sync_at=NOW - timedelta(minutes=12),
        )
        self.db.add(item)
        self.db.flush()
        return item

    def account(self, item: Item, name: str, mask: str, type_: str, subtype: str) -> Account:
        account = Account(
            item_id=item.id,
            institution_id=item.institution_id,
            provider_account_id=f"demo-{mask}",
            persistent_account_id=f"demo-persistent-{mask}",
            name=name,
            mask=mask,
            type=type_,
            subtype=subtype,
        )
        self.db.add(account)
        self.db.flush()
        return account

    def balances(self, account: Account, monthly_values, available=None, credit_limit=None):
        """One snapshot per month (the app sums snapshots per month), the last one now."""
        months = list(month_starts(START, TODAY))
        for month, value in zip(months, monthly_values):
            is_current = month.year == TODAY.year and month.month == TODAY.month
            as_of = NOW - timedelta(minutes=12) if is_current else at(month + timedelta(days=27), 23)
            self.db.add(Balance(
                account_pk=account.id,
                as_of=as_of,
                current=money(value),
                available=money(available(value)) if available else None,
                credit_limit=money(credit_limit) if credit_limit else None,
            ))

    # ---- transactions -----------------------------------------------------

    def txn(self, account: Account, day: date, merchant: str, amount: float, category: str,
            city: str | None = HOME_CITY, state: str | None = HOME_STATE,
            online: bool | None = None, trip: Trip | None = None, pending: bool = False):
        if day > TODAY:
            return
        self.txn_counter += 1
        when = at(day, rng.randint(8, 21))
        if online is None:
            online = city is None
        self.db.add(Transaction(
            account_pk=account.id,
            provider_transaction_id=f"demo-txn-{self.txn_counter:06d}",
            posted_at=None if pending else when,
            pending_at=when if pending else None,
            amount=money(amount),
            merchant=merchant,
            merchant_normalized=merchant,
            category=category,
            is_pending=pending,
            city=None if online else city,
            state=None if online else state,
            country=None if online else "US",
            is_online=online,
            trip_id=trip.id if trip else None,
            raw_json={"demo": True, "location": {"city": city, "region": state} if not online else {}},
        ))


def build(db, user):
    s = Seeder(db, user)
    months = list(month_starts(START, TODAY))
    n = len(months)

    # ---- institutions and accounts -----------------------------------------
    chase = s.item(CHASE)
    bofa = s.item(BOFA)
    etrade = s.item(ETRADE)

    checking = s.account(chase, "Everyday Checking", "4821", "depository", "checking")
    savings = s.account(chase, "High-Yield Savings", "1177", "depository", "savings")
    card = s.account(chase, "Sapphire Rewards Visa", "9034", "credit", "credit card")
    mortgage = s.account(bofa, "Home Mortgage", "3390", "loan", "mortgage")
    brokerage = s.account(etrade, "Individual Brokerage", "6612", "investment", "brokerage")
    roth = s.account(etrade, "Roth IRA", "2045", "investment", "roth")

    # ---- trips (two confirmed, one left for the app to suggest) ------------
    hawaii_start = TODAY - timedelta(days=125)
    nyc_start = TODAY - timedelta(days=58)
    seattle_start = TODAY - timedelta(days=24)
    hawaii = Trip(user_id=user.id, name="Maui family vacation", location="Hawaii",
                  start_date=hawaii_start, end_date=hawaii_start + timedelta(days=6), is_confirmed=True)
    nyc = Trip(user_id=user.id, name="NYC long weekend", location="New York, NY",
               start_date=nyc_start, end_date=nyc_start + timedelta(days=3), is_confirmed=True)
    db.add_all([hawaii, nyc])
    db.flush()

    # Savings transfers vary month to month, so they are not read as a subscription.
    savings_transfers = {m: rng.choice([500.0, 750.0, 1000.0, 1250.0]) for m in months}

    # ---- checking: pay, mortgage, utilities, card payments ------------------
    for month in months:
        for payday in (1, 15):
            s.txn(checking, month.replace(day=payday), "Northwind Labs Payroll", 4385.12, "Income", online=True)
        s.txn(checking, month.replace(day=1), "Mortgage Payment - Bank of America", -2864.00, "Loan Payments", online=True)
        transfer = savings_transfers[month]
        s.txn(checking, month.replace(day=3), "Transfer to High-Yield Savings", -transfer, "Transfer", online=True)
        s.txn(checking, month.replace(day=12), "Bay Area Power & Gas", -rng.uniform(96, 188), "Bills & Utilities", online=True)
        s.txn(checking, month.replace(day=18), "Peninsula Water District", -rng.uniform(48, 74), "Bills & Utilities", online=True)
        s.txn(checking, month.replace(day=21), "Sonic Fiber Internet", -70.00, "Bills & Utilities", online=True)
        s.txn(checking, month.replace(day=22), "T-Mobile", -95.00, "Bills & Utilities", online=True)
        s.txn(checking, month.replace(day=25), "Chase Card Autopay Payment", -rng.uniform(2600, 3400), "Credit Card Payment", online=True)
        if month.month in (3, 6, 9, 12):
            s.txn(checking, month.replace(day=8), "State Farm Insurance", -412.00, "Bills & Utilities", online=True)

    # ---- savings: transfers in and interest --------------------------------
    for month in months:
        s.txn(savings, month.replace(day=3), "Transfer from Everyday Checking", savings_transfers[month], "Transfer", online=True)
        s.txn(savings, month.replace(day=28), "Interest Payment", rng.uniform(88, 104), "Income", online=True)

    # ---- card: subscriptions ------------------------------------------------
    subscriptions = [
        ("Netflix", -15.49, 4, "Entertainment"),
        ("Spotify", -11.99, 9, "Entertainment"),
        ("Adobe Creative Cloud", -59.99, 14, "Software"),
        ("iCloud+", -2.99, 17, "Software"),
        ("Peloton App", -24.00, 6, "Fitness & Sports"),
        ("New York Times", -17.00, 20, "Education"),
    ]
    for merchant, amount, day, category in subscriptions:
        for month in months:
            s.txn(card, month.replace(day=day), merchant, amount, category, online=True)

    # ---- card: everyday spending --------------------------------------------
    trip_days = {}
    for d in days_between(hawaii.start_date, hawaii.end_date):
        trip_days[d] = hawaii
    for d in days_between(nyc.start_date, nyc.end_date):
        trip_days[d] = nyc
    for d in days_between(seattle_start, seattle_start + timedelta(days=2)):
        trip_days[d] = "seattle"

    coffee = ["Starbucks", "Blue Bottle Coffee", "Philz Coffee"]
    lunch = ["Chipotle", "Sweetgreen", "Tender Greens", "Panera Bread"]
    dinner = ["Tacolicious", "Sushi Sora", "Pasta Moon", "Rangoon Ruby", "The Counter"]
    groceries = [("Trader Joe's", 45, 110), ("Whole Foods Market", 60, 160), ("Safeway", 35, 95)]
    shopping = [("Amazon", 18, 140, True), ("Target", 25, 120, False), ("REI", 40, 220, False),
                ("Uniqlo", 30, 110, False), ("Apple Store", 29, 199, False)]

    for d in days_between(START, TODAY):
        if d in trip_days:
            continue
        weekend = d.weekday() >= 5
        if not weekend and rng.random() < 0.55:
            s.txn(card, d, rng.choice(coffee), -rng.uniform(4.5, 8.75), "Food & Dining")
        if not weekend and rng.random() < 0.35:
            s.txn(card, d, rng.choice(lunch), -rng.uniform(11, 19), "Food & Dining")
        if rng.random() < (0.35 if weekend else 0.12):
            s.txn(card, d, rng.choice(dinner), -rng.uniform(38, 120), "Food & Dining")
        if d.weekday() in (2, 6) and rng.random() < 0.8:
            name, lo, hi = rng.choice(groceries)
            s.txn(card, d, name, -rng.uniform(lo, hi), "Groceries")
        if d.weekday() == 5 and rng.random() < 0.5:
            s.txn(card, d, "Costco", -rng.uniform(110, 260), "Groceries")
        if rng.random() < 0.1:
            s.txn(card, d, rng.choice(["Shell", "Chevron"]), -rng.uniform(42, 68), "Gas & Fuel")
        if rng.random() < 0.08:
            s.txn(card, d, rng.choice(["Uber", "Lyft"]), -rng.uniform(12, 38), "Transportation", online=True)
        if not weekend and rng.random() < 0.15:
            s.txn(card, d, "Caltrain", -rng.uniform(7.5, 11.25), "Transportation")
        if rng.random() < 0.12:
            name, lo, hi, online = rng.choice(shopping)
            s.txn(card, d, name, -rng.uniform(lo, hi), "Shopping", online=online)
        if rng.random() < 0.03:
            s.txn(card, d, "Home Depot", -rng.uniform(25, 180), "Home & Garden")
        if rng.random() < 0.025:
            s.txn(card, d, "CVS Pharmacy", -rng.uniform(9, 45), "Healthcare")
        if weekend and rng.random() < 0.06:
            if rng.random() < 0.5:
                s.txn(card, d, "AMC Theatres", -rng.uniform(28, 64), "Entertainment")
            else:
                s.txn(card, d, "Ticketmaster", -rng.uniform(60, 140), "Entertainment", online=True)
        if rng.random() < 0.02:
            s.txn(card, d, "Great Clips", -32.00, "Personal Care")
    for month in months:
        s.txn(card, month.replace(day=11), "Bay Club Fitness", -129.00, "Fitness & Sports")
        if rng.random() < 0.3:
            s.txn(card, month.replace(day=16), "Amazon", 24.99, "Refund", online=True)
    s.txn(card, TODAY - timedelta(days=1), "Whole Foods Market", -86.42, "Groceries", pending=True)
    s.txn(card, TODAY, "Blue Bottle Coffee", -6.25, "Food & Dining", pending=True)

    # ---- trips -------------------------------------------------------------
    h0 = hawaii.start_date
    s.txn(card, h0 - timedelta(days=40), "Hawaiian Airlines", -1284.60, "Travel", online=True, trip=hawaii)
    s.txn(card, h0, "Hertz Kahului Airport", -412.88, "Travel", "Kahului", "HI", trip=hawaii)
    s.txn(card, h0 + timedelta(days=6), "Wailea Beach Resort", -2316.40, "Travel", "Wailea", "HI", trip=hawaii)
    for i, (m, a, cat, city) in enumerate([
        ("Mama's Fish House", -268.50, "Food & Dining", "Paia"),
        ("Foodland Kihei", -142.37, "Groceries", "Kihei"),
        ("Maui Ocean Center", -164.00, "Entertainment", "Wailuku"),
        ("Leoda's Kitchen and Pie Shop", -58.20, "Food & Dining", "Lahaina"),
        ("Snorkel Bob's", -96.00, "Entertainment", "Kihei"),
        ("Monkeypod Kitchen", -187.45, "Food & Dining", "Wailea"),
        ("Island Gourmet Markets", -64.18, "Groceries", "Kaanapali"),
        ("Shell Kihei", -61.30, "Gas & Fuel", "Kihei"),
    ]):
        s.txn(card, h0 + timedelta(days=i % 7), m, a, cat, city, "HI", trip=hawaii)

    n0 = nyc.start_date
    s.txn(card, n0 - timedelta(days=21), "JetBlue Airways", -612.40, "Travel", online=True, trip=nyc)
    s.txn(card, n0 + timedelta(days=3), "The Ludlow Hotel", -1088.00, "Travel", "New York", "NY", trip=nyc)
    for i, (m, a, cat) in enumerate([
        ("Joe's Pizza", -18.50, "Food & Dining"),
        ("Russ & Daughters", -46.75, "Food & Dining"),
        ("MTA OMNY", -34.00, "Transportation"),
        ("The Metropolitan Museum of Art", -60.00, "Entertainment"),
        ("Shubert Theatre Box Office", -298.00, "Entertainment"),
        ("Katz's Delicatessen", -52.30, "Food & Dining"),
        ("Strand Bookstore", -41.12, "Shopping"),
        ("Yellow Cab NYC", -38.60, "Transportation"),
    ]):
        s.txn(card, n0 + timedelta(days=i % 4), m, a, cat, "New York", "NY", trip=nyc)

    for i, (m, a, cat) in enumerate([
        ("Pike Place Chowder", -38.90, "Food & Dining"),
        ("Hotel Theodore", -489.00, "Travel"),
        ("Space Needle", -78.00, "Entertainment"),
        ("Elliott Bay Book Company", -27.45, "Shopping"),
        ("Din Tai Fung Seattle", -64.20, "Food & Dining"),
    ]):
        s.txn(card, seattle_start + timedelta(days=i % 3), m, a, cat, "Seattle", "WA")
    s.txn(card, seattle_start - timedelta(days=12), "Alaska Airlines", -318.40, "Travel", online=True)

    # ---- balances ------------------------------------------------------------
    s.balances(checking, [6200 + i * 310 + rng.uniform(-900, 900) for i in range(n)],
               available=lambda v: v - rng.uniform(0, 150))
    s.balances(savings, [24000 + i * 840 for i in range(n)], available=lambda v: v)
    s.balances(card, [rng.uniform(1900, 3300) for _ in range(n - 1)] + [2184.37],
               available=lambda v: 18000 - v, credit_limit=18000)
    mortgage_start = 418_900.0
    s.balances(mortgage, [mortgage_start - i * 1015 for i in range(n)])

    # ---- liabilities ---------------------------------------------------------
    db.add(AccountLiability(
        account_pk=card.id,
        last_statement_balance=money(2871.64),
        last_statement_issue_date=TODAY - timedelta(days=22),
        next_payment_due_date=TODAY + timedelta(days=4),
        minimum_payment_amount=money(40.00),
        last_payment_amount=money(3012.18),
        last_payment_date=TODAY - timedelta(days=27),
        is_overdue=False,
        as_of=NOW - timedelta(minutes=12),
    ))
    next_first = (TODAY + relativedelta(months=1)).replace(day=1)
    db.add(AccountLiability(
        account_pk=mortgage.id,
        next_payment_due_date=next_first,
        minimum_payment_amount=money(2864.00),
        last_payment_amount=money(2864.00),
        last_payment_date=TODAY.replace(day=1),
        is_overdue=False,
        as_of=NOW - timedelta(minutes=12),
    ))

    # ---- investments ---------------------------------------------------------
    portfolios = {
        brokerage: [
            ("VTI", "equity", 182.4, 318.42, 241.10, 1.84),
            ("VXUS", "equity", 240.0, 71.36, 58.92, -0.41),
            ("AAPL", "equity", 55.0, 268.15, 171.40, 0.92),
            ("MSFT", "equity", 30.0, 512.80, 338.25, 1.27),
            ("NVDA", "equity", 64.0, 188.62, 61.30, 3.15),
            ("BND", "fixed income", 150.0, 74.18, 72.55, 0.08),
            ("CASH", "cash", 3215.44, 1.00, 1.00, 0.0),
        ],
        roth: [
            ("VOO", "equity", 48.25, 592.10, 418.75, 1.71),
            ("QQQ", "equity", 22.0, 598.34, 389.60, 2.08),
            ("SCHD", "equity", 210.0, 28.41, 25.12, 0.35),
        ],
    }
    for account, holdings in portfolios.items():
        values = []
        for symbol, asset_class, qty, price, cost, change_pct in holdings:
            value = qty * price
            values.append(value)
            live_price = price * (1 + change_pct / 100)
            db.add(Holding(
                account_pk=account.id,
                as_of=TODAY,
                symbol=symbol,
                asset_class=asset_class,
                quantity=Decimal(str(qty)),
                price=Decimal(str(price)),
                value=money(value),
                cost_basis=money(qty * cost),
                live_price=None if symbol == "CASH" else Decimal(str(round(live_price, 4))),
                live_change=None if symbol == "CASH" else Decimal(str(round(live_price - price, 4))),
                live_change_percent=None if symbol == "CASH" else Decimal(str(change_pct)),
                live_value=None if symbol == "CASH" else money(qty * live_price),
                live_updated=None if symbol == "CASH" else NOW - timedelta(minutes=3),
                market_state="REGULAR",
                price_source="demo",
                raw_json={"demo": True},
            ))
        total = sum(values)
        growth = [total * (0.78 + 0.22 * (i / (n - 1))) * (1 + rng.uniform(-0.025, 0.025)) for i in range(n - 1)]
        s.balances(account, growth + [total], available=lambda v: v)

    inv_counter = 0
    for account, holdings in portfolios.items():
        for month in months:
            for symbol, *_ in holdings[:3]:
                if symbol == "CASH":
                    continue
                inv_counter += 1
                price = next(h[3] for h in holdings if h[0] == symbol) * rng.uniform(0.8, 1.0)
                qty = round(500 / price, 4)
                trade = month.replace(day=5)
                if trade > TODAY:
                    continue
                db.add(InvestmentTransaction(
                    account_pk=account.id,
                    provider_investment_transaction_id=f"demo-inv-{inv_counter:05d}",
                    symbol=symbol, txn_type="buy", trade_date=trade, settle_date=trade + timedelta(days=1),
                    quantity=Decimal(str(qty)), price=money(price), amount=money(-qty * price), fees=money(0),
                    raw_json={"demo": True},
                ))
            if month.month in (3, 6, 9, 12):
                for symbol in ("VTI", "VOO", "SCHD", "BND"):
                    if symbol in [h[0] for h in holdings]:
                        inv_counter += 1
                        trade = month.replace(day=24)
                        if trade > TODAY:
                            continue
                        db.add(InvestmentTransaction(
                            account_pk=account.id,
                            provider_investment_transaction_id=f"demo-inv-{inv_counter:05d}",
                            symbol=symbol, txn_type="dividend", trade_date=trade, settle_date=trade,
                            quantity=Decimal("0"), price=money(0), amount=money(rng.uniform(40, 160)), fees=money(0),
                            raw_json={"demo": True},
                        ))

    # ---- property ------------------------------------------------------------
    db.add(Property(
        user_id=user.id,
        address="742 Juniper Hollow Lane",
        city=HOME_CITY, state=HOME_STATE, zip_code=HOME_ZIP,
        current_value=money(1_248_000), zestimate=money(1_248_000), rent_estimate=money(5_450),
        property_type="Single Family", bedrooms=3, bathrooms=Decimal("2.0"),
        square_feet=1_720, lot_size=money(5_600), year_built=1958,
        last_sold_date=date(TODAY.year - 5, 6, 14), last_sold_price=money(1_065_000),
        mortgage_account_id=mortgage.id,
        price_history=[
            {"date": f"{TODAY.year - 5}-06-14", "event": "Sold", "price": 1065000},
            {"date": f"{TODAY.year - 5}-05-02", "event": "Listed for sale", "price": 1049000},
        ],
        zillow_id="demo-property-1",
    ))

    # ---- the finance note the Overview page shows ---------------------------
    db.add(FinanceReview(
        user_id=user.id,
        created_at=NOW - timedelta(minutes=20),
        model="fincue-health",
        assessment=(
            "Income has been steady at about $8,770 a month, and you have moved between "
            "$500 and $1,250 into High-Yield Savings every month without missing one. Cash on hand "
            "covers more than six months of spending, which is a comfortable cushion.\n\n"
            "Dining out is the largest flexible category and has crept up over the last "
            "three months. Coffee alone averages around $70 a month.\n\n"
            "The Sapphire Rewards Visa statement of $2,871.64 is due in 4 days; autopay "
            "has paid the full balance every month so far.\n\n"
            "Six subscriptions add up to about $131 a month. Adobe Creative Cloud is the "
            "largest; worth checking you still use it."
        ),
        catalog_chars=18_420,
    ))

    db.commit()
    return s.txn_counter


def delete_user_data(db, user):
    account_ids = [a.id for item in user.items for a in item.accounts]
    if account_ids:
        for model in (Transaction, Balance, Holding, InvestmentTransaction, AccountLiability):
            db.query(model).filter(model.account_pk.in_(account_ids)).delete(synchronize_session=False)
    db.query(Property).filter(Property.user_id == user.id).delete(synchronize_session=False)
    db.query(Trip).filter(Trip.user_id == user.id).delete(synchronize_session=False)
    db.query(FinanceReview).filter(FinanceReview.user_id == user.id).delete(synchronize_session=False)
    db.query(SubscriptionState).filter(SubscriptionState.user_id == user.id).delete(synchronize_session=False)
    db.query(EventLog).filter(EventLog.user_id == user.id).delete(synchronize_session=False)
    db.query(RefreshToken).filter(RefreshToken.user_id == user.id).delete(synchronize_session=False)
    db.delete(user)  # cascades to its items and their accounts
    db.commit()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset", action="store_true", help="delete the demo user and its data first")
    parser.add_argument("--email", default=DEMO_EMAIL)
    parser.add_argument("--password", default=DEMO_PASSWORD)
    args = parser.parse_args()

    if not inspect(engine).has_table("users"):
        print("No tables found; creating them from the models.")
        Base.metadata.create_all(bind=engine)

    db = SessionLocal()
    try:
        existing = db.query(User).filter(User.email == args.email.lower()).first()
        if existing:
            if not args.reset:
                sys.exit(f"{args.email} already exists. Run with --reset to replace its data.")
            delete_user_data(db, existing)

        user = User(
            email=args.email.lower(),
            name=DEMO_NAME,
            first_name=DEMO_NAME.split()[0],
            password_hash=hash_password(args.password),
            tier="Pro",
            city=HOME_CITY, state=HOME_STATE, zipcode=HOME_ZIP, country="US",
            email_verified_at=NOW,
            created_at=NOW - relativedelta(months=13),
        )
        db.add(user)
        db.flush()
        count = build(db, user)
    finally:
        db.close()

    print(f"Seeded {count} transactions for {args.email}.")
    print(f"Sign in at http://localhost:3000 with {args.email} / {args.password}")


if __name__ == "__main__":
    main()
