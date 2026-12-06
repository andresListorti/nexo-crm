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


class FakeProvider:
    """Deterministic offline templates and explainable scoring; no external I/O."""

    name = "fake"
    model = "fake-v1"

    def digest(self, ctx: DigestContext) -> DigestOut:
        spanish = ctx.language == "es"
        lines = ["Resumen del día" if spanish else "Summary of the day"]
        if not ctx.items:
            lines.append("Nada pendiente." if spanish else "Nothing pending.")
        for item in ctx.items:
            overdue = ("Atrasado" if spanish else "Overdue") if item.overdue else ""
            lines.append(
                f"{item.label}: {item.target} ({item.due_on}) {overdue}".strip()
            )
        lines.extend(ctx.moved_deals)
        return DigestOut(body="\n".join(lines)[:1500])

    def summarize(self, ctx: ContactContext) -> SummaryOut:
        spanish = ctx.preferred_language == "es"
        prefix = "Resumen del contacto" if spanish else "Summary of contact"
        points = []
        if ctx.company_name:
            label = "Empresa" if spanish else "Company"
            points.append(f"{label}: {ctx.company_name}")
        if ctx.deals:
            label = "Oportunidad" if spanish else "Deal"
            points.append(f"{label}: {ctx.deals[0].title}")
        return SummaryOut(
            summary=f"{prefix}: {ctx.first_name}"[:1200], key_points=points
        )

    def draft_followup(
        self, ctx: ContactContext, channel: Channel, language: Language
    ) -> FollowupOut:
        if language == "es":
            subject = "Seguimiento"
            body = (
                f"Hola {ctx.first_name}, me pongo en contacto para dar seguimiento. "
                "¿Te gustaría compartir alguna actualización? Gracias."
            )
        else:
            subject = "Follow-up"
            body = (
                f"Hello {ctx.first_name}, I am reaching out to follow up. "
                "Would you like to share an update? Thank you."
            )
        return FollowupOut(
            subject=subject if channel == "email" else None,
            body=body[:2000],
            language=language,
        )

    def score_lead(self, ctx: ContactContext) -> ScoreOut:
        spanish = ctx.preferred_language == "es"
        score = 10
        reasons = []
        if any(deal.outcome is None for deal in ctx.deals):
            score += 35
            reasons.append(
                "Tiene oportunidades abiertas" if spanish else "Has open deals"
            )
        if ctx.recent_activities:
            score += 25
            reasons.append(
                "Tiene actividad registrada" if spanish else "Has recorded activity"
            )
        if any(value is not None and value != "" for value in ctx.custom.values()):
            score += 15
            reasons.append(
                "Tiene campos personalizados" if spanish else "Has custom field values"
            )
        if not reasons:
            reasons.append(
                "Información disponible limitada"
                if spanish
                else "Limited available information"
            )
        return ScoreOut(score=min(100, max(0, score)), reasons=reasons)
