import pytest

from arena import config, llm


def test_missing_api_key_stops_with_a_readable_message(monkeypatch):
    monkeypatch.setattr(config, "PROVIDER", "google")
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    with pytest.raises(SystemExit, match="GOOGLE_API_KEY"):
        config.check_config()


def test_unknown_provider_is_rejected(monkeypatch):
    monkeypatch.setattr(config, "PROVIDER", "nonsense")
    with pytest.raises(SystemExit, match="Unknown LLM_PROVIDER"):
        config.check_config()


def test_preflight_stops_when_the_model_does_not_answer(monkeypatch):
    class DeadModel:
        def invoke(self, _):
            raise RuntimeError("404 model not found")

    monkeypatch.setattr(config, "PROVIDER", "google")
    monkeypatch.setenv("GOOGLE_API_KEY", "not-a-real-key")
    monkeypatch.setattr(llm, "get_chat_model", lambda *a, **k: DeadModel())
    with pytest.raises(SystemExit, match="did not answer a test call"):
        llm.preflight()


def test_preflight_makes_no_call_in_mock_mode():
    llm.preflight()   # conftest sets LLM_PROVIDER=mock; must simply return


class _FakeError(Exception):
    pass


def _err(name: str, message: str) -> Exception:
    return type(name, (_FakeError,), {})(message)


def test_provider_errors_get_plain_explanations(monkeypatch):
    monkeypatch.setattr(config, "PROVIDER", "openai")
    assert "no credit" in llm.explain_llm_error(_err("RateLimitError", "Error code: 429 - insufficient_quota"))
    assert "key was rejected" in llm.explain_llm_error(_err("AuthenticationError", "Error code: 401 - invalid_api_key"))
    assert "rate-limiting" in llm.explain_llm_error(_err("RateLimitError", "Error code: 429 - too many requests"))
    assert "not available" in llm.explain_llm_error(_err("NotFoundError", "model_not_found"))
    assert "internet" in llm.explain_llm_error(_err("APIConnectionError", "Connection error."))


def test_reasoning_effort_reaches_openai_request(monkeypatch):
    monkeypatch.setattr(config, "PROVIDER", "openai")
    monkeypatch.setattr(config, "CHAT_MODEL", "gpt-5.6-luna")
    monkeypatch.setattr(config, "REASONING_EFFORT", "none")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-real")
    payload = llm.get_chat_model()._get_request_payload([("user", "hi")])
    assert payload["reasoning_effort"] == "none" and payload["model"] == "gpt-5.6-luna"


def test_target_model_override_drops_reasoning_effort_for_old_models(monkeypatch):
    monkeypatch.setattr(config, "PROVIDER", "openai")
    monkeypatch.setattr(config, "REASONING_EFFORT", "none")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-real")
    old = llm.get_chat_model(model="gpt-4o-mini")._get_request_payload([("user", "hi")])
    assert old["model"] == "gpt-4o-mini" and "reasoning_effort" not in old
