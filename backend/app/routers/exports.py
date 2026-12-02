"""CSV export endpoints."""
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from sqlalchemy import and_, func, desc
import csv
import io

from app.database import get_db
from app.models import User, Account, Transaction, Holding, InvestmentTransaction, Item
from app.routers.auth import get_current_user

router = APIRouter(prefix="/exports", tags=["exports"])


@router.get("/transactions.csv")
def export_transactions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Export transactions as CSV."""
    transactions = db.query(Transaction).join(Account).join(Item).filter(
        Item.user_id == current_user.id,
        Account.is_active == True,
        Transaction.is_removed == False
    ).order_by(desc(Transaction.posted_at)).all()
    
    output = io.StringIO()
    writer = csv.writer(output)
    
    # Header
    writer.writerow([
        'Date', 'Account', 'Merchant', 'Category', 
        'Amount', 'Currency', 'Pending'
    ])
    
    # Data
    for txn in transactions:
        writer.writerow([
            txn.posted_at.strftime('%Y-%m-%d') if txn.posted_at else '',
            txn.account.name,
            txn.merchant_normalized or txn.merchant,
            txn.category,
            float(txn.amount),
            txn.currency,
            'Yes' if txn.is_pending else 'No'
        ])
    
    output.seek(0)
    
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=transactions.csv"}
    )


@router.get("/holdings.csv")
def export_holdings(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Export holdings as CSV."""
    # Get latest holdings
    subquery = db.query(
        Holding.account_pk,
        func.max(Holding.as_of).label('latest_as_of')
    ).group_by(Holding.account_pk).subquery()
    
    holdings = db.query(Holding).join(
        subquery,
        and_(
            Holding.account_pk == subquery.c.account_pk,
            Holding.as_of == subquery.c.latest_as_of
        )
    ).join(Account).join(Item).filter(
        Item.user_id == current_user.id,
        Account.is_active == True
    ).all()
    
    output = io.StringIO()
    writer = csv.writer(output)
    
    # Header
    writer.writerow([
        'As Of', 'Account', 'Symbol', 'Asset Class',
        'Quantity', 'Price', 'Value', 'Cost Basis'
    ])
    
    # Data
    for holding in holdings:
        writer.writerow([
            holding.as_of.strftime('%Y-%m-%d'),
            holding.account.name,
            holding.symbol,
            holding.asset_class,
            float(holding.quantity) if holding.quantity else '',
            float(holding.price) if holding.price else '',
            float(holding.value) if holding.value else '',
            float(holding.cost_basis) if holding.cost_basis else ''
        ])
    
    output.seek(0)
    
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=holdings.csv"}
    )


@router.get("/inv_txns.csv")
def export_investment_transactions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Export investment transactions as CSV."""
    inv_txns = db.query(InvestmentTransaction).join(Account).join(Item).filter(
        Item.user_id == current_user.id,
        Account.is_active == True
    ).order_by(desc(InvestmentTransaction.trade_date)).all()
    
    output = io.StringIO()
    writer = csv.writer(output)
    
    # Header
    writer.writerow([
        'Trade Date', 'Settle Date', 'Account', 'Symbol', 'Type',
        'Quantity', 'Price', 'Amount', 'Fees'
    ])
    
    # Data
    for inv_txn in inv_txns:
        writer.writerow([
            inv_txn.trade_date.strftime('%Y-%m-%d') if inv_txn.trade_date else '',
            inv_txn.settle_date.strftime('%Y-%m-%d') if inv_txn.settle_date else '',
            inv_txn.account.name,
            inv_txn.symbol,
            inv_txn.txn_type,
            float(inv_txn.quantity) if inv_txn.quantity else '',
            float(inv_txn.price) if inv_txn.price else '',
            float(inv_txn.amount) if inv_txn.amount else '',
            float(inv_txn.fees) if inv_txn.fees else ''
        ])
    
    output.seek(0)
    
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=inv_txns.csv"}
    )

