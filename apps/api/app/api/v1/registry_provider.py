"""Version 1 dependency ownership over the neutral application provider."""

from app.application.pre_eligibility import LegacyRegistryProvider as RegistryProvider
from app.application.pre_eligibility import (
    StaticLegacyRegistryProvider as StaticRegistryProvider,
)

__all__ = ["RegistryProvider", "StaticRegistryProvider"]
