"""Repeatable demo data. Run:  python -m app.seed

Creates demo@example.com with ~6 months of SYNTHETIC transactions. Categories are tagged
category_source="demo_seed" so the UI never presents them as AI results.
The current month deliberately has higher dining and a travel booking so the insights page has
something real (computed) to explain.
"""
import random
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import delete, select

from app.config import get_settings
from app.db import SessionLocal
from app.models import Budget, CategorySource, PaymentMethod, User
from app.security import hash_password
from app.services.analytics.periods import month_bounds, shift_month
from app.services.expenses import ensure_categories, new_expense

DEMO_EMAIL = "demo@example.com"
POOLS = {  # slug: (merchants, amount range, monthly count)
    "groceries": (["BigBasket", "D-Mart", "Blinkit", "Local Kirana"], (180, 2200), 7),
    "dining": (["Swiggy", "Zomato", "Chaayos", "Local Dhaba"], (120, 1100), 8),
    "transport": (["Uber", "Indian Oil Petrol", "Rapido", "Metro Card Recharge"], (60, 1800), 8),
    "housing": (["Rent - Landlord"], (18000, 18000), 1),
    "utilities": (["Jio Recharge", "State Electricity Board", "Airtel Broadband"], (399, 2400), 3),
    "health": (["Apollo Pharmacy", "Cult.fit", "City Diagnostics"], (250, 3000), 2),
    "entertainment": (["PVR Cinemas", "BookMyShow"], (250, 1400), 2),
    "shopping": (["Amazon", "Myntra", "Decathlon"], (500, 5500), 3),
    "subscriptions": (["Netflix", "Spotify", "Google One"], (119, 649), 3),
    "education": (["Udemy"], (449, 1999), 1),
}
BUDGETS = {"groceries": 9000, "dining": 6000, "transport": 6000, "shopping": 7000, "entertainment": 3000}


def seed_demo(db, today: date | None = None) -> User:
    today = today or date.today()
    cats = ensure_categories(db)
    old = db.scalar(select(User).where(User.email == DEMO_EMAIL))
    if old:
        db.execute(delete(User).where(User.id == old.id))
        db.commit()
    user = User(email=DEMO_EMAIL, password_hash=hash_password(get_settings().demo_password), is_demo=True)
    db.add(user)
    db.flush()
    rng = random.Random(42)
    for back in range(5, -1, -1):
        y, m = shift_month(today.year, today.month, -back)
        start, end = month_bounds(y, m)
        last_day = min((end - start).days, today.day if back == 0 else 99)
        for slug, (merchants, (lo, hi), count) in POOLS.items():
            n = count
            if back == 0 and slug == "dining":
                n = count + 6  # spending story for this month
            if back == 0:
                n = max(1, round(n * last_day / (end - start).days)) if slug != "housing" else 1
            for _ in range(n):
                d = start + timedelta(days=rng.randint(0, max(0, last_day - 1))) if slug != "housing" else start
                amt = Decimal(rng.randint(lo, hi)) if lo == hi else Decimal(rng.randrange(lo * 100, hi * 100, 50)) / 100
                if slug == "subscriptions":
                    amt = Decimal(rng.choice([149, 199, 649, 119]))
                pm = rng.choice([PaymentMethod.upi, PaymentMethod.card, PaymentMethod.card, PaymentMethod.cash])
                db.add(new_expense(user.id, cats[slug], d, amt, rng.choice(merchants), "", pm,
                                   CategorySource.demo_seed, None, False))
        if back == 0 and today.day >= 5:  # one large travel booking this month
            db.add(new_expense(user.id, cats["travel"], start + timedelta(days=3), Decimal("7450.00"),
                               "IRCTC", "Train tickets (demo data)", PaymentMethod.upi, CategorySource.demo_seed,
                               None, False))
    for slug, limit in BUDGETS.items():
        db.add(Budget(user_id=user.id, category_id=cats[slug].id, monthly_limit=Decimal(limit)))
    db.commit()
    return user


if __name__ == "__main__":
    with SessionLocal() as session:
        u = seed_demo(session)
        print(f"Demo account ready: {DEMO_EMAIL} / {get_settings().demo_password}  (user id {u.id})")
