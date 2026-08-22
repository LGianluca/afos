"""HTTP request and response ownership for API v2."""

from __future__ import annotations

from typing import Literal, TypeAlias

from app.api.lib.errors import ApiError
from app.models.case_intake import PreEligibilityCaseSnapshot
from app.models.pre_eligibility import ApplicationModel
from app.services.workflows.governed_pre_eligibility import GovernedPreEligibilityOutcome


class GovernedPreEligibilityApiRequest(ApplicationModel):
    schema_version: Literal["afos.pre-eligibility-api-request/v1"] = (
        "afos.pre-eligibility-api-request/v1"
    )
    snapshot: PreEligibilityCaseSnapshot


GovernedPreEligibilityResponse: TypeAlias = GovernedPreEligibilityOutcome  # noqa: UP040

__all__ = [
    "ApiError",
    "GovernedPreEligibilityApiRequest",
    "GovernedPreEligibilityResponse",
]
