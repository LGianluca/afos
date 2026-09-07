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


def research_from_env(environ: Mapping[str, str]):
    if environ.get("AFOS_RESEARCH_PROVIDER", "").strip() != "openai":
        return None, None
    key, model = (
        environ.get("OPENAI_API_KEY", "").strip(),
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
        settings = GenerationSettings(model=model, timeout_seconds=limits.timeout_seconds)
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

        return ResearchRunner(
            OpenAIResearchProvider(
                key,
                model,
                timeout=limits.timeout_seconds,
                official_domains=tuple(OFFICIAL_DOMAINS | domains),
            ),
            IsolatedSourceReader(OFFICIAL_DOMAINS | domains),
            limits,
        ), settings
    except (ValueError, TypeError):
        return None, None
