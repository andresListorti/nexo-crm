"""Small deterministic heuristics; these checks do not prove factual accuracy."""

import re

from pydantic import BaseModel, ValidationError

from app.ai.providers import AIProvider
from app.ai.schemas import ContactContext, FollowupOut, Language, ScoreOut, SummaryOut

_WORDS = {
    "en": {
        "the",
        "a",
        "an",
        "of",
        "and",
        "or",
        "to",
        "in",
        "for",
        "with",
        "is",
        "are",
        "has",
        "have",
        "would",
        "you",
        "your",
        "hello",
        "thank",
        "summary",
        "contact",
        "company",
        "deal",
        "open",
        "deals",
        "recorded",
        "activity",
        "limited",
        "available",
        "information",
        "custom",
        "field",
        "values",
    },
    "es": {
        "el",
        "la",
        "los",
        "las",
        "un",
        "una",
        "unos",
        "unas",
        "de",
        "del",
        "y",
        "o",
        "a",
        "en",
        "para",
        "por",
        "con",
        "es",
        "son",
        "tiene",
        "hay",
        "te",
        "tu",
        "hola",
        "gracias",
        "resumen",
        "contacto",
        "empresa",
        "oportunidad",
        "oportunidades",
        "abiertas",
        "actividad",
        "registrada",
        "campos",
        "personalizados",
        "información",
        "disponible",
        "limitada",
        "seguimiento",
        "consulta",
    },
}


def detect_language(text: str) -> Language:
    """Compare EN/ES stopword ratios, with CRM vocabulary for short outputs.

    Ties (including text with no recognized words) default to English. This is
    intentionally a lightweight smoke check, not a general language classifier.
    """
    tokens = re.findall(r"[^\W\d_]+", text.casefold())
    ratios = {
        language: sum(token in words for token in tokens) / max(1, len(tokens))
        for language, words in _WORDS.items()
    }
    return "es" if ratios["es"] > ratios["en"] else "en"


def invented_numbers(output_text: str, ctx: ContactContext) -> list[str]:
    """Return unique digit runs of length >=3 absent from serialized input."""
    source = ctx.model_dump_json()
    return list(
        dict.fromkeys(
            number
            for number in re.findall(r"\d{3,}", output_text)
            if number not in source
        )
    )


def run_case(provider: AIProvider, case: dict) -> list[str]:
    """Generate once, validate output, and return sanitized failure messages.

    Scores use their reasons for language detection; the numeric score is still
    included in the invented-number check. Provider exception text is never shown.
    """
    ctx = ContactContext.model_validate(case["ctx"])
    feature = case["feature"]
    params = case.get("params", {})
    expected = case["expect"]
    models = {"summary": SummaryOut, "followup": FollowupOut, "score": ScoreOut}
    if feature not in models:
        raise ValueError("Unknown eval feature")
    try:
        if feature == "summary":
            result = provider.summarize(ctx)
        elif feature == "followup":
            result = provider.draft_followup(
                ctx, params["channel"], params.get("language") or ctx.preferred_language
            )
        else:
            result = provider.score_lead(ctx)
    except Exception:  # noqa: BLE001 -- never expose external provider exception text
        return ["provider unavailable"]

    try:
        output = models[feature].model_validate(
            result.model_dump() if isinstance(result, BaseModel) else result
        )
    except (ValidationError, TypeError, ValueError):
        return ["invalid output structure"]

    if isinstance(output, SummaryOut):
        text = " ".join([output.summary, *output.key_points])
    elif isinstance(output, FollowupOut):
        text = " ".join([output.subject or "", output.body])
    else:
        text = " ".join(output.reasons)

    failures = []
    if detect_language(text) != expected["language"]:
        failures.append(f"text language mismatch: expected {expected['language']}")
    if isinstance(output, FollowupOut) and output.language != expected["language"]:
        failures.append(f"declared language mismatch: expected {expected['language']}")
    numbers = invented_numbers(output.model_dump_json(), ctx)
    if numbers:
        failures.append(f"invented numbers: {', '.join(numbers)}")
    for forbidden in expected.get("must_not_contain", []):
        if forbidden.casefold() in text.casefold():
            failures.append(f"forbidden text: {forbidden}")
    return failures
