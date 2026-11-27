"""Registration of a new user."""

import re
import unicodedata

from infra.db import session
from infra.errors import ValidationError
from domains.configs.services import add_currency
from domains.users.entities import User
from domains.users.models import User as UserModel
from domains.users.passwords import unusable_password
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

USERNAME = re.compile(r"[\w.@+-]{1,150}")
EXISTS = "A user with that username already exists."


def register_without_password(username, currency_name):
    """Validate and register a user with a selected currency. A password can be set later."""
    username = unicodedata.normalize("NFKC", username)
    if not USERNAME.fullmatch(username):
        raise ValidationError("Enter a username of up to 150 letters, digits and @.+-_")
    if not currency_name or len(currency_name) > 255:
        raise ValidationError("Currency is required (up to 255 characters)")
    try:
        with session() as db_session:
            if db_session.scalar(select(UserModel.id).where(UserModel.username == username)):
                raise ValidationError(EXISTS)
            model = UserModel(username=username, password=unusable_password())
            db_session.add(model)
            db_session.flush()
            add_currency(db_session, model.id, currency_name, selected=True)
            return User(id=model.id, username=model.username)
    except IntegrityError as error:
        # somebody else has registered the name in the meantime
        raise ValidationError(EXISTS) from error
