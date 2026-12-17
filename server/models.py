from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

Role = Literal["top", "bottom"]
Status = Literal["ai-generated", "verified", "needs-correction"]


def normalize_tag(value: str) -> str:
    tag = value.strip().lstrip("#").casefold().replace("_", "")
    return "halfguard" if tag == "halfgard" else tag


class Source(BaseModel):
    id: str
    title: str
    instructor: str
    notes: str


class Citation(BaseModel):
    sourceId: str
    startMs: int = Field(ge=0)
    endMs: int


class Step(BaseModel):
    cue: str = Field(pattern=r"\S")
    detail: str = ""
    stillId: Literal["step"] | None = None
    clipId: Literal["loop"] | None = None
    excerptId: UUID | None = None
    uncertain: list[Annotated[str, StringConstraints(max_length=200)]] = Field(
        default=[], max_length=10
    )
    citations: list[Citation] = []


class Summary(BaseModel):
    name: str = Field(pattern=r"\S")
    position: str = Field(pattern=r"\S")
    role: Role
    tags: list[str]


class Draft(Summary):
    steps: list[Step] = Field(min_length=1)
    sources: list[Source] = []

    @field_validator("tags")
    @classmethod
    def canonical(cls, values):
        tags = list(dict.fromkeys(map(normalize_tag, values)))
        if any(not t or "#" in t or any(c.isspace() for c in t) for t in tags):
            raise ValueError("Use single-word tags")
        return tags

    @model_validator(mode="after")
    def references(self):
        ids = {s.id for s in self.sources}
        if len(ids) != len(self.sources) or "" in ids:
            raise ValueError("Source IDs must be unique and nonempty")
        for step in self.steps:
            for citation in step.citations:
                if citation.sourceId not in ids or citation.startMs >= citation.endMs:
                    raise ValueError("Invalid citation")
        return self


class Card(Summary):
    id: UUID
    revision: int
    status: Status
    tested: bool


class Guide(Draft, Card):
    pass
