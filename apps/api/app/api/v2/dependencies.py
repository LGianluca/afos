"""Version 2 dependency ownership over neutral application providers."""

from app.application.pre_eligibility import (
    GovernedRegistryProvider,
    StaticGovernedRegistryProvider,
)

__all__ = ["GovernedRegistryProvider", "StaticGovernedRegistryProvider"]
