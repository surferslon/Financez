from dataclasses import dataclass
from decimal import Decimal

from domains.accounts.models import Account
from domains.accounts.services import account_symbols
from domains.configs.entities import Currency
from domains.entries.balances import save_entry
from domains.entries.entities import AccountExpense, Entry, GroupTotal
from domains.entries.models import Entry as EntryModel
from domains.entries.periods import shift_month
from domains.entries.validation import EntryRules
from domains.users.entities import User
from infra.db import session
from infra.errors import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload


class AccountTree:
    """The accounts of a user and how they belong together."""

    def __init__(self, db_session, user_id):
        self.accounts = {a.id: a for a in db_session.scalars(select(Account).where(Account.user_id == user_id))}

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


@dataclass(frozen=True)
class EntryService:
    """The entries of a user in one currency."""

    user: User
    currency: Currency

    def add_entry(self, date, debit_id, credit_id, total, comment=""):
        """Book a new entry. `date` and `total` are texts as typed by a user, the total may use a decimal comma."""
        date = EntryRules.date(date.strip())
        total = EntryRules.total(total.strip().replace(",", "."))
        comment = EntryRules.comment(comment.strip())
        with session() as db_session:
            tree = AccountTree(db_session, self.user.id)
            if debit_id not in tree.accounts or credit_id not in tree.accounts:
                raise ValidationError("Unknown account")
            model = EntryModel(
                user_id=self.user.id,
                currency_id=self.currency.id,
                date=date,
                acc_dr_id=debit_id,
                acc_cr_id=credit_id,
                total=total,
                comment=comment,
            )
            save_entry(db_session, model)
            return self._entity(model)

    def list_month_entries(self, month):
        query = (
            self._select(select(EntryModel), month, shift_month(month, 1))
            .options(joinedload(EntryModel.acc_dr), joinedload(EntryModel.acc_cr))
            .order_by(EntryModel.date, EntryModel.id)
        )
        with session() as db_session:
            return [self._entity(model) for model in db_session.scalars(query)]

    def period_totals(self, date_from, date_to):
        """Return incomes, expenses and the result of the entries from `date_from` to before `date_to`."""
        with session() as db_session:
            incomes = self._total_of(db_session, EntryModel.acc_cr_id, Account.RESULT_INCOMES, date_from, date_to)
            expenses = self._total_of(db_session, EntryModel.acc_dr_id, Account.RESULT_EXPENSES, date_from, date_to)
        return incomes, expenses, incomes - expenses

    def list_expenses_by_month(self, date_from, date_to):
        """Return the expenses per main account for every month which has any.

        The result maps the first day of a month to a list of `AccountExpense`, one per main account. Its
        children are the subaccounts with expenses. Both are ordered by size, the largest first.
        """
        query = (
            self._select(select(EntryModel), date_from, date_to)
            .join(Account, Account.id == EntryModel.acc_dr_id)
            .where(Account.results == Account.RESULT_EXPENSES)
            .options(joinedload(EntryModel.acc_dr), joinedload(EntryModel.acc_cr))
            .order_by(EntryModel.date, EntryModel.id)
        )
        # month -> main account id -> account id -> entities
        months = {}
        with session() as db_session:
            tree = AccountTree(db_session, self.user.id)
            for model in db_session.scalars(query):
                month = months.setdefault(model.date.replace(day=1), {})
                by_account = month.setdefault(tree.main_id(model.acc_dr_id), {})
                by_account.setdefault(model.acc_dr_id, []).append(self._entity(model))
            return {
                month: self._largest_first(self._main_expense(tree, main_id, by_account) for main_id, by_account in mains.items())
                for month, mains in months.items()
            }

    def list_group_totals_by_month(self, date_from, date_to):
        """Return incomes and expenses per main account for every month which has entries.

        The result maps the first day of a month to a pair of lists of `GroupTotal`: incomes and expenses,
        both in the order of the accounts.
        """
        query = self._select(select(EntryModel), date_from, date_to)
        with session() as db_session:
            tree = AccountTree(db_session, self.user.id)
            symbols = account_symbols(db_session, self.user.id)
            totals = {}
            for entry in db_session.scalars(query):
                sides = ((entry.acc_cr_id, Account.RESULT_INCOMES), (entry.acc_dr_id, Account.RESULT_EXPENSES))
                for index, (account_id, results) in enumerate(sides):
                    if tree[account_id].results == results:
                        month = totals.setdefault(entry.date.replace(day=1), ({}, {}))
                        main_id = tree.main_id(account_id)
                        month[index][main_id] = month[index].get(main_id, Decimal(0)) + entry.total
            return {
                month: (self._group_totals(tree, symbols, incomes), self._group_totals(tree, symbols, expenses))
                for month, (incomes, expenses) in totals.items()
            }

    def _select(self, query, date_from, date_to):
        """Restrict a query to the entries of the period."""
        return query.where(
            EntryModel.user_id == self.user.id,
            EntryModel.currency_id == self.currency.id,
            EntryModel.date >= date_from,
            EntryModel.date < date_to,
        )

    def _total_of(self, db_session, account_column, results, date_from, date_to):
        query = (
            self._select(select(func.sum(EntryModel.total, type_=EntryModel.total.type)), date_from, date_to)
            .join(Account, Account.id == account_column)
            .where(Account.results == results)
        )
        return db_session.scalar(query) or Decimal(0)

    @staticmethod
    def _entity(model):
        return Entry(
            id=model.id, date=model.date, debit=model.acc_dr.name, credit=model.acc_cr.name, total=model.total, comment=model.comment
        )

    @staticmethod
    def _expense(name, entries, children=()):
        return AccountExpense(name, sum(e.total for e in entries), tuple(entries), tuple(children))

    @staticmethod
    def _largest_first(expenses):
        return sorted(expenses, key=lambda e: (-e.total, e.account))

    def _main_expense(self, tree, main_id, by_account):
        entries = sorted((e for items in by_account.values() for e in items), key=lambda e: (e.date, e.id))
        children = [self._expense(tree.sub_name(pk), items) for pk, items in by_account.items() if pk != main_id]
        return self._expense(tree[main_id].name, entries, self._largest_first(children))

    @staticmethod
    def _group_totals(tree, symbols, by_account):
        ordered = sorted(by_account, key=lambda pk: (tree[pk].order, pk))
        return [GroupTotal(tree[pk].name, symbols.get(pk, ""), by_account[pk]) for pk in ordered]
