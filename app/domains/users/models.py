from datetime import datetime, timezone

from infra.db import Base
from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column


def _utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(Base):
    # name and columns come from Django, existing databases require all of them
    __tablename__ = "auth_user"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(150), unique=True)
    password: Mapped[str] = mapped_column(String(128))
    last_login: Mapped[datetime | None]
    is_superuser: Mapped[bool] = mapped_column(default=False)
    first_name: Mapped[str] = mapped_column(String(150), default="")
    last_name: Mapped[str] = mapped_column(String(150), default="")
    email: Mapped[str] = mapped_column(String(254), default="")
    is_staff: Mapped[bool] = mapped_column(default=False)
    is_active: Mapped[bool] = mapped_column(default=True)
    date_joined: Mapped[datetime] = mapped_column(default=_utc_now)
