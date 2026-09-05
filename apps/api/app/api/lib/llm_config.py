"""Fail-closed optional generation configuration, independent of other capabilities."""

from collections.abc import Mapping

from app.services.llm_provider import GenerationSettings


def llm_settings_from_env(environ: Mapping[str, str]) -> GenerationSettings | None:
    if environ.get("AFOS_LLM_PROVIDER", "").strip() != "openai":
        return None
    if not environ.get("OPENAI_API_KEY", "").strip():
        return None
    try:
        return GenerationSettings(
            model=environ.get("AFOS_LLM_MODEL", "").strip(),
            timeout_seconds=int(environ.get("AFOS_LLM_TIMEOUT_SECONDS", "45")),
            max_output_tokens=int(environ.get("AFOS_LLM_MAX_OUTPUT_TOKENS", "1500")),
            context_messages=int(environ.get("AFOS_LLM_CONTEXT_MESSAGES", "40")),
            context_characters=int(environ.get("AFOS_LLM_CONTEXT_CHARACTERS", "24000")),
        )
    except (ValueError, TypeError):
        return None
