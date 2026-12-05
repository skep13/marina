"""What to tell them when the language model call fails."""
from openai import APIConnectionError

from process import backend
from process.config import CONFIG_PATH
from process.llm_funcs.llm_scr import describe_endpoint


def llm_error_message(e):
    msg = getattr(getattr(e, "response", None), "text", "") or str(e)
    if "invalid_api_key" in msg or "Incorrect API key" in msg:
        return f"That API key was rejected. Set llm.api_key in {CONFIG_PATH}."
    if "rate_limit" in msg or "429" in msg:
        return "The endpoint rate-limited the request. Wait a moment and try again."
    if isinstance(e, APIConnectionError) or "Connection" in type(e).__name__:
        if backend.mode() == "auto" and len(backend.BACKENDS) > 1:
            tried = ", ".join(f"{b['label']} ({b['base_url'] or 'OpenAI'})"
                              for b in backend.BACKENDS)
            return f"None of Marina's brains answered. Tried {tried}."
        return (
            f"No language model answered at {describe_endpoint()}. Marina needs "
            "one to talk. Install Ollama and run 'ollama pull llama3.2:3b', or "
            f"point llm.base_url at any OpenAI-compatible server in {CONFIG_PATH}."
        )
    return f"LLM call failed: {type(e).__name__}: {str(e)[:200]}"
