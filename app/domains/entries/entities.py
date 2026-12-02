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
    debit_id: int | None = None
    credit_id: int | None = None


@dataclass(frozen=True)
class PeriodResult:
    period: date
    incomes: Decimal
    expenses: Decimal
    result: Decimal


@dataclass(frozen=True)
class AccountTotal:
    account: str
    total: Decimal
    entries: tuple[Entry, ...] = ()
    children: tuple["AccountTotal", ...] = ()

    @property
    def own(self):
        in_children = {entry.id for child in self.children for entry in child.entries}
        entries = tuple(entry for entry in self.entries if entry.id not in in_children)
        return AccountTotal(self.account, sum(entry.total for entry in entries), entries) if entries else None


@dataclass(frozen=True)
class GroupTotal:
    name: str
    symbol: str
    total: Decimal
