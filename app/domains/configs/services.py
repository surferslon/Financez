from dataclasses import dataclass

from infra.db import session
from infra.errors import ValidationError
from domains.configs.entities import Currency
from domains.currencies.models import Currency as CurrencyModel
from domains.users.entities import User
from sqlalchemy import select, update


def _entity(model):
    return Currency(id=model.id, name=model.name, selected=model.selected)


def list_currencies(user):
    query = select(CurrencyModel).where(CurrencyModel.user_id == user.id).order_by(CurrencyModel.name)
    with session() as db_session:
        return [_entity(model) for model in db_session.scalars(query)]


def selected_currency(user):
    """Return the selected currency of the user, or None."""
    query = select(CurrencyModel).where(CurrencyModel.user_id == user.id, CurrencyModel.selected)
    with session() as db_session:
        model = db_session.scalars(query).first()
        return _entity(model) if model else None


@dataclass(frozen=True)
class CurrencyService:
    """The currencies of a user."""

    user: User

    def select(self, currency_id):
        """Make this the only selected currency, in which entries and reports are shown."""
        with session() as db_session:
            model = db_session.get(CurrencyModel, currency_id)
            if model is None or model.user_id != self.user.id:
                raise ValidationError("Unknown currency")
            db_session.execute(update(CurrencyModel).where(CurrencyModel.user_id == self.user.id).values(selected=False))
            model.selected = True


def add_currency(db_session, user_id, name, selected=False):
    """Add a currency. Only one currency of a user can be selected."""
    if selected:
        db_session.execute(update(CurrencyModel).where(CurrencyModel.user_id == user_id).values(selected=False))
    model = CurrencyModel(user_id=user_id, name=name, selected=selected)
    db_session.add(model)
    db_session.flush()
    return _entity(model)
