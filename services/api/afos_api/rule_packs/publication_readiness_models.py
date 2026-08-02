from __future__ import annotations

import hmac
from enum import StrEnum
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from afos_api.rules.models import LifecycleStatus

IDENTIFIER_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:-]*$"
SEMVER_PATTERN = r"^[0-9]+\.[0-9]+\.[0-9]+$"
SHA256_PATTERN = r"^[0-9a-f]{64}$"
READINESS_CONTRACT_VERSION = "afos.piemonte-publication-readiness/v0"


class PublicationReadinessModel(BaseModel):
    __test__: ClassVar[bool] = False
    model_config = ConfigDict(
        extra="forbid", frozen=True, strict=True, revalidate_instances="always"
    )


class PublicationReadinessEnum(StrEnum):
    __test__ = False


class PublicationReadinessStatus(PublicationReadinessEnum):
    READY_FOR_HUMAN_REVIEW = "READY_FOR_HUMAN_REVIEW"
    BLOCKED = "BLOCKED"


class ReadinessWarningCode(PublicationReadinessEnum):
    INTERPRETATION_NOT_APPROVED = "INTERPRETATION_NOT_APPROVED"
    PUBLICATION_GATE_NOT_EVALUATED = "PUBLICATION_GATE_NOT_EVALUATED"
    TEST_VECTOR_CONTENT_NOT_EVALUATED = "TEST_VECTOR_CONTENT_NOT_EVALUATED"


class ReadinessFindingCode(PublicationReadinessEnum):
    INTERPRETATION_APPROVAL_REQUIRED = "INTERPRETATION_APPROVAL_REQUIRED"
    CANDIDATE_PREPARATION_BLOCKED = "CANDIDATE_PREPARATION_BLOCKED"
    TEST_RUN_BLOCKED = "TEST_RUN_BLOCKED"
    TEST_REPORT_NOT_PASSED = "TEST_REPORT_NOT_PASSED"
    PUBLICATION_POLICY_BLOCKED = "PUBLICATION_POLICY_BLOCKED"
    PUBLICATION_POLICY_NOT_SATISFIED = "PUBLICATION_POLICY_NOT_SATISFIED"
    READINESS_REQUIREMENTS_NOT_MET = "READINESS_REQUIREMENTS_NOT_MET"


FINDING_MESSAGES = {
    ReadinessFindingCode.INTERPRETATION_APPROVAL_REQUIRED: (
        "editorial interpretation approval is required"
    ),
    ReadinessFindingCode.CANDIDATE_PREPARATION_BLOCKED: (
        "publication candidate preparation is blocked"
    ),
    ReadinessFindingCode.TEST_RUN_BLOCKED: "deterministic test run is blocked",
    ReadinessFindingCode.TEST_REPORT_NOT_PASSED: "deterministic test report is not passed",
    ReadinessFindingCode.PUBLICATION_POLICY_BLOCKED: (
        "publication policy evaluation is blocked"
    ),
    ReadinessFindingCode.PUBLICATION_POLICY_NOT_SATISFIED: (
        "publication policy is not satisfied"
    ),
    ReadinessFindingCode.READINESS_REQUIREMENTS_NOT_MET: (
        "publication readiness requirements are not met"
    ),
}


class HumanReviewArea(PublicationReadinessEnum):
    EDITORIAL_INTERPRETATIONS = "EDITORIAL_INTERPRETATIONS"
    MEASURE_OWNER = "MEASURE_OWNER"
    INDEPENDENT_REVIEWER = "INDEPENDENT_REVIEWER"
    CROSS_ROLE = "CROSS_ROLE"


