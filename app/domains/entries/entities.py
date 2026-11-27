from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class Entry:
    id: int
    date: date
    debit: str
    credit: str
    total: Decimal
    comment: str


@dataclass(frozen=True)
class MonthResult:
    month: date
    incomes: Decimal
    expenses: Decimal
    result: Decimal


@dataclass(frozen=True)
class AccountExpense:
    """The expenses of an account. A main account includes those of its subaccounts."""

    account: str
    total: Decimal
    entries: tuple[Entry, ...] = ()
    children: tuple["AccountExpense", ...] = ()

    @property
    def own(self):
        """The expenses booked on the account itself, without the subaccounts. None if there are none."""
        in_children = {entry.id for child in self.children for entry in child.entries}
        entries = tuple(entry for entry in self.entries if entry.id not in in_children)
        return AccountExpense(self.account, sum(entry.total for entry in entries), entries) if entries else None


@dataclass(frozen=True)
class GroupTotal:
    """What a main account including its subaccounts contributed to a month."""

    name: str
    symbol: str
    total: Decimal
