import random
from datetime import date
from decimal import Decimal

from infra.db import session
from infra.errors import ValidationError
from domains.accounts.models import Account
from domains.configs.services import add_currency
from domains.entries.balances import save_entry
from domains.entries.models import Entry
from domains.users.models import User
from domains.users.passwords import unusable_password
from sqlalchemy import select

# (day, debit, credit, minimal amount, maximal amount, comment), repeated every month
MONTHLY = (
    (1, "Bank", "Salary", 3200, 3200, "Salary"),
    (2, "Rent", "Bank", 950, 950, "Rent"),
    (3, "Cash", "Bank", 150, 300, "ATM"),
    (4, "Groceries", "Bank", 60, 120, "Supermarket"),
    (11, "Groceries", "Bank", 60, 120, "Supermarket"),
    (18, "Groceries", "Cash", 40, 90, "Market"),
    (25, "Groceries", "Bank", 60, 120, "Supermarket"),
    (6, "Restaurants", "Cash", 20, 70, "Dinner"),
    (20, "Restaurants", "Bank", 20, 90, "Lunch"),
    (8, "Transport", "Bank", 49, 49, "Monthly ticket"),
    (12, "Utilities", "Bank", 90, 190, "Electricity and internet"),
    (15, "Leisure", "Bank", 30, 250, "Leisure"),
    (21, "Bank", "Freelance", 100, 900, "Side project"),
    (27, "Savings", "Bank", 200, 500, "Savings plan"),
)

# name: (result type, parent)
ACCOUNTS = {
    "Bank": (Account.RESULT_ASSETS, None),
    "Cash": (Account.RESULT_ASSETS, None),
    "Savings": (Account.RESULT_PLANS, None),
    "Salary": (Account.RESULT_INCOMES, None),
    "Freelance": (Account.RESULT_INCOMES, None),
    "Housing": (Account.RESULT_EXPENSES, None),
    "Rent": (Account.RESULT_EXPENSES, "Housing"),
    "Utilities": (Account.RESULT_EXPENSES, "Housing"),
    "Food": (Account.RESULT_EXPENSES, None),
    "Groceries": (Account.RESULT_EXPENSES, "Food"),
    "Restaurants": (Account.RESULT_EXPENSES, "Food"),
    "Transport": (Account.RESULT_EXPENSES, None),
    "Leisure": (Account.RESULT_EXPENSES, None),
}


def create_demo_data(username, year):
    """Create a new user with entries for every month of the year. Return the number of entries."""
    with session() as db_session:
        # Never mix test data into existing data
        if db_session.scalar(select(User.id).where(User.username == username)):
            raise ValidationError(f"User {username!r} already exists")
        user = User(username=username, password=unusable_password())
        db_session.add(user)
        db_session.flush()
        currency = add_currency(db_session, user.id, "EUR", selected=True)
        accounts = {}
        for order, (name, (results, parent)) in enumerate(ACCOUNTS.items()):
            acc_type = Account.TYPE_PASSIVE if results == Account.RESULT_INCOMES else Account.TYPE_ACTIVE
            accounts[name] = Account(
                name=name, order=order, results=results, acc_type=acc_type, parent=accounts.get(parent), user_id=user.id
            )
            db_session.add(accounts[name])
            db_session.flush()
        randomizer = random.Random(year)
        count = 0
        for month in range(1, 13):
            for day, debit, credit, low, high, comment in MONTHLY:
                entry = Entry(
                    date=date(year, month, day),
                    acc_dr_id=accounts[debit].id,
                    acc_cr_id=accounts[credit].id,
                    total=Decimal(randomizer.randint(low * 100, high * 100)) / 100,
                    currency_id=currency.id,
                    comment=comment,
                    user_id=user.id,
                )
                save_entry(db_session, entry)
                count += 1
    return count
