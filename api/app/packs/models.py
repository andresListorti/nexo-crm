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


class Pack(PackModel):
    key: str = Field(min_length=1)
    name: Label
    pipeline: list[Stage]
    fields: dict[Entity, list[FieldDef]]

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
        return self
