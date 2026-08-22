"""HTTP request and response ownership for API v1."""

from __future__ import annotations

from typing import Literal, TypeAlias

from app.api.shared.errors import ApiError
from app.models.case_intake import PreEligibilityCaseSnapshot
from app.models.pre_eligibility import ApplicationModel
from app.models.registry_backed_pre_eligibility import RegistryBackedPreEligibilityOutcome

PRE_ELIGIBILITY_API_REQUEST_VERSION = "afos.pre-eligibility-api-request/v0"


class PreEligibilityApiRequest(ApplicationModel):
    schema_version: Literal["afos.pre-eligibility-api-request/v0"] = (
        PRE_ELIGIBILITY_API_REQUEST_VERSION
    )
    snapshot: PreEligibilityCaseSnapshot


PreEligibilityResponse: TypeAlias = RegistryBackedPreEligibilityOutcome  # noqa: UP040

__all__ = ["ApiError", "PreEligibilityApiRequest", "PreEligibilityResponse"]
