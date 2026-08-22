"""Version 1 dependency ownership over the neutral application provider."""

from app.services.pre_eligibility import LegacyRegistryProvider as RegistryProvider
from app.services.pre_eligibility import (
    StaticLegacyRegistryProvider as StaticRegistryProvider,
)

__all__ = ["RegistryProvider", "StaticRegistryProvider"]
