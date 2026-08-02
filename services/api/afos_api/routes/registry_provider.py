from __future__ import annotations

from collections.abc import Callable

from afos_api.application.registry_backed_pre_eligibility import _preflight_registry
from afos_api.rule_packs.release_registry_models import RulePackReleaseRegistryV0

RegistryProvider = Callable[[], RulePackReleaseRegistryV0 | None]


def _unconfigured_registry_provider() -> None:
    return None


def get_rule_pack_release_registry_provider() -> RegistryProvider:
    """Composition hook for a server-controlled, side-effect-free v0 registry."""
    return _unconfigured_registry_provider


def load_server_controlled_registry(provider: RegistryProvider) -> RulePackReleaseRegistryV0:
    """Invoke and revalidate a provider without exposing provider failure details."""
    try:
        if not callable(provider):
            raise TypeError("unsupported registry provider")
        supplied = provider()
        _preflight_registry(supplied)  # type: ignore[arg-type]
        return RulePackReleaseRegistryV0.model_validate_json(
            RulePackReleaseRegistryV0.model_dump_json(supplied)
        )
    except Exception:
        raise RuntimeError("server-controlled registry is unavailable") from None
