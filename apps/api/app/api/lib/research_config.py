"""Optional server-owned research configuration; invalid settings disable discovery."""

import json
from collections.abc import Mapping

from app.services.llm_provider import GenerationSettings
from app.services.opportunity_research import ResearchLimits, ResearchRunner

# Explicitly curated authority mapping. Other sources may be read, but cannot establish
# an official temporal state until their exact host is configured by an operator.
OFFICIAL_DOMAINS = {
    "www.regione.piemonte.it": "Portale istituzionale Regione Piemonte",
    "bandi.regione.piemonte.it": "Portale bandi Regione Piemonte",
    "www.finpiemonte.it": "Finpiemonte, finanziaria regionale",
    "www.mimit.gov.it": "Ministero delle Imprese e del Made in Italy",
    "www.invitalia.it": "Invitalia, agenzia nazionale per lo sviluppo",
    "www.unioncamere.gov.it": "Unione italiana delle Camere di commercio",
    "commission.europa.eu": "Commissione europea",
}


def research_from_env(environ: Mapping[str, str], *, openrouter_budget=None):
    provider = environ.get("AFOS_RESEARCH_PROVIDER", "").strip()
    if provider not in {"openai", "openrouter"}:
        return None, None
    key_name = "OPENROUTER_API_KEY" if provider == "openrouter" else "OPENAI_API_KEY"
    key, model = (
        environ.get(key_name, "").strip(),
        environ.get("AFOS_RESEARCH_MODEL", "").strip(),
    )
    if not key or not model:
        return None, None
    try:
        limits = ResearchLimits(
            **{
                field: int(environ.get("AFOS_RESEARCH_" + field.upper(), default))
                for field, default in ResearchLimits().__dict__.items()
            }
        )
        provider_timeout = int(environ.get(
            "AFOS_RESEARCH_PROVIDER_TIMEOUT_SECONDS", str(min(limits.timeout_seconds, 45)),
        ))
        settings = GenerationSettings(
            model=model, timeout_seconds=provider_timeout,
            orchestration_timeout_seconds=int(environ.get(
                "AFOS_RESEARCH_ORCHESTRATION_TIMEOUT_SECONDS", str(limits.timeout_seconds),
            )),
            attempt_deadline_seconds=int(environ.get(
                "AFOS_RESEARCH_ATTEMPT_DEADLINE_SECONDS", str(limits.timeout_seconds + 10),
            )),
        )
        if not provider_timeout <= limits.timeout_seconds <= settings.orchestration_seconds:
            return None, None
        domains = json.loads(environ.get("AFOS_RESEARCH_OFFICIAL_DOMAINS_JSON", "{}"))
        if (
            not isinstance(domains, dict)
            or len(domains) > 100
            or any(
                not isinstance(k, str)
                or not isinstance(v, str)
                or not v.strip()
                or len(k) > 253
                or len(v) > 300
                or any(c in k for c in "/:@ ")
                for k, v in domains.items()
            )
        ):
            return None, None
        from app.adapters.openai_research import OpenAIResearchProvider
        from app.adapters.research_sources import IsolatedSourceReader

        if provider == "openrouter":
            from app.adapters.openrouter import PAID_ENDPOINT, OpenRouterClient
            from app.adapters.openrouter_research import (
                OpenRouterResearchProvider,
                OpenRouterWebDiscovery,
            )

            discovery_service = environ.get("AFOS_RESEARCH_DISCOVERY_PROVIDER", "openrouter")
            if discovery_service not in {"openrouter", "exa"}:
                return None, None
            client = OpenRouterClient(
                key, model, provider_timeout, budget=openrouter_budget,
                endpoint=environ.get("AFOS_OPENROUTER_ENDPOINT", PAID_ENDPOINT),
            )
            if discovery_service == "exa":
                from app.adapters.exa_discovery import ExaWebDiscovery

                if openrouter_budget is not None and not callable(
                    getattr(openrouter_budget, "reserve_exa", None)
                ):
                    return None, None
                discovery = ExaWebDiscovery(environ.get("EXA_API_KEY", ""), provider_timeout,
                                            budget=openrouter_budget)
            else:
                # Paid web tools are not enabled by possession of an inference key.
                if environ.get("AFOS_OPENROUTER_WEB_SEARCH", "disabled") != "exa":
                    return None, None
                discovery = OpenRouterWebDiscovery(client, True, tuple(OFFICIAL_DOMAINS | domains))
            research_provider = OpenRouterResearchProvider(
                client, discovery,
                environ.get("AFOS_OPENROUTER_STRUCTURED_OUTPUT", "json_object"),
            )
        else:
            if environ.get("AFOS_RESEARCH_DISCOVERY_PROVIDER", "openai") != "openai":
                return None, None
            research_provider = OpenAIResearchProvider(
                key, model, timeout=provider_timeout,
                official_domains=tuple(OFFICIAL_DOMAINS | domains),
            )
        return ResearchRunner(
            research_provider, IsolatedSourceReader(OFFICIAL_DOMAINS | domains), limits,
        ), settings
    except (ValueError, TypeError):
        return None, None
