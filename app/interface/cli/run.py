from domains.users.services import find_user, list_users
from interface.tui.app import FinancezApp


def add_arguments(parser):
    parser.add_argument("--user", help="username; without it a menu is shown")


def handle(args):
    if args.user:
        user = find_user(args.user)
        if user is None:
            args.error(f"User {args.user!r} does not exist")
        FinancezApp(user=user).run()
    else:
        FinancezApp(users=list_users()).run()
