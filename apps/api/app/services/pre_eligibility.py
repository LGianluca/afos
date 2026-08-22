"""Version-neutral pre-eligibility application services and dependencies."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from app.models.case_intake import PreEligibilityCaseSnapshot
from app.models.registry_backed_pre_eligibility import RegistryBackedPreEligibilityOutcome
from app.models.release_registry import RulePackReleaseRegistryV0
from app.persistence.errors import PersistenceError
from app.rule_packs.release_registry_governance import (
    RulePackReleaseRegistryV1,
    load_server_controlled_governed_registry,
)
from app.services.errors import (
    ApplicationExecutionError,
    ApplicationUnavailableError,
)
from app.services.workflows.governed_pre_eligibility import (
    GovernedPreEligibilityOutcome,
    execute_governed_pre_eligibility_workflow,
)
from app.services.workflows.registry_backed_pre_eligibility import (
    _preflight_registry,
    execute_registry_backed_pre_eligibility_workflow,
)

LegacyRegistryProvider = Callable[[], RulePackReleaseRegistryV0 | None]
GovernedRegistryProvider = Callable[[], RulePackReleaseRegistryV1 | None]


def load_server_controlled_legacy_registry(
    provider: LegacyRegistryProvider,
) -> RulePackReleaseRegistryV0:
    """Invoke and revalidate a legacy provider without leaking failure details."""
    try:
        if not callable(provider):
            raise TypeError("unsupported registry provider")
        supplied = provider()
        _preflight_registry(supplied)  # type: ignore[arg-type]
        return RulePackReleaseRegistryV0.model_validate_json(
            RulePackReleaseRegistryV0.model_dump_json(supplied)
        )
    except Exception:
        raise ApplicationExecutionError("legacy registry is unavailable") from None


@dataclass(frozen=True, slots=True)
class StaticLegacyRegistryProvider:
    registry: RulePackReleaseRegistryV0

    def __post_init__(self) -> None:
        validated = load_server_controlled_legacy_registry(lambda: self.registry)
        object.__setattr__(self, "registry", validated)

    def __call__(self) -> RulePackReleaseRegistryV0:
        return self.registry


@dataclass(frozen=True, slots=True)
class StaticGovernedRegistryProvider:
    registry: RulePackReleaseRegistryV1

    def __post_init__(self) -> None:
        validated = load_server_controlled_governed_registry(self.registry)
        object.__setattr__(self, "registry", validated)

    def __call__(self) -> RulePackReleaseRegistryV1:
        return self.registry


def execute_legacy_pre_eligibility(
    snapshot: PreEligibilityCaseSnapshot,
    provider: LegacyRegistryProvider | None,
) -> RegistryBackedPreEligibilityOutcome:
    if provider is None:
        raise ApplicationUnavailableError("legacy pre-eligibility is unavailable")
    try:
        registry = load_server_controlled_legacy_registry(provider)
        raw = execute_registry_backed_pre_eligibility_workflow(snapshot, registry)
        if type(raw) is not RegistryBackedPreEligibilityOutcome:
            raise TypeError("unsupported workflow outcome")
        return RegistryBackedPreEligibilityOutcome.model_validate_json(
            RegistryBackedPreEligibilityOutcome.model_dump_json(raw)
        )
    except PersistenceError:
        raise
    except ApplicationExecutionError:
        raise
    except Exception:
        raise ApplicationExecutionError("legacy pre-eligibility failed") from None


def execute_governed_pre_eligibility(
    snapshot: PreEligibilityCaseSnapshot,
    provider: GovernedRegistryProvider | None,
) -> GovernedPreEligibilityOutcome:
    if provider is None:
        raise ApplicationUnavailableError("governed pre-eligibility is unavailable")
    try:
        registry = load_server_controlled_governed_registry(provider())
        raw = execute_governed_pre_eligibility_workflow(snapshot, registry)
        return GovernedPreEligibilityOutcome.model_validate_json(raw.model_dump_json())
    except PersistenceError:
        raise
    except Exception:
        raise ApplicationExecutionError("governed pre-eligibility failed") from None