class HumanReviewChecklistCode(PublicationReadinessEnum):
    REVIEW_ALL_INTERPRETATIONS = "REVIEW_ALL_INTERPRETATIONS"
    RECORD_REAL_INTERPRETATION_DECISIONS = "RECORD_REAL_INTERPRETATION_DECISIONS"
    MEASURE_OWNER_ATTESTATION_REQUIRED = "MEASURE_OWNER_ATTESTATION_REQUIRED"
    INDEPENDENT_REVIEWER_ATTESTATION_REQUIRED = "INDEPENDENT_REVIEWER_ATTESTATION_REQUIRED"
    DISTINCT_ATTESTATION_ACTORS_REQUIRED = "DISTINCT_ATTESTATION_ACTORS_REQUIRED"
    REAL_DECISION_RECORD_IDS_REQUIRED = "REAL_DECISION_RECORD_IDS_REQUIRED"
    CONFIRM_FOUR_PUBLICATION_DIGESTS = "CONFIRM_FOUR_PUBLICATION_DIGESTS"


CHECKLIST_MESSAGES = {
    HumanReviewChecklistCode.REVIEW_ALL_INTERPRETATIONS: (
        "review all twelve editorial interpretations"
    ),
    HumanReviewChecklistCode.RECORD_REAL_INTERPRETATION_DECISIONS: (
        "record real reviewer and decision record identifiers for every interpretation"
    ),
    HumanReviewChecklistCode.MEASURE_OWNER_ATTESTATION_REQUIRED: (
        "obtain a future measure owner attestation"
    ),
    HumanReviewChecklistCode.INDEPENDENT_REVIEWER_ATTESTATION_REQUIRED: (
        "obtain a future independent reviewer attestation"
    ),
    HumanReviewChecklistCode.DISTINCT_ATTESTATION_ACTORS_REQUIRED: (
        "verify that future attestation actors are distinct"
    ),
    HumanReviewChecklistCode.REAL_DECISION_RECORD_IDS_REQUIRED: (
        "verify that future decision record identifiers are real"
    ),
    HumanReviewChecklistCode.CONFIRM_FOUR_PUBLICATION_DIGESTS: (
        "confirm candidate, test report, policy, and policy evaluation digests"
    ),
}


class DraftWarningSummary(PublicationReadinessModel):
    warning_code: ReadinessWarningCode
    count: int = Field(ge=1, le=100)


class SourceReferenceCatalogEntry(PublicationReadinessModel):
    source_id: str = Field(pattern=IDENTIFIER_PATTERN)
    source_version: str = Field(min_length=1, max_length=200)
    content_sha256: str = Field(pattern=SHA256_PATTERN)
    locators: tuple[str, ...] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def validate_locators(self) -> SourceReferenceCatalogEntry:
        if self.locators != tuple(sorted(set(self.locators))):
            raise ValueError("source locators must be unique and ordered")
        if any(not locator.strip() for locator in self.locators):
            raise ValueError("source locators cannot be blank")
        return self


class InterpretationReviewCatalogEntry(PublicationReadinessModel):
    interpretation_id: str = Field(pattern=IDENTIFIER_PATTERN)
    interpretation_version: str = Field(pattern=SEMVER_PATTERN)
    lifecycle_status: LifecycleStatus
    authored_by: str = Field(pattern=IDENTIFIER_PATTERN)
    reviewed_by: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN)
    decision_record_id: str | None = Field(default=None, pattern=IDENTIFIER_PATTERN)


class HumanReviewChecklistItem(PublicationReadinessModel):
    area: HumanReviewArea
    checklist_code: HumanReviewChecklistCode
    message: str

    @model_validator(mode="after")
    def validate_static_message(self) -> HumanReviewChecklistItem:
        if self.message != CHECKLIST_MESSAGES[self.checklist_code]:
            raise ValueError("human review checklist message must be static")
        return self


