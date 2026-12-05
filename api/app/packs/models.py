from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

Entity = Literal["company", "contact", "deal"]


class PackModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Label(PackModel):
    en: str = Field(min_length=1)
    es: str = Field(min_length=1)


class Stage(PackModel):
    key: str = Field(min_length=1, max_length=50)
    label: Label
    order: int
    is_won: bool = False
    is_lost: bool = False

    @model_validator(mode="after")
    def validate_outcome(self) -> Self:
        if self.is_won and self.is_lost:
            raise ValueError("A stage cannot be both won and lost")
        return self


class FieldDef(PackModel):
    key: str = Field(min_length=1)
    type: Literal["string", "number", "date", "enum", "boolean"]
    label: Label
    required: bool = False
    options: list[str] | None = None

    @model_validator(mode="after")
    def validate_options(self) -> Self:
        if self.type == "enum" and not self.options:
            raise ValueError(f"Enum field '{self.key}' requires options")
        return self


class ReminderRule(PackModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]{0,49}$")
    label: Label
    stages: list[str] | None = None
    date_field: str | None = None
    days_before: int | None = Field(default=None, ge=0, le=365)
    idle_days: int | None = Field(default=None, ge=1, le=365)

    @model_validator(mode="after")
    def validate_mode(self) -> Self:
        date_mode = self.date_field is not None and self.days_before is not None
        idle_mode = self.idle_days is not None
        if not ((date_mode and not idle_mode) or (
            idle_mode and self.date_field is None and self.days_before is None
        )):
            raise ValueError("Reminder requires exactly one date or idle mode")
        if self.key == "task_due":
            raise ValueError("Reminder key task_due is reserved")
        return self


class Pack(PackModel):
    key: str = Field(min_length=1)
    name: Label
    pipeline: list[Stage]
    fields: dict[Entity, list[FieldDef]]
    reminders: list[ReminderRule] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_schema(self) -> Self:
        keys = [stage.key for stage in self.pipeline]
        if len(keys) != len(set(keys)):
            raise ValueError("Duplicate stage keys")
        if not any(stage.is_won for stage in self.pipeline):
            raise ValueError("Pipeline requires at least one won stage")
        if not any(stage.is_lost for stage in self.pipeline):
            raise ValueError("Pipeline requires at least one lost stage")
        for entity, fields in self.fields.items():
            keys = [field.key for field in fields]
            if len(keys) != len(set(keys)):
                raise ValueError(f"Duplicate field keys for {entity}")
        rule_keys = [rule.key for rule in self.reminders]
        if len(rule_keys) != len(set(rule_keys)):
            raise ValueError("Duplicate reminder rule keys")
        stage_keys = {stage.key for stage in self.pipeline}
        date_fields = {field.key for field in self.fields.get("deal", []) if field.type == "date"}
        for rule in self.reminders:
            if rule.stages is not None and not set(rule.stages) <= stage_keys:
                raise ValueError("Unknown reminder stage")
            if rule.date_field is not None and rule.date_field not in date_fields:
                raise ValueError("Reminder date_field must be a deal date field")
        return self


def active_stages(pack: Pack, rule: ReminderRule) -> set[str]:
    if rule.stages is not None:
        return set(rule.stages)
    return {stage.key for stage in pack.pipeline if not stage.is_won and not stage.is_lost}
