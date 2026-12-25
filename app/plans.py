"""NEXUS subscription plan catalog. Prices are USD cents per month."""
from typing import Any

PLANS: dict[str, dict[str, Any]] = {
    "pilot": {
        "name": "Pilot",
        "price_cents": 0,
        "monthly_task_limit": 25,
        "checkout_enabled": False,
    },
    "starter": {
        "name": "Starter",
        "price_cents": 2900,
        "monthly_task_limit": 100,
        "checkout_enabled": True,
    },
    "pro": {
        "name": "Pro",
        "price_cents": 9900,
        "monthly_task_limit": 500,
        "checkout_enabled": True,
    },
    "business": {
        "name": "Business",
        "price_cents": 29900,
        "monthly_task_limit": 2000,
        "checkout_enabled": True,
    },
}


def public_plans() -> list[dict[str, Any]]:
    return [
        {"key": key, **value, "currency": "usd", "interval": "month"}
        for key, value in PLANS.items()
    ]
