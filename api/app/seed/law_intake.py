"""Fictional bilingual law intake dataset."""

TENANT_ID = "6c4297af-a20d-522b-90e5-4209f076fc02"
NAME = "Ríos & Partners Law (Demo)"
PACK_KEY = "law_intake"
LOCALE = "es"
CONTACT_COUNT = 8
COMPANY_COUNT = 0
DEAL_COUNT = 4
ACTIVITY_COUNT = 8
FIRST_NAMES = ("Ines", "Julian", "Lara", "Mateo")
LAST_NAMES = ("Cielomar", "Valleluna")


def contact_custom(index):
    return {
        "practice_area": ("immigration", "personal_injury", "family", "criminal")[index % 4],
    }


def deal_custom(index, today):
    return {}


def deal_title(index):
    return f"Consulta inicial {index + 1:02d} (Demo)"
