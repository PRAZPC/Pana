from datetime import date as Day
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .evidence import Source

Text = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
]
Prompt = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=350)
]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Ask(Input):
    question: Prompt


class Edit(Input):
    revision: int = Field(ge=1)


class Note(Input):
    category: Literal[
        "Medicines",
        "Allergies",
        "Symptoms",
        "Past illnesses",
        "Family history",
        "Daily habits",
        "Other",
    ]
    text: Text
    date: Day | None = None


class UpdateNote(Note, Edit):
    pass


class SavedNote(UpdateNote):
    id: int
    created: str
    updated: str


class Question(Input):
    text: Text
    original: Prompt | None = None
    links: list[str] = Field(default_factory=list, max_length=40)


class UpdateQuestion(Edit):
    text: Text
    done: bool
    links: list[str] | None = Field(None, max_length=40)


class SavedQuestion(Question, Edit):
    id: int
    done: bool
    stale: bool


class Document(BaseModel):
    id: str
    title: str
    date: str
    kind: str
    pages: int


class Page(BaseModel):
    text: str
    lines: str


class Appointment(BaseModel):
    date: str
    source: Source


class Status(BaseModel):
    model: str
    demo: bool
    case: str
    appointment: Appointment | None
    version: tuple[int, int]


class Claim(BaseModel):
    source: str
    quote: str


class Point(BaseModel):
    date: str
    test: str
    value: str
    unit: str
    source: str


class Detail(BaseModel):
    text: str
    source: str


class Answer(BaseModel):
    outcome: Literal[
        "supported",
        "comparison",
        "partial",
        "unknown",
        "decision",
        "mixed",
        "history",
        "clarify",
        "error",
    ]
    topic: str
    lead: str
    lead_sources: list[str]
    details: list[Detail] = Field(default_factory=list)
    partial: bool = False
    explanation: str = ""
    guide: Source | None = None
    state: Literal["supported", "compare", "ask_doctor", "unclear", "unavailable"]
    heading: str
    claims: list[Claim]
    sources: list[Source]
    trend: list[Point]
    uncertainty: str
    suggested_question: str
    error: str | None
