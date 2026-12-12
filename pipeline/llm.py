"""LLM client (local Ollama or any OpenAI-compatible API) and PII masking.

LLM_PROVIDER=ollama (default): a local model, nothing leaves the machine.
LLM_PROVIDER=openai: any OpenAI-compatible endpoint, e.g. OpenRouter or OpenCode Zen. Set LLM_BASE_URL,
LLM_MODEL and LLM_API_KEY. Prompts then leave your machine: use synthetic data only, or a provider whose
terms say no retention and no training. The key comes from the environment and is never written to a file here.

Every call is optional: if the model is unreachable, callers get None and carry on without the LLM.
"""
import json
import logging
import os
import re
import time

import httpx

PROVIDER = os.getenv("LLM_PROVIDER", "ollama").lower()
URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
BASE_URL = os.getenv("LLM_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/")
API_KEY = os.getenv("LLM_API_KEY", "")
MODEL = os.getenv("LLM_MODEL") or (os.getenv("OLLAMA_MODEL", "qwen2.5:7b") if PROVIDER == "ollama" else "")
# OpenRouter only: models to try, in order, when the primary is down (comma-separated)
FALLBACK_MODELS = [m.strip() for m in os.getenv("LLM_FALLBACK_MODELS", "").split(",") if m.strip()]
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text")
TIMEOUT = float(os.getenv("LLM_TIMEOUT", "300"))

# Order matters: 12-digit Aadhaar before generic account numbers, phones before accounts.
PII = [
    (re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), "[PAN]"),
    (re.compile(r"\b\d{4}\s?\d{4}\s?\d{4}\b"), "[AADHAAR]"),
    (re.compile(r"\b[6-9]\d{9}\b"), "[PHONE]"),
    (re.compile(r"\b\d{9,18}\b"), "[ACCOUNT]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[a-z]{2,}", re.I), "[EMAIL]"),
]


def mask_pii(text):
    for pat, rep in PII:
        text = pat.sub(rep, text)
    return text


class MaskingFilter(logging.Filter):
    def filter(self, record):
        record.msg = mask_pii(record.getMessage())
        record.args = ()
        return True


def why(status=None, exc=None):
    """A short code for why a model call failed, safe to show: never the key, the prompt or the provider's text."""
    if status == 429:
        return "rate_limited"
    if status in (401, 402, 403):
        return "auth"  # a rejected key, or no credit left
    if status in (400, 404):
        return "model_unavailable"  # unknown or retired model id, or one that can't do what we asked
    if isinstance(exc, httpx.TimeoutException):
        return "timeout"
    return "unavailable"


def chat(system, user, json_mode=False):
    """Returns (text or None, usage dict). Input must already be masked."""
    return (_chat_openai if PROVIDER == "openai" else _chat_ollama)(system, user, json_mode)


def _chat_ollama(system, user, json_mode):
    usage = {"calls": 1, "tokens_in": 0, "tokens_out": 0}
    try:
        r = httpx.post(f"{URL}/api/chat", timeout=TIMEOUT, json={
            "model": MODEL, "stream": False, "options": {"temperature": 0},
            **({"format": "json"} if json_mode else {}),
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        })
        r.raise_for_status()
        body = r.json()
        usage.update(tokens_in=body.get("prompt_eval_count", 0), tokens_out=body.get("eval_count", 0))
        return body["message"]["content"], usage
    except (httpx.HTTPError, KeyError, ValueError) as e:
        logging.getLogger(__name__).warning("LLM unavailable: %s", e)
        return None, {**usage, "error": why(getattr(getattr(e, "response", None), "status_code", None), e)}


def _chat_openai(system, user, json_mode):
    usage = {"calls": 1, "tokens_in": 0, "tokens_out": 0}
    body = {"model": MODEL, "temperature": 0,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            **({"response_format": {"type": "json_object"}} if json_mode else {}),
            **({"models": [MODEL, *FALLBACK_MODELS]} if FALLBACK_MODELS else {})}
    try:
        for attempt in range(2):  # one short retry on 429; a daily-limit 429 won't clear, so don't wait long
            r = httpx.post(f"{BASE_URL}/chat/completions", timeout=TIMEOUT, json=body,
                           headers={"Authorization": f"Bearer {API_KEY}"})
            if r.status_code != 429 or attempt == 1:
                break
            time.sleep(2)
        if r.status_code >= 400:
            # status and the provider's short reason only: never the key or the prompt
            reason = ""
            try:
                reason = str((r.json().get("error") or {}).get("message", ""))[:160]
            except ValueError:
                pass
            logging.getLogger(__name__).warning("LLM unavailable: HTTP %s %s", r.status_code, reason)
            return None, {**usage, "error": why(r.status_code)}
        data = r.json()
        u = data.get("usage") or {}
        usage.update(tokens_in=u.get("prompt_tokens", 0), tokens_out=u.get("completion_tokens", 0))
        return data["choices"][0]["message"]["content"], usage
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
        # never log the key or the prompt: only the status or error class
        logging.getLogger(__name__).warning("LLM unavailable: %s", type(e).__name__)
        return None, {**usage, "error": why(exc=e)}


def chat_json(system, user):
    text, usage = chat(system, user, json_mode=True)
    try:
        return (json.loads(text) if text else None), usage
    except json.JSONDecodeError:
        return None, usage


def embed(texts):
    """Policy-text embeddings stay local; with a hosted provider callers fall back to keyword search."""
    if PROVIDER != "ollama":
        return None
    try:
        r = httpx.post(f"{URL}/api/embed", timeout=TIMEOUT, json={"model": EMBED_MODEL, "input": texts})
        r.raise_for_status()
        return r.json()["embeddings"]
    except (httpx.HTTPError, KeyError, ValueError):
        return None


def available():
    """Ollama: up AND the chat model pulled. Hosted: a key and model are configured (no request is spent checking)."""
    if PROVIDER == "openai":
        return bool(API_KEY and MODEL)
    try:
        r = httpx.get(f"{URL}/api/tags", timeout=2)
        names = {m.get("name") for m in r.json().get("models", [])} if r.status_code == 200 else set()
        return MODEL in names or f"{MODEL}:latest" in names
    except (httpx.HTTPError, ValueError):
        return False
