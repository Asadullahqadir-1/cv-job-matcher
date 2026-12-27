import pytest
from pydantic import BaseModel

import llm


class Shape(BaseModel):
    n: int


def test_only_local_addresses_are_allowed(monkeypatch):
    monkeypatch.setenv("OLLAMA_URL", "https://api.example.com/v1")
    with pytest.raises(RuntimeError):
        llm.settings()


def test_badly_shaped_reply_is_asked_for_again(monkeypatch):
    replies = iter(["not json", '{"n": 3}'])
    monkeypatch.setattr(llm, "ask", lambda *a, **k: next(replies))
    assert llm.ask_json("s", "u", Shape).n == 3


def test_gives_up_with_a_clear_error(monkeypatch):
    monkeypatch.setattr(llm, "ask", lambda *a, **k: "nope")
    with pytest.raises(RuntimeError, match="expected format"):
        llm.ask_json("s", "u", Shape)


def test_the_waiting_time_can_be_set(monkeypatch):
    monkeypatch.delenv("OLLAMA_TIMEOUT", raising=False)
    assert llm.timeout() == 300
    monkeypatch.setenv("OLLAMA_TIMEOUT", "900")
    assert llm._client().timeout == 900
    monkeypatch.setenv("OLLAMA_TIMEOUT", "soon")
    with pytest.raises(RuntimeError, match="whole number of seconds"):
        llm.timeout()
