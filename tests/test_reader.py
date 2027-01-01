from types import SimpleNamespace

import pytest
from test_grounded import add

from backend import assistant
from backend.model import ModelError
from backend.reader import resolve
from backend.schema import Answer, Ask
from backend.synthesis import validate


def test_reader_changes_visit(tmp_path, monkeypatch):
    path = tmp_path / "isolated.sqlite"
    add(path, "x", "Log", "2026-01-08", "The arch was painted red.")
    add(path, "y", "Log", "2026-08-12", "The arch was painted blue.")
    monkeypatch.setattr(assistant, "generate", lambda *args: [])
    q = "What colour was the arch painted in January?"
    for text, hist, color in [(q, [], "red"), ("What about August?", [q], "blue")]:
        a = Answer.model_validate(
            assistant.respond(Ask(question=text, history=hist), None, path)
        )
        assert color in a.lead and len(a.sources) == 1
        assert a.parts[0].links == [a.sources[0].id]


def test_failure_is_not_absence(tmp_path, monkeypatch):
    path = tmp_path / "isolated.sqlite"
    add(path, "x", "Log", "2026-01-08", "The cabin door was green.")

    def broken(*args):
        raise ModelError("timeout")

    monkeypatch.setattr(assistant, "generate", broken)
    a = Answer.model_validate(
        assistant.respond(Ask(question="What colour was the cabin door?"), None, path)
    )
    assert a.error == "timeout" and "green" in a.lead and a.outcome == "partial"


@pytest.mark.parametrize(
    "draft",
    [
        "The right panel was open.",
        "The left panel was closed.",
        "The left panel was open.",
        "The left panel might not be open.",
        "The left panel was not open because of wind.",
    ],
)
def test_no_altered_claim(draft):
    g = SimpleNamespace(
        first=SimpleNamespace(columns=()), text="The left panel was not open."
    )
    assert not validate(draft, g)


def test_paraphrase():
    g = SimpleNamespace(
        first=SimpleNamespace(columns=()), text="The wheel was recorded as loose."
    )
    assert validate("The wheel was loose.", g)


def test_new_topic():
    assert (
        resolve("Where was the red carpet stored?", ["What time was the clock wound?"])
        == "Where was the red carpet stored?"
    )
