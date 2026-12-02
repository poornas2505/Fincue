"""Detect a card the bank stopped returning, then merge a replacement.

A matching charge is the same amount, bank description, and timestamp.
The new copy of a match is dropped and the old copy is kept. Charges only
on the new card after the old card ends are kept without review. A charge
in the overlapping stretch that does not pair must be waived before merging.
"""
from collections import defaultdict
from datetime import date, datetime
from typing import Dict, Iterable, Optional, Tuple
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import (
    Account,
    AccountLiability,
    AccountReview,
    Balance,
    EventLog,
    Holding,
    InvestmentTransaction,
    Item,
    Property,
    RecurringItem,
    Transaction,
    User,
)

ChargeKey = Tuple[Optional[date], object, str]
# A handful of identical charges can be a coincidence. A replaced card shares many.
MIN_OVERLAP_CHARGES = 5


def charge_key(posted_at, amount, merchant_normalized, merchant) -> ChargeKey:
    if isinstance(posted_at, datetime):
        day = posted_at.date()
    elif isinstance(posted_at, date):
        day = posted_at
    else:
        day = None
    name = (merchant_normalized or merchant or '').strip()
    return (day, amount, name)


def note_missing_accounts(db: Session, accounts: Iterable[Account], live_provider_ids: Iterable[str]) -> None:
    """Remember accounts a successful bank read did not return.

    An account the user chose to keep as inactive stays that way until the
    bank returns that same account again.
    """
    live = {provider_id for provider_id in live_provider_ids if provider_id}
    account_list = [account for account in accounts if account.is_active]
    if not account_list:
        return
    reviews = {
        review.account_pk: review
        for review in db.query(AccountReview).filter(
            AccountReview.account_pk.in_([account.id for account in account_list])
        ).all()
    }
    for account in account_list:
        review = reviews.get(account.id)
        if account.provider_account_id in live:
            if review is not None:
                db.delete(review)
            continue
        if review is not None and review.review_state == 'inactive':
            continue
        if review is None:
            db.add(AccountReview(account_pk=account.id, review_state='missing'))
        else:
            review.review_state = 'missing'


def stale_accounts_from_read(db: Session, accounts: Iterable[Account], live_provider_ids: Iterable[str]) -> list:
    """Accounts a successful read did not return, excluding ones kept inactive."""
    live = {provider_id for provider_id in live_provider_ids if provider_id}
    account_list = [
        account for account in accounts
        if account.is_active and account.provider_account_id not in live
    ]
    if not account_list:
        return []
    inactive_ids = {
        review.account_pk
        for review in db.query(AccountReview).filter(
            AccountReview.account_pk.in_([account.id for account in account_list]),
            AccountReview.review_state == 'inactive',
        ).all()
    }
    return [
        {'id': account.id, 'mask': account.mask, 'name': account.name}
        for account in account_list
        if account.id not in inactive_ids
    ]


def review_states_for(db: Session, account_ids: Iterable[UUID]) -> Dict[UUID, str]:
    ids = list(account_ids)
    if not ids:
        return {}
    return {
        review.account_pk: review.review_state
        for review in db.query(AccountReview).filter(AccountReview.account_pk.in_(ids)).all()
    }


def _owned_account(db: Session, user: User, account_id: UUID) -> Account:
    account = db.query(Account).join(Item).filter(
        Account.id == account_id,
        Item.user_id == user.id,
        Account.is_active == True,
    ).first()
    if not account:
        raise ValueError("Account not found")
    return account


def _raw(txn) -> dict:
    raw = getattr(txn, 'raw_json', None)
    return raw if isinstance(raw, dict) else {}


def _when(txn) -> Optional[datetime]:
    stamp = _raw(txn).get('datetime')
    if isinstance(stamp, str) and stamp:
        try:
            return datetime.fromisoformat(stamp.replace('Z', '+00:00')).replace(tzinfo=None)
        except ValueError:
            pass
    posted = getattr(txn, 'posted_at', None)
    if isinstance(posted, datetime):
        return posted
    return None


def _bank_description(txn) -> str:
    raw_name = _raw(txn).get('name')
    text = raw_name or getattr(txn, 'merchant', None) or ''
    return str(text).strip().upper()


