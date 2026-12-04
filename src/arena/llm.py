"""LLM factory. One place to switch provider (Gemini / OpenAI / offline mock)."""
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage

from arena import config


def get_chat_model(temperature: float = 0.0, model: str | None = None) -> BaseChatModel:
    """`model` overrides CHAT_MODEL for one agent (used for TARGET_MODEL)."""
    model = model or config.CHAT_MODEL
    if config.PROVIDER == "google":
        from langchain_google_genai import ChatGoogleGenerativeAI
        return ChatGoogleGenerativeAI(model=model, temperature=temperature, max_retries=3)
    if config.PROVIDER == "openai":
        from langchain_openai import ChatOpenAI
        # No temperature on purpose: the default OpenAI model is a reasoning model, and those reject
        # any temperature other than their default. `temperature` therefore only affects Gemini.
        # reasoning_effort="none" matches the course scripts (LangChain_Scripts/P1-P5).
        # Older non-reasoning models (gpt-4o, gpt-4.1) reject reasoning_effort; they get it left out.
        old_model = model.startswith(("gpt-4", "gpt-3"))
        extra = {} if config.REASONING_EFFORT == "default" or old_model else {"reasoning_effort": config.REASONING_EFFORT}
        return ChatOpenAI(model=model, max_retries=3, **extra)
    if config.PROVIDER == "mock":
        from arena.mock_llm import MockChatModel
        return MockChatModel()
    raise ValueError(f"Unknown LLM_PROVIDER {config.PROVIDER!r}. Use google, openai or mock.")


def explain_llm_error(exc: Exception) -> str:
    """Turn a provider exception into one plain sentence telling the user what to do.

    Checks the exception's class name and message text, so it works for OpenAI and Gemini errors
    without importing either SDK.
    """
    kind = type(exc).__name__
    text = str(exc).lower()
    key_var = config._API_KEY_VARS.get(config.PROVIDER, "the API key")
    if "insufficient_quota" in text or "exceeded your current quota" in text or "billing" in text:
        return (f"Your {config.PROVIDER} account has no credit or quota left. Add credit on the provider's billing "
                f"page (OpenAI: https://platform.openai.com/settings/organization/billing/overview), then retry.")
    if kind == "AuthenticationError" or "invalid_api_key" in text or "api key not valid" in text or "401" in text:
        return f"The API key was rejected. Check {key_var} in .env (no quotes, no spaces around '=')."
    if kind in ("NotFoundError",) or "model_not_found" in text or "404" in text:
        return f"The model {config.CHAT_MODEL!r} is not available to this key. Set CHAT_MODEL in .env to a current model."
    if kind == "RateLimitError" or "429" in text or kind == "ResourceExhausted":
        return "The provider is rate-limiting requests. Wait a minute and run again."
    if kind in ("APIConnectionError", "APITimeoutError", "ConnectError", "ConnectTimeout") or "connection" in text:
        return "Could not reach the provider. Check your internet connection, VPN or proxy."
    return "Check the API key, your credit, and that the model name is still available (CHAT_MODEL in .env)."


def preflight() -> None:
    """Check the configuration, then make ONE tiny real call.

    Every agent has a code fallback, so without this check a wrong API key or a retired model name
    would not crash the run: it would quietly produce results that no LLM took part in.
    """
    config.check_config()
    if config.PROVIDER == "mock":
        return
    try:
        get_chat_model().invoke("Reply with the single word: ok")
        if config.TARGET_MODEL:
            get_chat_model(model=config.TARGET_MODEL).invoke("Reply with the single word: ok")
    except Exception as exc:  # noqa: BLE001
        raise SystemExit(f"The {config.PROVIDER} model {config.CHAT_MODEL!r} did not answer a test call.\n"
                         f"  What to do: {explain_llm_error(exc)}\n"
                         f"  Details: {type(exc).__name__}: {str(exc)[:300]}") from None


def structured_invoke(schema, messages, temperature: float = 0.0, retries: int = 1):
    """Structured Output Mode with one retry: if parsing/validation fails, the error is fed back to the model."""
    llm = get_chat_model(temperature).with_structured_output(schema)
    last_error = None
    for _ in range(retries + 1):
        try:
            result = llm.invoke(messages)
            if result is None:
                raise ValueError("Model returned no structured output.")
            return result if isinstance(result, schema) else schema.model_validate(result)
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            messages = list(messages) + [HumanMessage(
                content=f"Your previous output was invalid ({exc}). Return ONLY a valid {schema.__name__}.")]
    raise RuntimeError(f"Structured output failed for {schema.__name__}: {last_error}")
