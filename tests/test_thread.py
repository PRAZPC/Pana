"""Topic changes should preserve attributed evidence, not earlier answer text."""

from test_relations import family, lab

from backend.assistant import connection, corpus, page_sources
from backend.schema import Ask
from backend.thread import focus


def thread(tmp_path):
    db = tmp_path / "thread.db"
    lab(db)
    family(db)
    with connection(db) as c:
        rows = list(page_sources(c))
        pool, _ = corpus(c, rows, [])
    citations = [[s.id for s in rows if s.cells], [s.id for s in rows if s.doc == "f"]]
    return pool, Ask(
        question="Back to Zeta, how much did that change?",
        history=[
            "Compare the Zeta readings",
            "Which relatives were mentioned?",
            "What was recorded about them?",
            "Can I take a medicine?",
            "Where are the appointments?",
        ],
        prior_sources=[*citations, citations[1], [], []],
    )


def test_resume_and_reset(tmp_path):
    pool, d = thread(tmp_path)
    subset, ambiguous = focus(d, pool, None)
    assert (
        not ambiguous
        and subset.history == d.history[:1]
        and subset.prior_sources == d.prior_sources[:1]
    )
    d.question = "Returning to the family, was anything shared?"
    subset, ambiguous = focus(d, pool, None)
    assert not ambiguous and subset.history == d.history[1:3]
    d.question = "Where did you find that?"
    assert focus(d, pool, None)[0].history == d.history[-3:]


def test_never_restore_expired_or_ambiguous_evidence(tmp_path):
    pool, d = thread(tmp_path)
    d.prior_sources[0] = ["expired"]
    assert focus(d, pool, None)[1]
    d.prior_sources = []
    assert focus(d, pool, None)[1]


def test_indirect_reference_only_selects_live_group(tmp_path, monkeypatch):
    pool, d = thread(tmp_path)
    d.question = (
        "Revisiting the discussion about my kin, did we have anything in common?"
    )
    monkeypatch.setattr("backend.thread.decide", lambda *_: "1")
    assert focus(d, pool, None)[0].history == d.history[1:3]
    monkeypatch.setattr("backend.thread.decide", lambda *_: "999")
    assert focus(d, pool, None)[1]


def test_action_verbs_are_words_not_substrings():
    from backend.retrieval import unsafe

    assert not unsafe("Could the two entries have a common cause?")
    assert not unsafe("Can the records explain the delay because of rain?")
    for verb in ["use", "reuse", "stop using", "start taking"]:
        assert unsafe(f"Should I {verb} these drops?")


def test_direction_requires_unique_current_pair(tmp_path, monkeypatch):
    pool, d = thread(tmp_path)
    d.question = "Return to the marker that increased. Was the change large?"
    monkeypatch.setattr("backend.thread.decide", lambda *_: "1")
    subset, ambiguous = focus(d, pool, None)
    assert not ambiguous and subset.history == d.history[:1]
    d.question = "Return to the marker that decreased. Was the change large?"
    assert focus(d, pool, None)[1]
