from infra.db import session
from infra.errors import ValidationError
from domains.users.entities import User
from domains.users.models import User as UserModel
from domains.users.passwords import hash_password
from sqlalchemy import select, update


def _entity(model):
    return User(id=model.id, username=model.username)


def list_users():
    with session() as db_session:
        return [_entity(model) for model in db_session.scalars(select(UserModel).order_by(UserModel.username))]


def find_user(username):
    with session() as db_session:
        model = db_session.scalar(select(UserModel).where(UserModel.username == username))
        return _entity(model) if model else None


def password_hash(user):
    with session() as db_session:
        return db_session.scalar(select(UserModel.password).where(UserModel.id == user.id))


def set_password(user, password, repetition):
    """Set a new password, which has to be typed twice."""
    if not password:
        raise ValidationError("The password must not be empty")
    if password != repetition:
        raise ValidationError("The passwords do not match")
    with session() as db_session:
        db_session.execute(update(UserModel).where(UserModel.id == user.id).values(password=hash_password(password)))
