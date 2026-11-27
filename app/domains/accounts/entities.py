from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Account:
    id: int
    name: str
    children: tuple["Account", ...] = ()
    symbol: str = ""


@dataclass(frozen=True)
class AccountGroup:
    label: str
    accounts: tuple[Account, ...]


@dataclass(frozen=True)
class Balance:
    account: str
    total: Decimal


@dataclass(frozen=True)
class BalanceGroup:
    """The balances of one result type, for example of all assets."""

    label: str
    balances: tuple[Balance, ...]

    @property
    def total(self):
        return sum(balance.total for balance in self.balances)
