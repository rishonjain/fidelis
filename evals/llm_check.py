"""Check the configured LLM with one tiny request and explain any failure.

python -m evals.llm_check
Reads LLM_PROVIDER / LLM_MODEL / LLM_API_KEY from the environment. Never prints the key.
"""
import httpx

from pipeline import llm

HINTS = {401: "key rejected: revoked, mistyped, or not exported in this shell",
         402: "no credit left on a paid model, or the account balance is negative",
         404: "model id not found: check the exact id on the provider's model list",
         429: "rate limit: 20 a minute, or the daily free limit (50 without a credit purchase) is used up",
         502: "the model's provider is down", 503: "no provider is serving this model right now"}


def main():
    print(f"provider={llm.PROVIDER} model={llm.MODEL or '(unset)'} fallbacks={llm.FALLBACK_MODELS or 'none'} "
          f"key={'set' if llm.API_KEY else 'NOT SET'}")
    if llm.PROVIDER == "openai" and "openrouter" in llm.BASE_URL and llm.API_KEY:
        r = httpx.get(f"{llm.BASE_URL}/key", headers={"Authorization": f"Bearer {llm.API_KEY}"}, timeout=10)
        if r.status_code == 200:
            d = r.json().get("data", {})
            print(f"key: free_tier={d.get('is_free_tier')} usage={d.get('usage')} limit={d.get('limit')}")
        else:
            print(f"key check: HTTP {r.status_code} -> {HINTS.get(r.status_code, '')}")
    if llm.PROVIDER != "openai":
        print("ollama available:", llm.available())
        return
    r = httpx.post(f"{llm.BASE_URL}/chat/completions", timeout=60,
                   headers={"Authorization": f"Bearer {llm.API_KEY}"},
                   json={"model": llm.MODEL, "messages": [{"role": "user", "content": "Reply with the word ok."}],
                         **({"models": [llm.MODEL, *llm.FALLBACK_MODELS]} if llm.FALLBACK_MODELS else {})})
    if r.status_code == 200:
        d = r.json()
        print(f"OK: answered by {d.get('model')}: {d['choices'][0]['message']['content'][:40]!r}")
    else:
        try:
            msg = str((r.json().get("error") or {}).get("message", ""))[:200]
        except ValueError:
            msg = r.text[:200]
        print(f"FAILED: HTTP {r.status_code} {msg}\n  likely: {HINTS.get(r.status_code, 'see message')}")


if __name__ == "__main__":
    main()
