from unittest.mock import patch

import pytest

from infra.db import session
from domains.entries.models import Entry
from domains.users.services import find_user, password_hash
from interface.cli.__main__ import main
from sqlalchemy import func, select


def entry_count():
    with session() as db_session:
        return db_session.scalar(select(func.count(Entry.id)))


def test_seed_demo(capsys):
    main(["seed_demo", "--year", "2026"])
    assert "168 entries in 2026" in capsys.readouterr().out
    assert entry_count() == 168
    with pytest.raises(SystemExit):
        main(["seed_demo"])
    assert entry_count() == 168


def test_run_starts_the_tui_with_the_user():
    main(["seed_demo"])
    with patch("interface.cli.run.FinancezApp") as app:
        main(["run", "--user", "demo"])
    app.assert_called_once_with(user=find_user("demo"))
    app.return_value.run.assert_called_once_with()


def test_set_password():
    main(["seed_demo"])
    with patch("interface.cli.set_password.getpass", return_value="secret"):
        main(["set_password", "--user", "demo"])
    assert password_hash(find_user("demo")).startswith("pbkdf2_sha256$")


@pytest.mark.parametrize("command", ["run", "sync", "set_password"])
def test_unknown_user(command):
    with pytest.raises(SystemExit):
        main([command, "--user", "nobody"])


def test_sync_without_configuration(capsys):
    main(["seed_demo"])
    with pytest.raises(SystemExit):
        main(["sync", "--user", "demo"])
    assert "not configured" in capsys.readouterr().err
