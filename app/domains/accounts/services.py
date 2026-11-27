from infra.db import session
from infra.errors import ValidationError
from domains.accounts.entities import Account, AccountGroup, Balance, BalanceGroup
from domains.accounts.models import Account as AccountModel
from domains.accounts.models import AccountBalance, AccountSymbol
from sqlalchemy import select
from sqlalchemy.orm import joinedload


class AccountTree:
    """The accounts of a user and how they belong together."""

    def __init__(self, db_session, user_id):
        self.accounts = {a.id: a for a in db_session.scalars(select(AccountModel).where(AccountModel.user_id == user_id))}

    def __getitem__(self, account_id):
        return self.accounts[account_id]

    def path(self, account_id):
        """The ids from the main account down to the account."""
        ids = [account_id]
        while (parent_id := self.accounts[ids[0]].parent_id) is not None:
            ids.insert(0, parent_id)
        return ids

    def main_id(self, account_id):
        return self.path(account_id)[0]

    def sub_name(self, account_id):
        """The name of a subaccount below its main account."""
        return " / ".join(self.accounts[pk].name for pk in self.path(account_id)[1:])


def list_account_groups(user):
    query = select(AccountModel).where(AccountModel.user_id == user.id).order_by(AccountModel.order, AccountModel.id)
    with session() as db_session:
        models = db_session.scalars(query).all()
        children = {}
        for model in models:
            children.setdefault(model.parent_id, []).append(model)

        symbols = account_symbols(db_session, user.id)

        def entity(model):
            return Account(
                id=model.id, name=model.name, children=tuple(map(entity, children.get(model.id, []))), symbol=symbols.get(model.id, "")
            )

        return [
            AccountGroup(label=label, accounts=tuple(entity(model) for model in children.get(None, []) if model.results == results))
            for results, label in AccountModel.RESULT_TYPES
        ]


def list_balance_groups(user, currency):
    """Return the current non-zero balances of assets, plans and debts. Groups without any are left out."""
    query = (
        select(AccountBalance)
        .join(AccountBalance.acc)
        .where(AccountModel.user_id == user.id, AccountBalance.currency_id == currency.id, AccountBalance.total != 0)
        .options(joinedload(AccountBalance.acc).joinedload(AccountModel.parent))
        .order_by(AccountModel.order, AccountModel.id)
    )
    labels = dict(AccountModel.RESULT_TYPES)
    groups = []
    with session() as db_session:
        models = db_session.scalars(query).all()
        for results in (AccountModel.RESULT_ASSETS, AccountModel.RESULT_PLANS, AccountModel.RESULT_DEBTS):
            balances = tuple(
                Balance(account=f"{model.acc.parent.name} / {model.acc.name}" if model.acc.parent else model.acc.name, total=model.total)
                for model in models
                if model.acc.results == results
            )
            if balances:
                groups.append(BalanceGroup(label=labels[results], balances=balances))
    return groups


def account_symbols(db_session, user_id):
    """Map account ids to their symbols."""
    query = select(AccountSymbol.acc_id, AccountSymbol.symbol).join(AccountModel, AccountModel.id == AccountSymbol.acc_id)
    return dict(db_session.execute(query.where(AccountModel.user_id == user_id)).all())


def set_account_symbol(user, account_id, symbol):
    """Choose the symbol of a main account. An empty symbol removes it."""
    if symbol and not (len(symbol) == 1 and symbol.isascii() and symbol.isprintable() and symbol != " "):
        raise ValidationError("The symbol has to be a single visible ASCII character")
    with session() as db_session:
        account = db_session.get(AccountModel, account_id)
        if account is None or account.user_id != user.id or account.parent_id is not None:
            raise ValidationError("Only main accounts can have a symbol")
        model = db_session.get(AccountSymbol, account_id)
        if not symbol:
            if model:
                db_session.delete(model)
        elif model:
            model.symbol = symbol
        else:
            db_session.add(AccountSymbol(acc_id=account_id, symbol=symbol))
