from datetime import date
from decimal import Decimal

from infra.db import Base, Money
from domains.accounts.models import Account
from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship


class Entry(Base):
    __tablename__ = "entries_entry"

    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[date]
    acc_dr_id: Mapped[int] = mapped_column(ForeignKey("accounts_account.id"))
    acc_cr_id: Mapped[int] = mapped_column(ForeignKey("accounts_account.id"))
    currency_id: Mapped[int] = mapped_column(ForeignKey("currencies_currency.id"))
    total: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    comment: Mapped[str] = mapped_column(String(1024), default="")
    user_id: Mapped[int] = mapped_column(ForeignKey("auth_user.id"))

    acc_dr: Mapped[Account] = relationship(foreign_keys=[acc_dr_id])
    acc_cr: Mapped[Account] = relationship(foreign_keys=[acc_cr_id])
