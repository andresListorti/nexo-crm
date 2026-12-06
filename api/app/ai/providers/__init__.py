from typing import Protocol

from app.ai.schemas import (
    Channel,
    ContactContext,
    DigestContext,
    DigestOut,
    FollowupOut,
    Language,
    ScoreOut,
    SummaryOut,
)
from app.config import Settings


class AIError(Exception):
    """A sanitized provider failure, safe to expose at the service boundary."""


class AIProvider(Protocol):
    name: str
    model: str

    def summarize(self, ctx: ContactContext) -> SummaryOut: ...

    def draft_followup(
        self, ctx: ContactContext, channel: Channel, language: Language
    ) -> FollowupOut: ...

    def score_lead(self, ctx: ContactContext) -> ScoreOut: ...

    def digest(self, ctx: DigestContext) -> DigestOut: ...


def get_provider(settings: Settings) -> AIProvider:
    from app.ai.providers.fake import FakeProvider

    if (
        settings.app_env == "test"
        or settings.anthropic_api_key is None
        or not settings.anthropic_api_key.get_secret_value()
    ):
        return FakeProvider()

    from app.ai.providers.anthropic import AnthropicProvider

    return AnthropicProvider(settings)
