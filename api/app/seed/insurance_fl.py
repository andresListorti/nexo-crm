"""Fictional Miami insurance dataset; no real customer identities."""

from datetime import date, timedelta

TENANT_ID = "6c4297af-a20d-522b-90e5-4209f076fc01"
NAME = "Sunshine Coast Insurance (Demo)"
PACK_KEY = "insurance_fl"
LOCALE = "en"
CONTACT_COUNT = 30
COMPANY_COUNT = 10
DEAL_COUNT = 20
ACTIVITY_COUNT = 40
FIRST_NAMES = ("Alma", "Bruno", "Celia", "Dario", "Elena", "Fabian")
LAST_NAMES = ("Marazul", "Solbrisa", "Lunacosta", "Riomar", "Vistaluz")


def contact_custom(index):
    return {"county": "Miami-Dade"}


def deal_custom(index, today: date):
    return {
        "policy_type": ("auto", "home", "flood", "life", "health", "commercial")[index % 6],
        "carrier": ("Progressive", "Travelers", "Citizens", "Universal Property")[index % 4],
        "renewal_date": today + timedelta(days=30 + index * 14),
    }


def deal_title(index):
    return f"Miami coverage review {index + 1:02d} (Demo)"
