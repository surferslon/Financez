from dataclasses import dataclass

from domains.accounts.services import AccountTree
from domains.entries.balances import save_entry
from domains.entries.models import Entry as EntryModel
from domains.entries.periods import shift_month
from domains.entries.queries import EntryQuery
from domains.entries.validation import EntryRules
from infra.db import session
from infra.errors import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import joinedload


@dataclass(frozen=True)
class EntryService(EntryQuery):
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
        """The entries of the month, the newest first."""
        query = (
            self._select(select(EntryModel), month, shift_month(month, 1))
            .options(joinedload(EntryModel.acc_dr), joinedload(EntryModel.acc_cr))
            .order_by(EntryModel.date.desc(), EntryModel.id.desc())
        )
        with session() as db_session:
            return [self._entity(model) for model in db_session.scalars(query)]