def _pair_key(txn) -> tuple:
    stamp = _raw(txn).get('datetime')
    if not isinstance(stamp, str) or not stamp:
        posted = getattr(txn, 'posted_at', None)
        stamp = posted.date().isoformat() if isinstance(posted, datetime) else ''
    return (stamp, str(getattr(txn, 'amount', '')), _bank_description(txn))


def _active_rows(rows: Iterable) -> list:
    return [txn for txn in rows if not getattr(txn, 'is_removed', False)]


def plan_replacement(old_rows: Iterable, new_rows: Iterable) -> dict:
    """Pair the new card's pulled history with the old card.

    The overlap runs from the earliest new charge through the latest old
    charge. Matches drop the new row. New charges after the old card ends
    are the recent stretch. Anything unpaired inside the overlap is a
    mismatch for the user to review.
    """
    old_rows = _active_rows(old_rows)
    new_rows = _active_rows(new_rows)
    new_times = [moment for txn in new_rows if (moment := _when(txn)) is not None]
    old_times = [moment for txn in old_rows if (moment := _when(txn)) is not None]
    new_start = min(new_times) if new_times else None
    old_end = max(old_times) if old_times else None

    new_start_day = new_start.date() if new_start is not None else None
    old_end_day = old_end.date() if old_end is not None else None

    def in_overlap(txn) -> bool:
        moment = _when(txn)
        if moment is None or new_start_day is None or old_end_day is None:
            return False
        return new_start_day <= moment.date() <= old_end_day

    available: dict = defaultdict(list)
    for txn in new_rows:
        if in_overlap(txn):
            available[_pair_key(txn)].append(txn)

    matched_old = []
    matched_new = []
    mismatches = []
    older = []
    for txn in old_rows:
        moment = _when(txn)
        if new_start_day is not None and moment is not None and moment.date() < new_start_day:
            older.append(txn)
            continue
        if not in_overlap(txn):
            mismatches.append(('old', txn))
            continue
        bucket = available.get(_pair_key(txn))
        if bucket:
            matched_old.append(txn)
            matched_new.append(bucket.pop(0))
        else:
            mismatches.append(('old', txn))

    recent = []
    for txn in new_rows:
        moment = _when(txn)
        if old_end_day is not None and moment is not None and moment.date() > old_end_day:
            recent.append(txn)
            continue
        if in_overlap(txn):
            continue
        mismatches.append(('new', txn))
    for leftover in available.values():
        mismatches.extend(('new', txn) for txn in leftover)

    return {
        'matched_old': matched_old,
        'matched_new': matched_new,
        'older': older,
        'recent': recent,
        'mismatches': mismatches,
        'new_start': new_start,
        'old_end': old_end,
    }


def _mismatch_payload(txn, side: str) -> dict:
    moment = _when(txn)
    return {
        'id': txn.id,
        'side': side,
        'posted_at': moment,
        'merchant': txn.merchant_normalized or txn.merchant,
        'bank_description': _bank_description(txn),
        'amount': txn.amount,
    }


def _rows_for(db: Session, account_id: UUID) -> list:
    return db.query(Transaction).filter(Transaction.account_pk == account_id).all()


def _summary(plan: dict) -> dict:
    mismatches = [
        _mismatch_payload(txn, side)
        for side, txn in plan['mismatches']
    ]
    oldest = None
    for txn in plan['older']:
        moment = _when(txn)
        if moment is not None and (oldest is None or moment < oldest):
            oldest = moment
    return {
        'overlap_charges': len(plan['matched_new']),
        'only_old_charges': len(plan['older']),
        'only_new_charges': len(plan['recent']),
        'oldest_only_old': oldest.date() if oldest is not None else None,
        'needs_review': bool(mismatches),
        'mismatches': mismatches,
    }


