from infra.db import session
from domains.accounts.models import Account
from domains.configs.services import selected_currency
from domains.entries.balances import save_entry
from domains.entries.models import Entry
from domains.users.use_cases.registration import register_without_password


def make_user(name="alice", currency="eur"):
    return register_without_password(name, currency)


def make_account(user, name, results=Account.RESULT_ASSETS, parent=None, order=0):
    """Return the id of the new account."""
    with session() as db_session:
        account = Account(name=name, results=results, parent_id=parent, order=order, user_id=user.id)
        db_session.add(account)
        db_session.flush()
        return account.id


def make_entry(user, day, debit, credit, total, comment=""):
    with session() as db_session:
        entry = Entry(
            date=day,
            acc_dr_id=debit,
            acc_cr_id=credit,
            total=total,
            comment=comment,
            currency_id=selected_currency(user).id,
            user_id=user.id,
        )
        return save_entry(db_session, entry).id
