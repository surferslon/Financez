from dataclasses import dataclass

from domains.configs.entities import Currency
from domains.entries.entities import Entry
from domains.entries.models import Entry as EntryModel
from domains.users.entities import User


@dataclass(frozen=True)
class EntryQuery:
    user: User
    currency: Currency

    def _select(self, query, date_from, date_to):
        return query.where(
            EntryModel.user_id == self.user.id,
            EntryModel.currency_id == self.currency.id,
            EntryModel.date >= date_from,
            EntryModel.date < date_to,
        )

    @staticmethod
    def _entity(model):
        return Entry(
            id=model.id,
            date=model.date,
            debit=model.acc_dr.name,
            credit=model.acc_cr.name,
            total=model.total,
            comment=model.comment,
            debit_id=model.acc_dr_id,
            credit_id=model.acc_cr_id,
        )
