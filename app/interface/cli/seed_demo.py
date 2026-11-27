from datetime import date

from infra.errors import ValidationError
from services.demo.seed import create_demo_data


def add_arguments(parser):
    parser.add_argument("--user", default="demo", help="username of the new user")
    parser.add_argument("--year", type=int, default=date.today().year)


def handle(args):
    try:
        count = create_demo_data(args.user, args.year)
    except ValidationError as error:
        args.error(str(error))
    print(f"Created user {args.user!r} with {count} entries in {args.year}")
