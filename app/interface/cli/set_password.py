from getpass import getpass

from domains.users.services import find_user, set_password
from infra.errors import ValidationError


def add_arguments(parser):
    parser.add_argument("--user", required=True, help="username")


def handle(args):
    user = find_user(args.user)
    if user is None:
        args.error(f"User {args.user!r} does not exist")
    try:
        set_password(user, getpass("New password: "), getpass("Repeat password: "))
    except ValidationError as error:
        args.error(str(error))
    print(f"Password of {user.username!r} changed")
