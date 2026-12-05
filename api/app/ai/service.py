from datetime import UTC, datetime
from hashlib import sha256
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict

from app.activities.repo import ActivityRepo
from app.activities.schemas import ActivityCreate
from app.activities.service import ActivityService
from app.ai.context import build_contact_context
from app.ai.models import AISuggestion
from app.ai.prompts import PROMPT_VERSION
from app.ai.providers import AIError, AIProvider
from app.ai.repo import SuggestionRepo
from app.ai.schemas import Channel, Language
from app.audit.service import record
from app.auth.deps import Principal
from app.config import Settings
from app.consent.service import current_consent
from app.contacts.repo import ContactRepo

Kind = Literal["summary", "followup", "score"]
Status = Literal["proposed", "accepted", "rejected"]


class SuggestionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    contact_id: UUID
    kind: Kind
    channel: Channel | None
    language: Language | None
    output: dict
    provider: str
    model: str
    prompt_version: str
    status: Status
    created_at: datetime
    decided_at: datetime | None
    activity_id: UUID | None


class SuggestionService:
    def __init__(self, repo: SuggestionRepo, principal: Principal):
        self.repo = repo
        self.principal = principal

    def _contact(self, contact_id: UUID):
        contact = ContactRepo(self.repo.session, self.repo.tenant_id).get(contact_id)
        if contact is None:
            raise HTTPException(status_code=404, detail="Contact not found")
        return contact

    def _consent(self, contact_id: UUID, channel: Channel):
        if (
            current_consent(self.repo.session, self.repo.tenant_id, contact_id, channel)
            != "granted"
        ):
            raise HTTPException(
                status_code=409, detail=f"No granted consent for channel {channel}"
            )

    def _audit(self, row: AISuggestion, action):
        record(
            self.repo.session,
            self.principal,
            action,
            "ai_suggestion",
            row.id,
            {
                key: getattr(row, key)
                for key in ("kind", "provider", "model", "prompt_version", "status")
            },
        )

    def generate(
        self,
        contact_id: UUID,
        kind: Kind,
        provider: AIProvider,
        settings: Settings,
        channel: Channel | None = None,
        language: Language | None = None,
    ) -> SuggestionOut:
        contact = self._contact(contact_id)
        language = language or contact.preferred_language
        ctx = build_contact_context(
            self.repo.session, self.repo.tenant_id, contact_id, language
        )
        if kind == "followup":
            self._consent(contact_id, channel)
        today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        if self.repo.count_since(today) >= settings.ai_max_calls_per_day:
            raise HTTPException(status_code=429, detail="AI daily limit reached")
        try:
            if kind == "summary":
                output = provider.summarize(ctx)
            elif kind == "score":
                output = provider.score_lead(ctx)
            else:
                output = provider.draft_followup(ctx, channel, language)
        except AIError:
            raise HTTPException(
                status_code=502, detail="AI provider unavailable"
            ) from None
        input_hash = sha256(
            "|".join(
                (kind, channel or "", language, PROMPT_VERSION, ctx.model_dump_json())
            ).encode()
        ).hexdigest()
        row = self.repo.create(
            {
                "contact_id": contact_id,
                "kind": kind,
                "channel": channel,
                "language": language,
                "input_hash": input_hash,
                "output": output.model_dump(mode="json"),
                "provider": provider.name,
                "model": provider.model,
                "prompt_version": PROMPT_VERSION,
                "created_by": self.principal.user_id,
                "status": "proposed",
            }
        )
        self._audit(row, "create")
        return SuggestionOut.model_validate(row)

    def list(self, contact_id: UUID, status: Status | None) -> list[SuggestionOut]:
        self._contact(contact_id)
        return [
            SuggestionOut.model_validate(row)
            for row in self.repo.list(contact_id, status)
        ]

    def decide(
        self, id: UUID, accept: bool, edited_text: str | None = None
    ) -> SuggestionOut:
        row = self.repo.get(id)
        if row is None:
            raise HTTPException(status_code=404, detail="Suggestion not found")
        self._contact(row.contact_id)
        if row.status != "proposed":
            raise HTTPException(status_code=409, detail="Suggestion is not proposed")
        if accept:
            if row.kind == "followup":
                self._consent(row.contact_id, row.channel)
            activity = ActivityService(
                ActivityRepo(self.repo.session, self.repo.tenant_id),
                self.principal,
            ).create(
                ActivityCreate(
                    type="note",
                    contact_id=row.contact_id,
                    body=edited_text if edited_text is not None else render_output(row),
                )
            )
            row.activity_id = activity.id
        row.status = "accepted" if accept else "rejected"
        row.decided_by = self.principal.user_id
        row.decided_at = datetime.now(UTC)
        self.repo.session.flush()
        self._audit(row, "ai_accept" if accept else "ai_reject")
        return SuggestionOut.model_validate(row)


def render_output(row: AISuggestion) -> str:
    output = row.output
    if row.kind == "followup":
        return "\n\n".join(
            value for value in (output["subject"], output["body"]) if value
        )
    if row.kind == "summary":
        text, points = output["summary"], output["key_points"]
    else:
        text, points = f"Score {output['score']}/100", output["reasons"]
    return text + "".join("\n- " + point for point in points)
