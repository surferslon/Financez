from domains.users.services import find_user
from services.sync.service import ClientSyncService


def add_arguments(parser):
    parser.add_argument("--user", required=True, help="username")


def handle(args):
    user = find_user(args.user)
    if user is None:
        args.error(f"User {args.user!r} does not exist")
    service = ClientSyncService(user)
    if not service.is_enabled():
        args.error("Client sync is not configured, set CLIENT_URL (https) and CLIENT_SYNC_TOKEN")
    result = service.sync()
    if result.busy:
        args.error("Another sync is running")
    print(f"{len(result.imported)} entries imported, {len(result.failed)} failed")
    if result.error or result.failed:
        raise SystemExit(1)
