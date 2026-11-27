"""Command line interface of Financez: `python -m interface.cli <command>`."""

import argparse
import logging
import os
from importlib import import_module

import settings
from infra import db

COMMANDS = {
    "run": "Run the terminal user interface",
    "sync": "Exchange data with the client",
    "set_password": "Set the password of a user, which the client asks for",
    "seed_demo": "Create a demo user with test data for every month of a year",
}


def _configure_logging(command):
    """Messages on the console would destroy the terminal interface, so it logs into a file."""
    handler = logging.FileHandler(settings.LOG_PATH, delay=True) if command == "run" else logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logger = logging.getLogger("services")
    logger.handlers = [handler]
    logger.setLevel(logging.INFO)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m interface.cli", description="Financez")
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name, description in COMMANDS.items():
        module = import_module(f"interface.cli.{name}")
        subparser = subparsers.add_parser(name, help=description, description=description)
        module.add_arguments(subparser)
        subparser.set_defaults(handle=module.handle, error=subparser.error)
    args = parser.parse_args(argv)
    os.makedirs(os.path.dirname(settings.DATABASE_PATH), exist_ok=True)
    db.configure(settings.DATABASE_PATH)
    _configure_logging(args.command)
    args.handle(args)


if __name__ == "__main__":
    main()
