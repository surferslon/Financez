from decimal import Decimal

from infra.db import Base, Money
from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship


class Account(Base):
    __tablename__ = "accounts_account"

    TYPE_ACTIVE = "a"
    TYPE_PASSIVE = "p"
    RESULT_ASSETS = "ast"
    RESULT_INCOMES = "inc"
    RESULT_EXPENSES = "exp"
    RESULT_DEBTS = "dbt"
    RESULT_PLANS = "pln"
    RESULT_TYPES = (
        (RESULT_ASSETS, "Assets"),
        (RESULT_INCOMES, "Incomes"),
        (RESULT_EXPENSES, "Expenses"),
        (RESULT_DEBTS, "Debts"),
        (RESULT_PLANS, "Planning"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    order: Mapped[int] = mapped_column(default=0)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("accounts_account.id"))
    acc_type: Mapped[str] = mapped_column(String(1), default=TYPE_ACTIVE)
    results: Mapped[str | None] = mapped_column(String(3))
    user_id: Mapped[int] = mapped_column(ForeignKey("auth_user.id"))

    parent: Mapped["Account | None"] = relationship(remote_side=[id])


class AccountBalance(Base):
    __tablename__ = "accounts_accountbalance"

    id: Mapped[int] = mapped_column(primary_key=True)
    acc_id: Mapped[int] = mapped_column(ForeignKey("accounts_account.id"))
    currency_id: Mapped[int] = mapped_column(ForeignKey("currencies_currency.id"))
    total: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))

    acc: Mapped[Account] = relationship()


class AccountSymbol(Base):
    """The character which stands for a main account in the charts."""

    # an own table, so that the tables created by Django stay unchanged
    __tablename__ = "accounts_accountsymbol"

    acc_id: Mapped[int] = mapped_column(ForeignKey("accounts_account.id", ondelete="CASCADE"), primary_key=True)
    symbol: Mapped[str] = mapped_column(String(1))
