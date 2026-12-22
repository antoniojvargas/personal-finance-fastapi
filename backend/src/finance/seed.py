"""Seed script to generate demo data for the Personal Finance application."""

import asyncio
from datetime import date, timedelta
from typing import Any

from sqlalchemy import Select
from sqlalchemy.ext.asyncio import AsyncSession

from finance.db.engine import get_session_factory, init_db
from finance.modules.accounts.models import Account
from finance.modules.auth.models import User
from finance.modules.budgets.models import Budget
from finance.modules.categories.models import Category, CategoryKind, CategoryRule, MatchType
from finance.modules.transactions.models import Transaction


async def seed_database() -> None:
    """Seed the database with demo data."""
    init_db()
    session_factory = get_session_factory()

    async with session_factory() as session:
        async with session.begin():
            await _seed_user(session)
            user = await _get_user(session)
            await _seed_accounts(session, user)
            await _seed_categories(session, user)
            await _seed_transactions(session, user)
            await _seed_budgets(session, user)


async def _get_user(session: AsyncSession) -> User:
    from sqlalchemy import select

    stmt = select(User).where(User.email == "demo@finance.dev")
    result = await session.execute(stmt)
    return result.scalar_one()


async def _seed_user(session: AsyncSession) -> None:
    """Create demo user if not exists."""
    from sqlalchemy import select

    stmt = select(User).where(User.email == "demo@finance.dev")
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()

    if user is None:
        user = User(
            email="demo@finance.dev",
            display_name="Demo User",
            base_currency="EUR",
            timezone="Europe/Madrid",
        )
        session.add(user)
        await session.flush()
        print("Created demo user: demo@finance.dev")
    else:
        print("Demo user already exists")


async def _seed_accounts(session: AsyncSession, user: User) -> None:
    """Create three accounts for the user."""
    from sqlalchemy import select

    # Check if accounts already exist
    stmt = select(Account).where(Account.user_id == user.id)
    result = await session.execute(stmt)
    accounts = list(result.scalars().all())

    if accounts:
        print(f"Accounts already exist ({len(accounts)} accounts)")
        return

    # Account 1: Main checking account (EUR)
    checking = Account(
        user_id=user.id,
        name="Main Checking",
        type="checking",
        currency="EUR",
        opening_balance_minor=500000,  # 5000.00 EUR
    )

    # Account 2: Savings account (EUR)
    savings = Account(
        user_id=user.id,
        name="Savings",
        type="savings",
        currency="EUR",
        opening_balance_minor=1500000,  # 15000.00 EUR
    )

    # Account 3: USD account (different currency)
    usd_account = Account(
        user_id=user.id,
        name="USD Account",
        type="checking",
        currency="USD",
        opening_balance_minor=200000,  # 2000.00 USD
    )

    session.add_all([checking, savings, usd_account])
    await session.flush()
    print("Created 3 accounts: Main Checking (EUR), Savings (EUR), USD Account (USD)")