def preview_replacement(db: Session, user: User, old_account_id: UUID) -> Optional[dict]:
    """Best live account on the same connection that repeats this card's charges."""
    old = _owned_account(db, user, old_account_id)
    others = db.query(Account).filter(
        Account.item_id == old.item_id,
        Account.id != old.id,
        Account.is_active == True,
    ).all()
    old_rows = _rows_for(db, old.id)
    best = None
    best_summary = None
    for candidate in others:
        if old.type and candidate.type and old.type != candidate.type:
            continue
        summary = _summary(plan_replacement(old_rows, _rows_for(db, candidate.id)))
        if summary['overlap_charges'] < MIN_OVERLAP_CHARGES:
            continue
        if best_summary is None or summary['overlap_charges'] > best_summary['overlap_charges']:
            best = candidate
            best_summary = summary
    if best is None:
        return None
    return {
        'old_account_id': old.id,
        'new_account_id': best.id,
        'old_mask': old.mask,
        'new_mask': best.mask,
        'old_name': old.name,
        'new_name': best.name,
        **best_summary,
    }


def keep_account_inactive(db: Session, user: User, account_id: UUID) -> dict:
    """Stop asking about this account and leave every transaction where it is."""
    account = _owned_account(db, user, account_id)
    review = db.query(AccountReview).filter(AccountReview.account_pk == account.id).first()
    if review is None:
        review = AccountReview(account_pk=account.id, review_state='inactive')
        db.add(review)
    else:
        review.review_state = 'inactive'
    db.add(EventLog(
        user_id=user.id,
        item_id=account.item_id,
        event='account_kept_inactive',
        payload={'mask': account.mask},
    ))
    db.commit()
    return {'account_id': account.id, 'mask': account.mask, 'review_state': 'inactive'}


def merge_replacement(
    db: Session,
    user: User,
    old_account_id: UUID,
    new_account_id: UUID,
    waived_transaction_ids: Optional[Iterable[int]] = None,
) -> dict:
    """Move the old card's charges onto the new card, then remove the old card row.

    A matching charge drops the new copy. Charges only on the new card after
    the old card ends stay. A mismatch inside the overlap blocks the merge
    until each one is waived.
    """
    if old_account_id == new_account_id:
        raise ValueError("Choose two different accounts")
    old = _owned_account(db, user, old_account_id)
    new = _owned_account(db, user, new_account_id)
    if old.item_id != new.item_id:
        raise ValueError("These accounts are not on the same bank connection")

    old_rows = _rows_for(db, old.id)
    plan = plan_replacement(old_rows, _rows_for(db, new.id))
    waived = {int(txn_id) for txn_id in (waived_transaction_ids or [])}
    mismatch_ids = {txn.id for _side, txn in plan['mismatches']}
    if not mismatch_ids <= waived:
        raise ValueError("Review the charges that do not match before merging.")

    delete_ids = [txn.id for txn in plan['matched_new']]
    move_ids = [txn.id for txn in old_rows if not txn.is_removed]
    overlap_kept = len(plan['matched_new'])

    if delete_ids:
        db.query(Transaction).filter(Transaction.id.in_(delete_ids)).delete(synchronize_session=False)
    if move_ids:
        db.query(Transaction).filter(Transaction.id.in_(move_ids)).update(
            {Transaction.account_pk: new.id},
            synchronize_session=False,
        )
    moved = len(move_ids)
    db.expire_all()

    for model in (Holding, InvestmentTransaction, RecurringItem):
        db.query(model).filter(model.account_pk == old.id).update(
            {model.account_pk: new.id},
            synchronize_session=False,
        )
    db.query(Property).filter(Property.mortgage_account_id == old.id).update(
        {Property.mortgage_account_id: new.id},
        synchronize_session=False,
    )
    db.query(Balance).filter(Balance.account_pk == old.id).delete(synchronize_session=False)
    db.query(AccountLiability).filter(AccountLiability.account_pk == old.id).delete(synchronize_session=False)
    db.query(AccountReview).filter(AccountReview.account_pk == old.id).delete(synchronize_session=False)
    old_mask = old.mask
    new_mask = new.mask
    new_id = new.id
    item_id = new.item_id
    db.query(Account).filter(Account.id == old.id).delete(synchronize_session=False)
    db.add(EventLog(
        user_id=user.id,
        item_id=item_id,
        event='account_replaced',
        payload={
            'old_mask': old_mask,
            'new_mask': new_mask,
            'moved': moved,
            'overlap_kept': overlap_kept,
        },
    ))
    db.commit()
    return {
        'new_account_id': new_id,
        'new_mask': new_mask,
        'old_mask': old_mask,
        'moved': moved,
        'overlap_kept': overlap_kept,
    }