def required_human_review_checklist() -> tuple[HumanReviewChecklistItem, ...]:
    assignments = (
        (
            HumanReviewArea.EDITORIAL_INTERPRETATIONS,
            HumanReviewChecklistCode.REVIEW_ALL_INTERPRETATIONS,
        ),
        (
            HumanReviewArea.EDITORIAL_INTERPRETATIONS,
            HumanReviewChecklistCode.RECORD_REAL_INTERPRETATION_DECISIONS,
        ),
        (
            HumanReviewArea.MEASURE_OWNER,
            HumanReviewChecklistCode.MEASURE_OWNER_ATTESTATION_REQUIRED,
        ),
        (
            HumanReviewArea.INDEPENDENT_REVIEWER,
            HumanReviewChecklistCode.INDEPENDENT_REVIEWER_ATTESTATION_REQUIRED,
        ),
        (
            HumanReviewArea.CROSS_ROLE,
            HumanReviewChecklistCode.DISTINCT_ATTESTATION_ACTORS_REQUIRED,
        ),
        (
            HumanReviewArea.CROSS_ROLE,
            HumanReviewChecklistCode.REAL_DECISION_RECORD_IDS_REQUIRED,
        ),
        (
            HumanReviewArea.CROSS_ROLE,
            HumanReviewChecklistCode.CONFIRM_FOUR_PUBLICATION_DIGESTS,
        ),
    )
    return tuple(
        HumanReviewChecklistItem(
            area=area,
            checklist_code=code,
            message=CHECKLIST_MESSAGES[code],
        )
        for area, code in assignments
    )


class PublicationReadinessFinding(PublicationReadinessModel):
    reason_code: ReadinessFindingCode
    message: str

    @model_validator(mode="after")
    def validate_static_message(self) -> PublicationReadinessFinding:
        if self.message != FINDING_MESSAGES[self.reason_code]:
            raise ValueError("publication readiness finding message must be static")
        return self