async def _seed_categories(session: AsyncSession, user: User) -> None:
    """Create default categories for the user."""
    from sqlalchemy import select

    # Check if categories already exist
    stmt = select(Category).where(Category.user_id == user.id)
    result = await session.execute(stmt)
    categories = list(result.scalars().all())

    if categories:
        print(f"Categories already exist ({len(categories)} categories)")
        return

    # Income categories
    salary_cat = Category(
        user_id=user.id,
        name="Salary",
        kind=CategoryKind.INCOME,
    )

    freelance_cat = Category(
        user_id=user.id,
        name="Freelance",
        kind=CategoryKind.INCOME,
    )

    # Expense categories (parent categories)
    housing_cat = Category(
        user_id=user.id,
        name="Housing",
        kind=CategoryKind.EXPENSE,
    )

    food_cat = Category(
        user_id=user.id,
        name="Food",
        kind=CategoryKind.EXPENSE,
    )

    transport_cat = Category(
        user_id=user.id,
        name="Transport",
        kind=CategoryKind.EXPENSE,
    )

    utilities_cat = Category(
        user_id=user.id,
        name="Utilities",
        kind=CategoryKind.EXPENSE,
    )

    entertainment_cat = Category(
        user_id=user.id,
        name="Entertainment",
        kind=CategoryKind.EXPENSE,
    )

    health_cat = Category(
        user_id=user.id,
        name="Health",
        kind=CategoryKind.EXPENSE,
    )

    session.add_all(
        [
            salary_cat,
            freelance_cat,
            housing_cat,
            food_cat,
            transport_cat,
            utilities_cat,
            entertainment_cat,
            health_cat,
        ]
    )
    await session.flush()

    # Create subcategories
    rent_cat = Category(
        user_id=user.id,
        name="Rent",
        kind=CategoryKind.EXPENSE,
        parent_id=housing_cat.id,
    )

    mortgage_cat = Category(
        user_id=user.id,
        name="Mortgage",
        kind=CategoryKind.EXPENSE,
        parent_id=housing_cat.id,
    )

    groceries_cat = Category(
        user_id=user.id,
        name="Groceries",
        kind=CategoryKind.EXPENSE,
        parent_id=food_cat.id,
    )

    dining_cat = Category(
        user_id=user.id,
        name="Dining Out",
        kind=CategoryKind.EXPENSE,
        parent_id=food_cat.id,
    )

    fuel_cat = Category(
        user_id=user.id,
        name="Fuel",
        kind=CategoryKind.EXPENSE,
        parent_id=transport_cat.id,
    )

    public_transport_cat = Category(
        user_id=user.id,
        name="Public Transport",
        kind=CategoryKind.EXPENSE,
        parent_id=transport_cat.id,
    )

    electricity_cat = Category(
        user_id=user.id,
        name="Electricity",
        kind=CategoryKind.EXPENSE,
        parent_id=utilities_cat.id,
    )

    internet_cat = Category(
        user_id=user.id,
        name="Internet",
        kind=CategoryKind.EXPENSE,
        parent_id=utilities_cat.id,
    )

    streaming_cat = Category(
        user_id=user.id,
        name="Streaming",
        kind=CategoryKind.EXPENSE,
        parent_id=entertainment_cat.id,
    )

    gym_cat = Category(
        user_id=user.id,
        name="Gym",
        kind=CategoryKind.EXPENSE,
        parent_id=entertainment_cat.id,
    )

    pharmacy_cat = Category(
        user_id=user.id,
        name="Pharmacy",
        kind=CategoryKind.EXPENSE,
        parent_id=health_cat.id,
    )

    doctor_cat = Category(
        user_id=user.id,
        name="Doctor",
        kind=CategoryKind.EXPENSE,
        parent_id=health_cat.id,
    )

    session.add_all(
        [
            rent_cat,
            mortgage_cat,
            groceries_cat,
            dining_cat,
            fuel_cat,
            public_transport_cat,
            electricity_cat,
            internet_cat,
            streaming_cat,
            gym_cat,
            pharmacy_cat,
            doctor_cat,
        ]
    )
    await session.flush()

    # Create categorization rules
    rules = [
        CategoryRule(
            user_id=user.id,
            pattern="salary",
            match_type=MatchType.CONTAINS,
            category_id=salary_cat.id,
            priority=10,
        ),
        CategoryRule(
            user_id=user.id,
            pattern="payroll",
            match_type=MatchType.CONTAINS,
            category_id=salary_cat.id,
            priority=10,
        ),
        CategoryRule(
            user_id=user.id,
            pattern="freelance",
            match_type=MatchType.CONTAINS,
            category_id=freelance_cat.id,
            priority=10,
        ),
        CategoryRule(
            user_id=user.id,
            pattern="rent",
            match_type=MatchType.CONTAINS,
            category_id=rent_cat.id,
            priority=20,
        ),
        CategoryRule(
            user_id=user.id,
            pattern="mortgage",
            match_type=MatchType.CONTAINS,
            category_id=mortgage_cat.id,
            priority=20,
        ),
        CategoryRule(
            user_id=user.id,
            pattern="supermarket",
            match_type=MatchType.CONTAINS,
            category_id=groceries_cat.id,
            priority=20,
        ),
        CategoryRule(
            user_id=user.id,
            pattern="grocer",
            match_type=MatchType.CONTAINS,
            category_id=groceries_cat.id,
            priority=20,
        ),
        CategoryRule(
            user_id=user.id,
            pattern="restaurant",
            match_type=MatchType.CONTAINS,
            category_id=dining_cat.id,
            priority=20,
        ),
        CategoryRule(
            user_id=user.id,
            pattern="fuel",
            match_type=MatchType.CONTAINS,
            category_id=fuel_cat.id,
            priority=20,
        ),
        CategoryRule(
            user_id=user.id,
            pattern="gas station",
            match_type=MatchType.CONTAINS,
            category_id=fuel_cat.id,
            priority=20,
        ),
        CategoryRule(
            user_id=user.id,
            pattern="metro",
            match_type=MatchType.CONTAINS,
            category_id=public_transport_cat.id,
            priority=20,
        ),
        CategoryRule(
            user_id=user.id,
            pattern="bus",
            match_type=MatchType.CONTAINS,
            category_id=public_transport_cat.id,
            priority=20,
        ),
        CategoryRule(
            user_id=user.id,
            pattern="electric",
            match_type=MatchType.CONTAINS,
            category_id=electricity_cat.id,
            priority=20,
        ),
        CategoryRule(
            user_id=user.id,
            pattern="internet",
            match_type=MatchType.CONTAINS,
            category_id=internet_cat.id,
            priority=20,
        ),
        CategoryRule(
            user_id=user.id,
            pattern="netflix",
            match_type=MatchType.CONTAINS,
            category_id=streaming_cat.id,
            priority=20,
        ),
        CategoryRule(
            user_id=user.id,
            pattern="spotify",
            match_type=MatchType.CONTAINS,
            category_id=streaming_cat.id,
            priority=20,
        ),
        CategoryRule(
            user_id=user.id,
            pattern="gym",
            match_type=MatchType.CONTAINS,
            category_id=gym_cat.id,
            priority=20,
        ),
        CategoryRule(
            user_id=user.id,
            pattern="pharmacy",
            match_type=MatchType.CONTAINS,
            category_id=pharmacy_cat.id,
            priority=20,
        ),
        CategoryRule(
            user_id=user.id,
            pattern="doctor",
            match_type=MatchType.CONTAINS,
            category_id=doctor_cat.id,
            priority=20,
        ),
    ]

    session.add_all(rules)
    await session.flush()
    print("Created categories (7 parent + 18 subcategories) and 20 categorization rules")


