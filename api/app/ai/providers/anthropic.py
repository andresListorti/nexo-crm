from typing import TypeVar

from pydantic import BaseModel

from app.ai.prompts import (
    DIGEST_SYSTEM_PROMPT,
    SYSTEM_PROMPT,
    render_digest_message,
    render_user_message,
)
from app.ai.providers import AIError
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

Output = TypeVar("Output", bound=BaseModel)


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, settings: Settings, client=None):
        self.model = settings.ai_model
        if client is None:
            import anthropic

            try:
                client = anthropic.Anthropic(
                    api_key=(
                        settings.anthropic_api_key.get_secret_value()
                        if settings.anthropic_api_key
                        else ""
                    ),
                    timeout=settings.ai_timeout_seconds,
                )
            except Exception:  # noqa: BLE001 -- sanitize the external SDK boundary
                raise AIError("AI provider unavailable") from None
        self._client = client

    def _generate(
        self, task: str, ctx: ContactContext, output_format: type[Output], **params
    ) -> Output:
        return self._request(
            render_user_message(task, ctx, **params), SYSTEM_PROMPT, output_format
        )

    def _request(
        self, message: str, system: str, output_format: type[Output]
    ) -> Output:
        try:
            response = self._client.messages.parse(
                model=self.model,
                max_tokens=2048,
                system=system,
                messages=[
                    {
                        "role": "user",
                        "content": message,
                    }
                ],
                output_format=output_format,
            )
            if response.stop_reason == "refusal" or not isinstance(
                response.parsed_output, output_format
            ):
                raise AIError("AI provider unavailable")
            return response.parsed_output
        except Exception:  # noqa: BLE001 -- sanitize the external SDK boundary
            # SDK failures (including timeouts), malformed responses and parse
            # errors must never expose request data, credentials or error chains.
            raise AIError("AI provider unavailable") from None

    def summarize(self, ctx: ContactContext) -> SummaryOut:
        return self._generate(
            "summary", ctx, SummaryOut, language=ctx.preferred_language
        )

    def draft_followup(
        self, ctx: ContactContext, channel: Channel, language: Language
    ) -> FollowupOut:
        return self._generate(
            "followup", ctx, FollowupOut, channel=channel, language=language
        )

    def score_lead(self, ctx: ContactContext) -> ScoreOut:
        return self._generate("score", ctx, ScoreOut, language=ctx.preferred_language)

    def digest(self, ctx: DigestContext) -> DigestOut:
        return self._request(
            render_digest_message(ctx), DIGEST_SYSTEM_PROMPT, DigestOut
        )
