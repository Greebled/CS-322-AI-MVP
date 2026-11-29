"""
Tests for the AI provider shim. A FakeHTTP object stands in for `requests`,
so no network calls (and no costs) happen during testing.
"""
import requests

from ai_providers import (ClaudeProvider, ExtractiveProvider, OllamaProvider,
                          ProviderError, build_provider)
from config import Config

PASSAGES = [{"index": 0, "text": "Hold the center button for 15 seconds to reset.", "score": 1.0}]


class FakeResponse:
    def __init__(self, status, body):
        self.status_code, self._body, self.text = status, body, str(body)

    def json(self):
        return self._body


class FakeHTTP:
    def __init__(self, response=None, raise_exc=None):
        self.response, self.raise_exc, self.calls = response, raise_exc, []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if self.raise_exc:
            raise self.raise_exc
        return self.response


def ollama_reply(text):
    return FakeResponse(200, {"message": {"role": "assistant", "content": text}})


def test_ollama_success_sends_prompt_and_parses_reply():
    http = FakeHTTP(ollama_reply("Hold the center button for 15 seconds."))
    result = OllamaProvider("http://ollama:11434", "llama3.2:3b", http=http).answer("Reset?", PASSAGES, "Guide")
    assert result == {"answer": "Hold the center button for 15 seconds.", "found": True, "model": "llama3.2:3b"}
    url, kwargs = http.calls[0]
    assert url == "http://ollama:11434/api/chat"
    assert kwargs["json"]["stream"] is False
    assert kwargs["json"]["messages"][0]["role"] == "system"


def test_ollama_not_in_doc_even_with_extra_words():
    http = FakeHTTP(ollama_reply("Sorry, NOT_IN_DOC."))
    result = OllamaProvider("http://x", "m", http=http).answer("Waterproof?", PASSAGES, "Guide")
    assert result["found"] is False and result["answer"] is None


def test_ollama_missing_model_raises_provider_error():
    http = FakeHTTP(FakeResponse(404, {"error": "model 'llama3.2:3b' not found"}))
    try:
        OllamaProvider("http://x", "llama3.2:3b", http=http).answer("Reset?", PASSAGES, "Guide")
        assert False, "expected ProviderError"
    except ProviderError as exc:
        assert "not found" in str(exc)


def test_ollama_unreachable_raises_provider_error():
    http = FakeHTTP(raise_exc=requests.ConnectionError("refused"))
    try:
        OllamaProvider("http://x", "m", http=http).answer("Reset?", PASSAGES, "Guide")
        assert False, "expected ProviderError"
    except ProviderError:
        pass


def test_claude_success_and_headers():
    http = FakeHTTP(FakeResponse(200, {"content": [{"type": "text", "text": "Hold it 15 seconds."}]}))
    result = ClaudeProvider("key123", "claude-x", http=http).answer("Reset?", PASSAGES, "Guide")
    assert result["found"] is True and result["answer"] == "Hold it 15 seconds."
    assert http.calls[0][1]["headers"]["x-api-key"] == "key123"


def test_claude_auth_error_raises_provider_error():
    http = FakeHTTP(FakeResponse(401, {"error": {"message": "invalid x-api-key"}}))
    try:
        ClaudeProvider("bad", "claude-x", http=http).answer("Reset?", PASSAGES, "Guide")
        assert False, "expected ProviderError"
    except ProviderError as exc:
        assert "401" in str(exc)


def test_build_provider_auto_is_free_without_key():
    assert isinstance(build_provider(Config(env={})), OllamaProvider)


def test_build_provider_auto_uses_claude_with_key():
    assert isinstance(build_provider(Config(env={"ANTHROPIC_API_KEY": "sk-test"})), ClaudeProvider)


def test_build_provider_placeholder_key_counts_as_no_key():
    cfg = Config(env={"AI_PROVIDER": "claude", "ANTHROPIC_API_KEY": "your-api-key-here"})
    assert isinstance(build_provider(cfg), OllamaProvider)


def test_build_provider_extractive():
    assert isinstance(build_provider(Config(env={"AI_PROVIDER": "extractive"})), ExtractiveProvider)


def test_build_provider_unknown_name():
    try:
        build_provider(Config(env={"AI_PROVIDER": "skynet"}))
        assert False, "expected ValueError"
    except ValueError:
        pass