async def _seed_transactions(session: AsyncSession, user: User) -> None:
    """Create 6 months of realistic transactions."""
    from sqlalchemy import select

    # Get accounts
    accounts_stmt = select(Account).where(Account.user_id == user.id)
    result = await session.execute(accounts_stmt)
    accounts = {acc.name: acc for acc in result.scalars().all()}

    # Get categories
    categories_stmt = select(Category).where(Category.user_id == user.id)
    result = await session.execute(categories_stmt)
    categories: dict[str, Category] = {cat.name: cat for cat in result.scalars().all()}  # type: ignore[misc]

    checking = accounts["Main Checking"]
    savings = accounts["Savings"]
    usd_account = accounts["USD Account"]

    salary_cat = categories["Salary"]
    rent_cat = categories["Rent"]
    groceries_cat = categories["Groceries"]
    dining_cat = categories["Dining Out"]
    fuel_cat = categories["Fuel"]
    public_transport_cat = categories["Public Transport"]
    electricity_cat = categories["Electricity"]
    internet_cat = categories["Internet"]
    streaming_cat = categories["Streaming"]
    gym_cat = categories["Gym"]
    pharmacy_cat = categories["Pharmacy"]
    doctor_cat = categories["Doctor"]
    freelance_cat = categories["Freelance"]

    # Generate 6 months of transactions (ending last month)
    from finance.core.clock import get_clock

    today = get_clock().today("Europe/Madrid")
    first_day_this_month = date(today.year, today.month, 1)
    start_date = first_day_this_month - timedelta(days=180)  # ~6 months

    transactions = []

    # Helper to add transactions
    def add_txn(
        account: Account,
        date_: date,
        amount_minor: int,
        description: str,
        category: Category,
        notes: str | None = None,
    ) -> None:
        txn = Transaction(
            user_id=user.id,
            account_id=account.id,
            booked_on=date_,
            amount_minor=amount_minor,
            description=description,
            category_id=category.id,
            notes=notes,
        )
        transactions.append(txn)

    current_date = start_date
    month = 0

    while current_date < first_day_this_month:
        month += 1

        # Monthly salary (1st of month)
        if current_date.day <= 3:
            add_txn(
                checking,
                current_date,
                350000,  # 3500.00 EUR
                "Salary - Monthly Payroll",
                salary_cat,
                f"Month {month} salary",
            )

        # Rent (1st of month)
        if current_date.day <= 3:
            add_txn(
                checking,
                current_date,
                -120000,  # -1200.00 EUR
                "Rent Payment",
                categories["Rent"],
                f"Month {month} rent",
            )

        # Mortgage (5th of month)
        if current_date.day == 5:
            add_txn(
                checking,
                current_date,
                -85000,  # -850.00 EUR
                "Mortgage Payment",
                categories["Mortgage"],
                f"Month {month} mortgage",
            )

        # Weekly groceries (every 7 days, varying amounts)
        if current_date.day in [7, 14, 21, 28]:
            amount = -int(8000 + (hash(str(current_date)) % 5000))  # -80 to -130 EUR
            add_txn(
                checking,
                current_date,
                amount,
                "Groceries",
                categories["Groceries"],
                f"Week {current_date.day // 7 + 1} groceries",
            )

        # Dining out (2-3 times per month)
        if current_date.day in [10, 20, 30]:
            if current_date.day <= 28:  # Avoid issues with short months
                amount = -int(2500 + (hash(str(current_date)) % 3000))  # -25 to -55 EUR
                add_txn(
                    checking,
                    current_date,
                    amount,
                    "Restaurant",
                    categories["Dining Out"],
                    "Dining out",
                )

        # Fuel (every 10-14 days)
        if current_date.day in [8, 22]:
            amount = -int(4500 + (hash(str(current_date)) % 2000))  # -45 to -65 EUR
            add_txn(
                checking,
                current_date,
                amount,
                "Fuel",
                categories["Fuel"],
                "Fuel refill",
            )

        # Public transport (monthly pass on 1st)
        if current_date.day == 1:
            add_txn(
                checking,
                current_date,
                -5500,  # -55.00 EUR
                "Monthly Transport Pass",
                categories["Public Transport"],
                f"Month {month} transport pass",
            )

        # Electricity (monthly, around 15th)
        if current_date.day == 15:
            amount = -int(6000 + (month * 500))  # Varies by season
            add_txn(
                checking,
                current_date,
                amount,
                "Electricity Bill",
                categories["Electricity"],
                f"Month {month} electricity",
            )

        # Internet (monthly, 20th)
        if current_date.day == 20:
            add_txn(
                checking,
                current_date,
                -3500,  # -35.00 EUR
                "Internet Bill",
                categories["Internet"],
                f"Month {month} internet",
            )

        # Streaming (monthly, 25th)
        if current_date.day == 25:
            add_txn(
                checking,
                current_date,
                -1500,  # -15.00 EUR
                "Netflix",
                categories["Streaming"],
                f"Month {month} Netflix",
            )

        # Gym (monthly, 28th)
        if current_date.day == 28:
            add_txn(
                checking,
                current_date,
                -4000,  # -40.00 EUR
                "Gym Membership",
                categories["Gym"],
                f"Month {month} gym",
            )

        # Pharmacy (occasional)
        if current_date.day == 12 and month % 2 == 0:
            amount = -int(1500 + (month * 500))
            add_txn(
                checking,
                current_date,
                -amount,
                "Pharmacy",
                categories["Pharmacy"],
                "Medicines",
            )

        # Doctor (quarterly)
        if current_date.day == 18 and month % 3 == 0:
            add_txn(
                checking,
                current_date,
                -8000,  # -80.00 EUR
                "Doctor Visit",
                categories["Doctor"],
                "Quarterly checkup",
            )

        # Occasional freelance income (USD account)
        if current_date.day == 15 and month % 2 == 0:
            add_txn(
                usd_account,
                current_date,
                50000,  # 500.00 USD
                "Freelance Payment",
                categories["Freelance"],
                f"Month {month} freelance",
            )

        # Savings transfer (monthly, end of month)
        last_day = (current_date.replace(day=1) + timedelta(days=32)).replace(day=1) - timedelta(
            days=1
        )
        if current_date == last_day:
            add_txn(
                checking,
                current_date,
                -50000,  # -500.00 EUR
                "Savings Transfer",
                salary_cat,  # Using salary as category for transfer
                f"Month {month} savings",
            )
            add_txn(
                savings,
                current_date,
                50000,  # +500.00 EUR
                "Savings Deposit",
                salary_cat,
                f"Month {month} savings deposit",
            )

        current_date += timedelta(days=1)

    session.add_all(transactions)
    await session.flush()
    print(f"Created {len(transactions)} transactions over 6 months")


