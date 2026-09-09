"""Fail-closed optional generation configuration, independent of other capabilities."""

from collections.abc import Mapping

from app.services.llm_provider import GenerationSettings


def llm_settings_from_env(environ: Mapping[str, str]) -> GenerationSettings | None:
    provider = environ.get("AFOS_LLM_PROVIDER", "").strip()
    if provider not in {"openai", "openrouter"}:
        return None
    key_name = "OPENROUTER_API_KEY" if provider == "openrouter" else "OPENAI_API_KEY"
    if not environ.get(key_name, "").strip():
        return None
    try:
        model = environ.get("AFOS_LLM_MODEL", "").strip()
        if provider == "openrouter":
            from app.adapters.openrouter import PAID_ENDPOINT, validate_endpoint, validate_model

            validate_model(model)
            validate_endpoint(environ.get("AFOS_OPENROUTER_ENDPOINT", PAID_ENDPOINT))
        settings = GenerationSettings(
            model=model,
            timeout_seconds=int(environ.get("AFOS_LLM_TIMEOUT_SECONDS", "45")),
            max_output_tokens=int(environ.get("AFOS_LLM_MAX_OUTPUT_TOKENS", "1500")),
            context_messages=int(environ.get("AFOS_LLM_CONTEXT_MESSAGES", "40")),
            context_characters=int(environ.get("AFOS_LLM_CONTEXT_CHARACTERS", "24000")),
            orchestration_timeout_seconds=(
                int(environ["AFOS_LLM_ORCHESTRATION_TIMEOUT_SECONDS"])
                if "AFOS_LLM_ORCHESTRATION_TIMEOUT_SECONDS" in environ else None
            ),
            attempt_deadline_seconds=(
                int(environ["AFOS_LLM_ATTEMPT_DEADLINE_SECONDS"])
                if "AFOS_LLM_ATTEMPT_DEADLINE_SECONDS" in environ else None
            ),
        )
        if settings.orchestration_seconds > 110 or settings.deadline_seconds > 125:
            return None
        return settings
    except (ValueError, TypeError):
        return None


def llm_provider_from_env(
    environ: Mapping[str, str], settings: GenerationSettings | None, *, openrouter_budget=None,
):
    if settings is None:
        return None
    if environ.get("AFOS_LLM_PROVIDER", "").strip() == "openrouter":
        from app.adapters.openrouter import PAID_ENDPOINT, OpenRouterLLMProvider

        return OpenRouterLLMProvider(
            environ["OPENROUTER_API_KEY"].strip(), settings, budget=openrouter_budget,
            endpoint=environ.get("AFOS_OPENROUTER_ENDPOINT", PAID_ENDPOINT),
        )
    from app.adapters.openai_llm import OpenAILLMProvider

    return OpenAILLMProvider(environ["OPENAI_API_KEY"], settings)
