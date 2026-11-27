from decimal import Decimal

from domains.accounts.models import AccountBalance
from domains.entries.models import Entry
from sqlalchemy import func, select


def update_balance(db_session, account_id, currency_id):
    """The balance of an account is the sum of its debits minus the sum of its credits."""

    def total_of(column):
        query = select(func.sum(Entry.total, type_=Entry.total.type)).where(column == account_id, Entry.currency_id == currency_id)
        return db_session.scalar(query) or Decimal(0)

    query = select(AccountBalance).where(AccountBalance.acc_id == account_id, AccountBalance.currency_id == currency_id)
    balance = db_session.scalar(query)
    if balance is None:
        balance = AccountBalance(acc_id=account_id, currency_id=currency_id)
        db_session.add(balance)
    balance.total = total_of(Entry.acc_dr_id) - total_of(Entry.acc_cr_id)


def save_entry(db_session, entry):
    """Save a new entry and update the balances of both accounts. Entries must not be added in any other way."""
    db_session.add(entry)
    db_session.flush()
    update_balance(db_session, entry.acc_dr_id, entry.currency_id)
    update_balance(db_session, entry.acc_cr_id, entry.currency_id)
    return entry
