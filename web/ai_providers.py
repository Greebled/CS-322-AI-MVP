"""
AI provider shim (see Ch. 4: portability layers).

Providers: ollama (free, local), claude (paid API), extractive (no AI at all).

The Flask app only ever calls provider.answer(question, passages, doc_title)
and reads provider.info(). Which implementation sits behind that interface is
chosen from a table, so adding another AI service means adding one class and
one table entry -- no route code changes.
"""
import requests

from faq_logic import build_prompt, extractive_answer

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"


class ProviderError(Exception):
    """Raised when an AI service call fails (network, auth, rate limit...)."""


class ExtractiveProvider:
    """No AI: answers by quoting the most relevant sentences."""
    name = "extractive"
    needs_keyword_match = True   # can't answer anything without matching passages

    def info(self):
        return {"name": self.name, "label": "Keyword matching", "model": None}

    def answer(self, question, passages, doc_title):
        text = extractive_answer(question, passages)
        return {"answer": text, "found": text is not None, "model": None}


class ClaudeProvider:
    """Anthropic Claude via the Messages API."""
    name = "claude"
    needs_keyword_match = False  # can reason over passages even without exact word overlap

    def __init__(self, api_key, model, timeout=30, http=None):
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.http = http or requests  # injectable so tests never hit the network

    def info(self):
        return {"name": self.name, "label": "Claude", "model": self.model}

    def answer(self, question, passages, doc_title):
        system, user = build_prompt(doc_title, question, passages)
        try:
            resp = self.http.post(
                ANTHROPIC_URL,
                headers={
                    "x-api-key": self.api_key,
                    "anthropic-version": ANTHROPIC_VERSION,
                    "content-type": "application/json",
                },
                json={
                    "model": self.model,
                    "max_tokens": 400,
                    "system": system,
                    "messages": [{"role": "user", "content": user}],
                },
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise ProviderError(f"Could not reach the Claude API: {exc}") from exc

        if resp.status_code != 200:
            try:
                detail = resp.json().get("error", {}).get("message", "")
            except ValueError:
                detail = resp.text[:200]
            raise ProviderError(f"Claude API returned {resp.status_code}: {detail}")

        data = resp.json()
        text = "".join(
            block.get("text", "") for block in data.get("content", []) if block.get("type") == "text"
        )
        return interpret_reply(text, self.model)


class OllamaProvider:
    """
    A free, open-source model (e.g. Llama 3.2) running locally in the
    `ollama` container. No account or API key needed.
    """
    name = "ollama"
    needs_keyword_match = False

    def __init__(self, base_url, model, timeout=180, http=None):
        self.base_url = base_url
        self.model = model
        self.timeout = timeout   # local CPU inference can be slow, especially the first call
        self.http = http or requests

    def info(self):
        return {"name": self.name, "label": "Ollama (local)", "model": self.model}

    def answer(self, question, passages, doc_title):
        system, user = build_prompt(doc_title, question, passages)
        try:
            resp = self.http.post(
                f"{self.base_url}/api/chat",
                json={
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    "stream": False,
                    "options": {"temperature": 0.2, "num_predict": 300},
                },
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise ProviderError(f"Could not reach Ollama at {self.base_url}: {exc}") from exc

        if resp.status_code != 200:
            try:
                detail = resp.json().get("error", "")
            except ValueError:
                detail = resp.text[:200]
            raise ProviderError(f"Ollama returned {resp.status_code}: {detail}")

        text = resp.json().get("message", {}).get("content", "")
        return interpret_reply(text, self.model)


def interpret_reply(text, model):
    """Shared post-processing for model replies, including the NOT_IN_DOC sentinel."""
    text = (text or "").strip()
    # Small local models sometimes wrap the sentinel in extra words, so check containment
    if not text or "NOT_IN_DOC" in text:
        return {"answer": None, "found": False, "model": model}
    return {"answer": text, "found": True, "model": model}


# Table-driven provider selection (Ch. 12): name -> factory(config)
PROVIDERS = {
    "claude": lambda cfg: ClaudeProvider(cfg.ANTHROPIC_API_KEY, cfg.CLAUDE_MODEL),
    "ollama": lambda cfg: OllamaProvider(cfg.OLLAMA_URL, cfg.OLLAMA_MODEL),
    "extractive": lambda cfg: ExtractiveProvider(),
}


def build_provider(cfg):
    name = cfg.AI_PROVIDER
    if name == "auto":
        # Use Claude only if a key was provided; otherwise the free local model
        name = "claude" if cfg.ANTHROPIC_API_KEY else "ollama"
    if name == "claude" and not cfg.ANTHROPIC_API_KEY:
        name = "ollama"  # asked for Claude without a key: use the free model instead
    if name not in PROVIDERS:
        raise ValueError(f"Unknown AI_PROVIDER '{name}'. Choose one of: auto, {', '.join(PROVIDERS)}")
    return PROVIDERS[name](cfg)
