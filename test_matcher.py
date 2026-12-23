import matcher
from matcher import Evidence, EvidenceList, Requirement, Requirements, match, report


def test_score_ignores_invented_evidence(monkeypatch):
    replies = iter([
        Requirements(items=[Requirement(skill="Python", importance="must"),
                            Requirement(skill="Docker", importance="must"),
                            Requirement(skill="Urdu", importance="nice")]),
        EvidenceList(items=[Evidence(skill="python", quote="Built  APIs in Python"),
                            Evidence(skill="Docker", quote="Ran Docker for five years"),
                            Evidence(skill="Urdu", quote="")]),
    ])
    monkeypatch.setattr(matcher, "ask_json", lambda *a: next(replies))
    result = match("I built APIs\nin Python.", "job")
    assert result["score"] == 40  # 2 points out of 5: the Docker quote is not in the CV
    text = report(result)
    assert text.index("Python") < text.index("Missing") < text.index("Docker")