async def _seed_budgets(session: AsyncSession, user: User) -> None:
    """Create monthly budgets for expense categories."""
    from sqlalchemy import select

    # Check if budgets already exist
    budgets_stmt = select(Budget).where(Budget.user_id == user.id)
    result = await session.execute(budgets_stmt)
    budgets = list(result.scalars().all())

    if budgets:
        print(f"Budgets already exist ({len(budgets)} budgets)")
        return

    # Get categories
    categories_stmt = select(Category).where(
        Category.user_id == user.id,
        Category.kind == CategoryKind.EXPENSE,
        Category.parent_id.is_not(None),  # Only subcategories
    )
    result = await session.execute(categories_stmt)
    expense_categories: list[Category] = list(result.scalars().all())  # type: ignore[arg-type]

    # Monthly budget limits (in minor units)
    budget_limits = {
        "Rent": 120000,
        "Mortgage": 85000,
        "Groceries": 35000,
        "Dining Out": 20000,
        "Fuel": 20000,
        "Public Transport": 6000,
        "Electricity": 8000,
        "Internet": 3500,
        "Streaming": 2000,
        "Gym": 4000,
        "Pharmacy": 3000,
        "Doctor": 3000,
    }

    # Create budgets for the current month and previous 5 months
    from finance.core.clock import get_clock

    today = get_clock().today("Europe/Madrid")
    first_day_this_month = date(today.year, today.month, 1)

    for i in range(6):
        month_date = first_day_this_month - timedelta(days=30 * i)
        month_date = date(month_date.year, month_date.month, 1)

        for cat_name, limit in budget_limits.items():
            # Find the category
            cat = next((c for c in expense_categories if c.name == cat_name), None)
            if cat:
                budget = Budget(
                    user_id=user.id,
                    category_id=cat.id,
                    month=month_date,
                    limit_minor=limit,
                )
                session.add(budget)

    await session.flush()
    print(f"Created budgets for 6 months x {len(budget_limits)} categories")


if __name__ == "__main__":
    asyncio.run(seed_database())