class PublicationReadinessBundleV0(PublicationReadinessModel):
    schema_version: Literal["afos.publication-readiness-bundle/v0"] = (
        "afos.publication-readiness-bundle/v0"
    )
    contract_version: Literal[READINESS_CONTRACT_VERSION] = READINESS_CONTRACT_VERSION
    pack_id: str = Field(pattern=IDENTIFIER_PATTERN)
    pack_version: str = Field(pattern=SEMVER_PATTERN)
    measure_id: str = Field(pattern=IDENTIFIER_PATTERN)
    measure_version: str = Field(min_length=1, max_length=200)
    manifest_source_sha256: str = Field(pattern=SHA256_PATTERN)
    draft_artifact_source_catalog_sha256: str = Field(pattern=SHA256_PATTERN)
    draft_pack_semantic_sha256: str = Field(pattern=SHA256_PATTERN)
    candidate_sha256: str | None = Field(default=None, pattern=SHA256_PATTERN)
    test_report_sha256: str | None = Field(default=None, pattern=SHA256_PATTERN)
    test_report_passed: bool | None = None
    policy_sha256: str = Field(pattern=SHA256_PATTERN)
    policy_evaluation_sha256: str | None = Field(default=None, pattern=SHA256_PATTERN)
    publication_policy_satisfied: bool | None = None
    declared_rule_count: int = Field(ge=0, le=100)
    declared_suite_count: int = Field(ge=0, le=1_000)
    declared_case_count: int = Field(ge=0, le=1_000)
    official_completed_case_count: int | None = Field(default=None, ge=0, le=1_000)
    official_passed_case_count: int | None = Field(default=None, ge=0, le=1_000)
    official_failed_case_count: int | None = Field(default=None, ge=0, le=1_000)
    official_blocked_case_count: int | None = Field(default=None, ge=0, le=1_000)
    official_direct_coverage_basis_points: int | None = Field(
        default=None, ge=0, le=10_000
    )
    official_execution_coverage_basis_points: int | None = Field(
        default=None, ge=0, le=10_000
    )
    warning_summary: tuple[DraftWarningSummary, ...] = Field(max_length=10)
    source_reference_catalog: tuple[SourceReferenceCatalogEntry, ...] = Field(max_length=100)
    interpretation_review_catalog: tuple[InterpretationReviewCatalogEntry, ...] = Field(
        max_length=100
    )
    human_review_checklist: tuple[HumanReviewChecklistItem, ...] = Field(min_length=7, max_length=7)
    status: PublicationReadinessStatus
    findings: tuple[PublicationReadinessFinding, ...] = Field(max_length=20)
    readiness_bundle_sha256: str = Field(pattern=SHA256_PATTERN)

    @model_validator(mode="after")
    def validate_bundle(self) -> PublicationReadinessBundleV0:
        from afos_api.rule_packs.publication_readiness_hashes import (
            publication_readiness_bundle_sha256,
        )

        warning_keys = tuple(item.warning_code.value for item in self.warning_summary)
        if warning_keys != tuple(sorted(set(warning_keys))):
            raise ValueError("warning summary must be unique and ordered")
        source_keys = tuple(
            (item.source_id, item.source_version) for item in self.source_reference_catalog
        )
        if source_keys != tuple(sorted(set(source_keys))):
            raise ValueError("source reference catalog must be unique and ordered")
        interpretation_keys = tuple(
            (item.interpretation_id, item.interpretation_version)
            for item in self.interpretation_review_catalog
        )
        if interpretation_keys != tuple(sorted(set(interpretation_keys))):
            raise ValueError("interpretation review catalog must be unique and ordered")
        if self.human_review_checklist != required_human_review_checklist():
            raise ValueError("human review checklist must match the closed checklist")
        finding_keys = tuple(item.reason_code.value for item in self.findings)
        if finding_keys != tuple(sorted(set(finding_keys))):
            raise ValueError("readiness findings must be unique and ordered")
        if (
            self.declared_rule_count,
            self.declared_suite_count,
            self.declared_case_count,
        ) != (12, 12, 49):
            raise ValueError("Piemonte declared catalog must contain 12 rules and 49 cases")
        if len(self.interpretation_review_catalog) != 12:
            raise ValueError("Piemonte interpretation catalog must contain twelve entries")
        if self.policy_sha256 != (
            "f63147e23df41367e18068d7ef5a948521b0be2f82e849ce510f404300680602"
        ):
            raise ValueError("Piemonte publication policy digest mismatch")
        warning_counts = {item.warning_code: item.count for item in self.warning_summary}
        if (
            warning_counts.get(ReadinessWarningCode.PUBLICATION_GATE_NOT_EVALUATED) != 1
            or warning_counts.get(ReadinessWarningCode.TEST_VECTOR_CONTENT_NOT_EVALUATED) != 1
        ):
            raise ValueError("Piemonte boundary warnings are incomplete")
        unapproved = sum(
            item.lifecycle_status is not LifecycleStatus.APPROVED
            for item in self.interpretation_review_catalog
        )
        if warning_counts.get(ReadinessWarningCode.INTERPRETATION_NOT_APPROVED, 0) != unapproved:
            raise ValueError("interpretation warnings do not match the review catalog")
        review_incomplete = any(
            item.lifecycle_status is not LifecycleStatus.APPROVED
            or item.reviewed_by is None
            or item.decision_record_id is None
            or item.reviewed_by == item.authored_by
            for item in self.interpretation_review_catalog
        )
        if review_incomplete != (
            ReadinessFindingCode.INTERPRETATION_APPROVAL_REQUIRED
            in {item.reason_code for item in self.findings}
        ):
            raise ValueError("interpretation review finding is inconsistent")

        official = (
            self.official_completed_case_count,
            self.official_passed_case_count,
            self.official_failed_case_count,
            self.official_blocked_case_count,
            self.official_direct_coverage_basis_points,
            self.official_execution_coverage_basis_points,
        )
        if any(value is None for value in official) and any(
            value is not None for value in official
        ):
            raise ValueError("official test metrics must be all present or all absent")
        if official[0] is not None and official[0] != official[1] + official[2]:
            raise ValueError("official test counters are inconsistent")
        if official[0] is not None and (
            official[0] != self.declared_case_count or official[3] != 0
        ):
            raise ValueError("official test counters do not cover the declared catalog")

        downstream = (
            self.candidate_sha256,
            self.test_report_sha256,
            self.policy_evaluation_sha256,
        )
        if self.test_report_sha256 is not None and self.candidate_sha256 is None:
            raise ValueError("test report digest requires candidate digest")
        if self.policy_evaluation_sha256 is not None and self.test_report_sha256 is None:
            raise ValueError("policy evaluation digest requires test report digest")
        if official[0] is None and self.test_report_sha256 is not None:
            raise ValueError("test report digest requires official metrics")
        if official[0] is not None and self.test_report_sha256 is None:
            raise ValueError("official metrics require test report digest")
        if (self.test_report_sha256 is None) != (self.test_report_passed is None):
            raise ValueError("test report decision is inconsistent")
        if self.test_report_passed is not None and self.test_report_passed != (
            official[2] == 0
        ):
            raise ValueError("test report decision does not match official metrics")
        finding_codes = {item.reason_code for item in self.findings}
        candidate_absent = self.candidate_sha256 is None
        report_absent = self.test_report_sha256 is None
        evaluation_absent = self.policy_evaluation_sha256 is None
        candidate_blocked = ReadinessFindingCode.CANDIDATE_PREPARATION_BLOCKED in finding_codes
        if candidate_blocked != (self.candidate_sha256 is None):
            raise ValueError("candidate preparation finding is inconsistent")
        if not candidate_absent and review_incomplete:
            raise ValueError("candidate digest requires complete interpretation review")
        test_run_blocked = ReadinessFindingCode.TEST_RUN_BLOCKED in finding_codes
        if test_run_blocked != (not candidate_absent and report_absent):
            raise ValueError("test run finding is inconsistent")
        report_not_passed = ReadinessFindingCode.TEST_REPORT_NOT_PASSED in finding_codes
        if report_not_passed != (
            not report_absent and self.test_report_passed is False
        ):
            raise ValueError("test report finding is inconsistent")
        policy_blocked = ReadinessFindingCode.PUBLICATION_POLICY_BLOCKED in finding_codes
        if policy_blocked != (not report_absent and evaluation_absent):
            raise ValueError("publication policy blocked finding is inconsistent")
        if evaluation_absent != (self.publication_policy_satisfied is None):
            raise ValueError("publication policy satisfaction is inconsistent")
        policy_not_satisfied = (
            ReadinessFindingCode.PUBLICATION_POLICY_NOT_SATISFIED in finding_codes
        )
        if policy_not_satisfied != (
            not evaluation_absent and self.publication_policy_satisfied is False
        ):
            raise ValueError("publication policy decision finding is inconsistent")

        readiness_requirements_not_met = (
            ReadinessFindingCode.READINESS_REQUIREMENTS_NOT_MET in finding_codes
        )
        upstream_findings = finding_codes - {
            ReadinessFindingCode.READINESS_REQUIREMENTS_NOT_MET
        }
        final_metrics_gap = (
            not review_incomplete
            and not candidate_absent
            and not report_absent
            and self.test_report_passed is True
            and not evaluation_absent
            and self.publication_policy_satisfied is True
            and not upstream_findings
            and official != (49, 49, 0, 0, 10_000, 10_000)
        )
        if readiness_requirements_not_met != final_metrics_gap:
            raise ValueError("readiness requirements finding is inconsistent")

        readiness_evidence_complete = (
            (self.declared_rule_count, self.declared_suite_count, self.declared_case_count)
            == (12, 12, 49)
            and official == (49, 49, 0, 0, 10_000, 10_000)
            and all(value is not None for value in downstream)
            and self.test_report_passed is True
            and self.publication_policy_satisfied is True
            and not review_incomplete
            and unapproved == 0
        )
        if self.status is PublicationReadinessStatus.READY_FOR_HUMAN_REVIEW:
            if not readiness_evidence_complete or self.findings:
                raise ValueError("ready bundle does not satisfy Piemonte readiness invariants")
        else:
            if not self.findings:
                raise ValueError("blocked bundle requires at least one finding")
            if readiness_evidence_complete:
                raise ValueError("complete readiness evidence cannot be declared blocked")

        if not hmac.compare_digest(
            publication_readiness_bundle_sha256(self), self.readiness_bundle_sha256
        ):
            raise ValueError("publication readiness bundle hash mismatch")
        return self


class PublicationReadinessOutcome(PublicationReadinessModel):
    bundle: PublicationReadinessBundleV0
