from dataclasses import dataclass

from domains.accounts.services import AccountTree
from domains.entries.balances import save_entry, update_balance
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
        values = self._values(date, debit_id, credit_id, total, comment)
        with session() as db_session:
            self._check_accounts(db_session, debit_id, credit_id)
            model = EntryModel(user_id=self.user.id, currency_id=self.currency.id, **values)
            save_entry(db_session, model)
            return self._entity(model)

    def update_entry(self, entry_id, date, debit_id, credit_id, total, comment=""):
        """Change an entry, the values are like those of `add_entry`."""
        values = self._values(date, debit_id, credit_id, total, comment)
        with session() as db_session:
            self._check_accounts(db_session, debit_id, credit_id)
            model = db_session.get(EntryModel, entry_id)
            if model is None or model.user_id != self.user.id or model.currency_id != self.currency.id:
                raise ValidationError("Unknown entry")
            old_accounts = {model.acc_dr_id, model.acc_cr_id}
            for name, value in values.items():
                setattr(model, name, value)
            save_entry(db_session, model)
            for account_id in old_accounts - {debit_id, credit_id}:
                update_balance(db_session, account_id, model.currency_id)
            return self._entity(model)

    @staticmethod
    def _values(date, debit_id, credit_id, total, comment):
        return {
            "date": EntryRules.date(date.strip()),
            "acc_dr_id": debit_id,
            "acc_cr_id": credit_id,
            "total": EntryRules.total(total.strip().replace(",", ".")),
            "comment": EntryRules.comment(comment.strip()),
        }

    def _check_accounts(self, db_session, *account_ids):
        tree = AccountTree(db_session, self.user.id)
        if any(account_id not in tree.accounts for account_id in account_ids):
            raise ValidationError("Unknown account")

    def list_month_entries(self, month):
        """The entries of the month, the newest first."""
        query = (
            self._select(select(EntryModel), month, shift_month(month, 1))
            .options(joinedload(EntryModel.acc_dr), joinedload(EntryModel.acc_cr))
            .order_by(EntryModel.date.desc(), EntryModel.id.desc())
        )
        with session() as db_session:
            return [self._entity(model) for model in db_session.scalars(query)]
