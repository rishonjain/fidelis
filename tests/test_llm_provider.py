"""The hosted (OpenAI-compatible) provider, tested against a fake endpoint: no key, no network."""
import logging

import httpx

from pipeline import llm


class Resp:
    def __init__(self, status, body=None):
        self.status_code, self._body = status, body or {}

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("err", request=None, response=self)


OK = Resp(200, {"choices": [{"message": {"content": '{"labels": []}'}}], "usage": {"prompt_tokens": 11, "completion_tokens": 3}})


def hosted(monkeypatch, responses):
    monkeypatch.setattr(llm, "PROVIDER", "openai")
    monkeypatch.setattr(llm, "MODEL", "some/free-model")
    monkeypatch.setattr(llm, "API_KEY", "sk-test-secret")
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    calls = []

    def post(url, **kw):
        calls.append((url, kw))
        return responses.pop(0)
    monkeypatch.setattr(llm.httpx, "post", post)
    return calls


def test_chat_parses_text_and_usage(monkeypatch):
    calls = hosted(monkeypatch, [OK])
    text, usage = llm.chat("sys", "user", json_mode=True)
    assert text == '{"labels": []}' and usage["tokens_in"] == 11 and usage["tokens_out"] == 3
    url, kw = calls[0]
    assert url.endswith("/chat/completions") and kw["json"]["response_format"] == {"type": "json_object"}
    assert kw["headers"]["Authorization"] == "Bearer sk-test-secret"


def test_busy_429_is_retried_once_then_succeeds(monkeypatch):
    calls = hosted(monkeypatch, [Resp(429), OK])
    assert llm.chat("s", "u")[0] is not None and len(calls) == 2


def test_persistent_429_gives_up_fast_and_logs_status(monkeypatch, caplog):
    calls = hosted(monkeypatch, [Resp(429, {"error": {"message": "rate limited"}}), Resp(429, {"error": {"message": "rate limited"}})])
    with caplog.at_level(logging.WARNING):
        assert llm.chat("s", "u")[0] is None
    assert len(calls) == 2 and "HTTP 429" in caplog.text


def test_fallback_models_are_sent(monkeypatch):
    calls = hosted(monkeypatch, [OK])
    monkeypatch.setattr(llm, "FALLBACK_MODELS", ["backup/model:free"])
    llm.chat("s", "u")
    assert calls[0][1]["json"]["models"] == ["some/free-model", "backup/model:free"]


def test_failure_returns_none_and_never_logs_key_or_prompt(monkeypatch, caplog):
    hosted(monkeypatch, [Resp(500)])
    with caplog.at_level(logging.WARNING):
        text, _ = llm.chat("sys", "Ravi Kumar salary 50000")
    assert text is None
    assert "sk-test-secret" not in caplog.text and "Ravi" not in caplog.text


def test_available_needs_key_and_model(monkeypatch):
    monkeypatch.setattr(llm, "PROVIDER", "openai")
    monkeypatch.setattr(llm, "MODEL", "m")
    monkeypatch.setattr(llm, "API_KEY", "")
    assert llm.available() is False
    monkeypatch.setattr(llm, "API_KEY", "k")
    assert llm.available() is True


def test_embeddings_stay_local(monkeypatch):
    monkeypatch.setattr(llm, "PROVIDER", "openai")
    assert llm.embed(["policy text"]) is None
