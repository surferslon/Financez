from dataclasses import dataclass
from decimal import Decimal

from domains.accounts.models import Account
from domains.accounts.services import AccountTree, account_symbols
from domains.entries.entities import AccountTotal, GroupTotal
from domains.entries.models import Entry as EntryModel
from domains.entries.periods import first_of_month
from domains.entries.queries import EntryQuery
from infra.db import session
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload


@dataclass(frozen=True)
class EntryTotals(EntryQuery):
    """What the entries of a user add up to, per period and per account."""

    def period_totals(self, date_from, date_to):
        """Return incomes, expenses and the result of the entries from `date_from` to before `date_to`."""
        with session() as db_session:
            incomes = self._total_of(db_session, EntryModel.acc_cr_id, Account.RESULT_INCOMES, date_from, date_to)
            expenses = self._total_of(db_session, EntryModel.acc_dr_id, Account.RESULT_EXPENSES, date_from, date_to)
        return incomes, expenses, incomes - expenses

    def list_expenses_by_period(self, date_from, date_to, period=first_of_month):
        return self._by_period("acc_dr_id", Account.RESULT_EXPENSES, date_from, date_to, period)

    def list_incomes_by_period(self, date_from, date_to, period=first_of_month):
        return self._by_period("acc_cr_id", Account.RESULT_INCOMES, date_from, date_to, period)

    def list_group_totals_by_period(self, date_from, date_to, period=first_of_month):
        """Return incomes and expenses per main account for every period which has entries."""
        query = self._select(select(EntryModel), date_from, date_to)
        with session() as db_session:
            tree = AccountTree(db_session, self.user.id)
            symbols = account_symbols(db_session, self.user.id)
            totals = {}
            for entry in db_session.scalars(query):
                sides = ((entry.acc_cr_id, Account.RESULT_INCOMES), (entry.acc_dr_id, Account.RESULT_EXPENSES))
                for index, (account_id, results) in enumerate(sides):
                    if tree[account_id].results == results:
                        day = totals.setdefault(period(entry.date), ({}, {}))
                        main_id = tree.main_id(account_id)
                        day[index][main_id] = day[index].get(main_id, Decimal(0)) + entry.total
            return {
                day: (self._group_totals(tree, symbols, incomes), self._group_totals(tree, symbols, expenses))
                for day, (incomes, expenses) in totals.items()
            }

    def _by_period(self, column, results, date_from, date_to, period):
        account_column = getattr(EntryModel, column)
        query = (
            self._select(select(EntryModel), date_from, date_to)
            .join(Account, Account.id == account_column)
            .where(Account.results == results)
            .options(joinedload(EntryModel.acc_dr), joinedload(EntryModel.acc_cr))
            .order_by(EntryModel.date, EntryModel.id)
        )
        # period -> main account id -> account id -> entities
        periods = {}
        with session() as db_session:
            tree = AccountTree(db_session, self.user.id)
            for model in db_session.scalars(query):
                account_id = getattr(model, column)
                mains = periods.setdefault(period(model.date), {})
                by_account = mains.setdefault(tree.main_id(account_id), {})
                by_account.setdefault(account_id, []).append(self._entity(model))
            return {
                day: self._largest_first(self._main_total(tree, main_id, by_account) for main_id, by_account in mains.items())
                for day, mains in periods.items()
            }

    def _total_of(self, db_session, account_column, results, date_from, date_to):
        query = (
            self._select(select(func.sum(EntryModel.total, type_=EntryModel.total.type)), date_from, date_to)
            .join(Account, Account.id == account_column)
            .where(Account.results == results)
        )
        return db_session.scalar(query) or Decimal(0)

    def _main_total(self, tree, main_id, by_account):
        entries = sorted((e for items in by_account.values() for e in items), key=lambda e: (e.date, e.id))
        children = [self._total(tree.sub_name(pk), items) for pk, items in by_account.items() if pk != main_id]
        return self._total(tree[main_id].name, entries, self._largest_first(children))

    @staticmethod
    def _total(name, entries, children=()):
        return AccountTotal(name, sum(e.total for e in entries), tuple(entries), tuple(children))

    @staticmethod
    def _largest_first(totals):
        return sorted(totals, key=lambda t: (-t.total, t.account))

    @staticmethod
    def _group_totals(tree, symbols, by_account):
        ordered = sorted(by_account, key=lambda pk: (tree[pk].order, pk))
        return [GroupTotal(tree[pk].name, symbols.get(pk, ""), by_account[pk]) for pk in ordered]
