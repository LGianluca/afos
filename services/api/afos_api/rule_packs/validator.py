from __future__ import annotations

import hmac
import re
from pathlib import Path

from pydantic import ValidationError

from afos_api.rule_packs.canonical import (
    editorial_rule_projection,
    manifest_projection,
    pack_projection,
    semantic_sha256,
)
from afos_api.rule_packs.loader import (
    DEFAULT_LIMITS,
    EditorialBoundaryError,
    LoaderLimits,
    inspect_rule_pack_root,
    load_editorial_document,
    parse_editorial_yaml,
)
from afos_api.rule_packs.models import (
    IDENTIFIER_PATTERN,
    SEMVER_PATTERN,
    ArtifactDigest,
    CompiledEditorialRule,
    DeclaredPathError,
    DraftRulePackManifest,
    DraftRulePackValidation,
    EditorialRule,
    IssueCode,
    IssueSeverity,
    ValidationIssue,
    ValidationReport,
    issue_sort_key,
    validate_safe_relative_path,
)
from afos_api.rules.models import BindingLevel, LifecycleStatus


def validate_draft_rule_pack(
    path: Path,
    *,
    limits: LoaderLimits = DEFAULT_LIMITS,
) -> DraftRulePackValidation:
    issues = _IssueCollector(limits.max_issues)
    issues.append(
        _issue(
            IssueCode.PUBLICATION_GATE_NOT_EVALUATED,
            IssueSeverity.WARNING,
            "manifest.yaml",
            "publication gate is not evaluated by the draft boundary",
        )
    )
    artifacts: list[ArtifactDigest] = []
    compiled_rules: list[CompiledEditorialRule] = []
    manifest: DraftRulePackManifest | None = None
    raw_manifest: dict[str, object] | None = None

    try:
        inventory = inspect_rule_pack_root(path, limits)
        loaded_manifest = load_editorial_document(
            inventory.root,
            "manifest.yaml",
            limits,
            max_bytes=limits.manifest_bytes,
        )
        raw_manifest = parse_editorial_yaml(
            loaded_manifest.content,
            source_file="manifest.yaml",
            limits=limits,
        )
        _validate_raw_declaration_paths(raw_manifest, issues)
        if not _is_raw_draft_unvalidated(raw_manifest):
            issues.append(
                _issue(
                    IssueCode.NON_DRAFT_ARTIFACT_UNSUPPORTED,
                    IssueSeverity.ERROR,
                    "manifest.yaml",
                    "only DRAFT and UNVALIDATED manifests are supported",
                    "/lifecycle_status",
                )
            )
        manifest = DraftRulePackManifest.model_validate(raw_manifest)
        artifacts.append(
            ArtifactDigest(
                source_file="manifest.yaml",
                source_sha256=loaded_manifest.source_sha256,
                semantic_sha256=semantic_sha256(manifest_projection(manifest)),
            )
        )
    except EditorialBoundaryError as exc:
        issues.append(
            _issue(exc.code, IssueSeverity.ERROR, exc.source_file, exc.safe_message)
        )
        return _result(
            issues,
            artifacts,
            None,
            compiled_rules,
            raw_manifest=raw_manifest,
            limits=limits,
        )
    except ValidationError as exc:
        assert "loaded_manifest" in locals()
        artifacts.append(
            ArtifactDigest(
                source_file="manifest.yaml",
                source_sha256=loaded_manifest.source_sha256,
            )
        )
        issues.extend(_schema_issues(exc, "manifest.yaml", max_issues=limits.max_issues))
        return _result(
            issues,
            artifacts,
            None,
            compiled_rules,
            raw_manifest=raw_manifest,
            limits=limits,
        )

    assert manifest is not None
    if manifest.test_vector_files:
        issues.append(
            _issue(
                IssueCode.TEST_VECTOR_CONTENT_NOT_EVALUATED,
                IssueSeverity.WARNING,
                "manifest.yaml",
                "test vector content is not evaluated by the draft boundary",
                "/test_vector_files",
            )
        )
    manifest_supported = not (
        manifest.lifecycle_status is not LifecycleStatus.DRAFT
        or manifest.binding_level is not BindingLevel.UNVALIDATED
    )
    if not manifest_supported and not any(
        issue.issue_code is IssueCode.NON_DRAFT_ARTIFACT_UNSUPPORTED
        for issue in issues
    ):
        issues.append(
            _issue(
                IssueCode.NON_DRAFT_ARTIFACT_UNSUPPORTED,
                IssueSeverity.ERROR,
                "manifest.yaml",
                "only DRAFT and UNVALIDATED manifests are supported",
                "/lifecycle_status",
            )
        )

    _validate_declared_counts(manifest, limits, issues)
    _validate_declaration_paths(manifest, issues)
    sources = _validate_source_registry(manifest, issues)
    interpretations = _validate_interpretation_registry(manifest, sources, issues)

    inventory_set = set(inventory.files)
    declared_rule_paths = {item.path for item in manifest.rule_files}
    declared_test_paths = {item.path for item in manifest.test_vector_files}
    allowed_files = {
        "manifest.yaml",
        "README.md",
        *declared_rule_paths,
        *declared_test_paths,
    }
    for orphan in sorted(set(inventory.files) - allowed_files):
        code = (
            IssueCode.FILE_EXTENSION_FORBIDDEN
            if (orphan.startswith("rules/") or orphan.startswith("tests/"))
            and not orphan.endswith(".yaml")
            else IssueCode.FILE_ORPHAN
        )
        issues.append(
            _issue(
                code,
                IssueSeverity.ERROR,
                orphan,
                "file is present but is not an allowed declared artifact",
            )
        )

    for declaration in sorted(manifest.test_vector_files, key=lambda item: item.path):
        if declaration.path not in inventory_set:
            issues.append(
                _issue(
                    IssueCode.FILE_MISSING,
                    IssueSeverity.ERROR,
                    declaration.path,
                    "declared test vector file does not exist",
                )
            )
            continue
        try:
            loaded = load_editorial_document(
                inventory.root,
                declaration.path,
                limits,
                max_bytes=limits.test_vector_bytes,
            )
        except EditorialBoundaryError as exc:
            issues.append(
                _issue(exc.code, IssueSeverity.ERROR, exc.source_file, exc.safe_message)
            )
            continue
        artifacts.append(
            ArtifactDigest(
                source_file=declaration.path,
                source_sha256=loaded.source_sha256,
            )
        )
        _check_expected_hash(
            declaration.source_sha256,
            loaded.source_sha256,
            declaration.path,
            issues,
        )

    seen_rule_ids: set[str] = set()
    seen_rule_versions: set[tuple[str, str]] = set()
    for declaration in sorted(manifest.rule_files, key=lambda item: item.path):
        if declaration.path not in inventory_set:
            issues.append(
                _issue(
                    IssueCode.FILE_MISSING,
                    IssueSeverity.ERROR,
                    declaration.path,
                    "declared rule file does not exist",
                    rule_id=declaration.rule_id,
                )
            )
            continue
        compiled = _validate_rule_declaration(
            inventory.root,
            declaration,
            manifest,
            sources,
            interpretations,
            limits,
            issues,
            artifacts,
            seen_rule_ids,
            seen_rule_versions,
        )
        if compiled is not None and manifest_supported:
            compiled_rules.append(compiled)

    return _result(
        issues,
        artifacts,
        manifest,
        compiled_rules,
        raw_manifest=raw_manifest,
        limits=limits,
    )


def _validate_rule_declaration(
    root: Path,
    declaration,
    manifest: DraftRulePackManifest,
    sources: dict[tuple[str, str], object],
    interpretations: dict[tuple[str, str], object],
    limits: LoaderLimits,
    issues: list[ValidationIssue],
    artifacts: list[ArtifactDigest],
    seen_rule_ids: set[str],
    seen_rule_versions: set[tuple[str, str]],
) -> CompiledEditorialRule | None:
    try:
        loaded = load_editorial_document(
            root, declaration.path, limits, max_bytes=limits.rule_bytes
        )
        raw_rule = parse_editorial_yaml(
            loaded.content, source_file=declaration.path, limits=limits
        )
        raw_rule_unsupported = not _is_raw_draft_unvalidated(raw_rule)
        if raw_rule_unsupported:
            issues.append(
                _issue(
                    IssueCode.NON_DRAFT_ARTIFACT_UNSUPPORTED,
                    IssueSeverity.ERROR,
                    declaration.path,
                    "only DRAFT and UNVALIDATED rules are supported",
                    "/lifecycle_status",
                    declaration.rule_id,
                )
            )
        editorial_rule = EditorialRule.model_validate(raw_rule)
    except EditorialBoundaryError as exc:
        issues.append(_issue(exc.code, IssueSeverity.ERROR, exc.source_file, exc.safe_message))
        return None
    except ValidationError as exc:
        artifacts.append(
            ArtifactDigest(source_file=declaration.path, source_sha256=loaded.source_sha256)
        )
        issues.extend(
            _schema_issues(
                exc,
                declaration.path,
                declaration.rule_id,
                max_issues=limits.max_issues,
            )
        )
        return None

    _check_expected_hash(
        declaration.source_sha256, loaded.source_sha256, declaration.path, issues
    )

    if raw_rule_unsupported or (
        editorial_rule.lifecycle_status is not LifecycleStatus.DRAFT
        or editorial_rule.binding_level is not BindingLevel.UNVALIDATED
    ):
        artifacts.append(
            ArtifactDigest(source_file=declaration.path, source_sha256=loaded.source_sha256)
        )
        return None

    try:
        engine_rule = editorial_rule.to_engine()
    except ValidationError as exc:
        artifacts.append(
            ArtifactDigest(source_file=declaration.path, source_sha256=loaded.source_sha256)
        )
        issues.extend(
            _schema_issues(
                exc,
                declaration.path,
                editorial_rule.id,
                max_issues=limits.max_issues,
            )
        )
        return None
    rule_projection = editorial_rule_projection(
        rule=engine_rule,
        measure_id=editorial_rule.measure_id,
        interpretation_id=editorial_rule.interpretation_id,
        interpretation_version=editorial_rule.interpretation_version,
    )
    rule_semantic_hash = semantic_sha256(rule_projection)
    artifacts.append(
        ArtifactDigest(
            source_file=declaration.path,
            source_sha256=loaded.source_sha256,
            semantic_sha256=rule_semantic_hash,
        )
    )

    rule_id = editorial_rule.id
    identity = (rule_id, editorial_rule.rule_version)
    if identity in seen_rule_versions:
        issues.append(
            _issue(
                IssueCode.DUPLICATE_RULE_ID_VERSION,
                IssueSeverity.ERROR,
                declaration.path,
                "rule identity and version are duplicated",
                "/id",
                rule_id,
            )
        )
    elif rule_id in seen_rule_ids:
        issues.append(
            _issue(
                IssueCode.DUPLICATE_RULE_ID,
                IssueSeverity.ERROR,
                declaration.path,
                "rule identifier is duplicated",
                "/id",
                rule_id,
            )
        )
    seen_rule_ids.add(rule_id)
    seen_rule_versions.add(identity)

    if identity != (declaration.rule_id, declaration.rule_version):
        issues.append(
            _issue(
                IssueCode.RULE_IDENTITY_MISMATCH,
                IssueSeverity.ERROR,
                declaration.path,
                "rule identity does not match its manifest declaration",
                "/id",
                rule_id,
            )
        )
    if editorial_rule.measure_id != manifest.measure_id:
        issues.append(
            _issue(
                IssueCode.MEASURE_ID_MISMATCH,
                IssueSeverity.ERROR,
                declaration.path,
                "rule measure does not match the manifest measure",
                "/measure_id",
                rule_id,
            )
        )
    if (
        (
            manifest.effective_from is not None
            and editorial_rule.effective_from < manifest.effective_from
        )
        or (
            manifest.effective_to is not None
            and (
                editorial_rule.effective_to is None
                or editorial_rule.effective_to > manifest.effective_to
            )
        )
    ):
        issues.append(
            _issue(
                IssueCode.EFFECTIVE_PERIOD_MISMATCH,
                IssueSeverity.ERROR,
                declaration.path,
                "rule effective period is not contained in the pack period",
                "/effective_from",
                rule_id,
            )
        )

    interpretation_key = (
        editorial_rule.interpretation_id,
        editorial_rule.interpretation_version,
    )
    interpretation = interpretations.get(interpretation_key)
    if interpretation is None:
        same_id = any(key[0] == editorial_rule.interpretation_id for key in interpretations)
        issues.append(
            _issue(
                IssueCode.INTERPRETATION_VERSION_MISMATCH
                if same_id
                else IssueCode.INTERPRETATION_NOT_FOUND,
                IssueSeverity.ERROR,
                declaration.path,
                "rule interpretation reference cannot be resolved",
                "/interpretation_id",
                rule_id,
            )
        )
    else:
        interpretation_refs = {
            (reference.source_id, reference.source_version, reference.locator)
            for reference in interpretation.source_refs
        }
        if interpretation.status is not LifecycleStatus.APPROVED:
            issues.append(
                _issue(
                    IssueCode.INTERPRETATION_NOT_APPROVED,
                    IssueSeverity.WARNING,
                    declaration.path,
                    "draft rule references an interpretation that is not approved",
                    "/interpretation_id",
                    rule_id,
                )
            )
        for reference in editorial_rule.normative_references:
            reference_key = (reference.source_id, reference.source_version)
            if reference_key not in sources:
                issues.append(
                    _issue(
                        IssueCode.SOURCE_REFERENCE_NOT_FOUND,
                        IssueSeverity.ERROR,
                        declaration.path,
                        "rule normative source reference cannot be resolved",
                        "/normative_references",
                        rule_id,
                    )
                )
            if (*reference_key, reference.locator) not in interpretation_refs:
                issues.append(
                    _issue(
                        IssueCode.RULE_SOURCE_NOT_LINKED_BY_INTERPRETATION,
                        IssueSeverity.ERROR,
                        declaration.path,
                        "rule source is not linked by its interpretation",
                        "/normative_references",
                        rule_id,
                    )
                )

    return CompiledEditorialRule(
        rule=engine_rule,
        measure_id=editorial_rule.measure_id,
        interpretation_id=editorial_rule.interpretation_id,
        interpretation_version=editorial_rule.interpretation_version,
        source_file=declaration.path,
        source_sha256=loaded.source_sha256,
        semantic_sha256=rule_semantic_hash,
    )


def _validate_declared_counts(
    manifest: DraftRulePackManifest,
    limits: LoaderLimits,
    issues: list[ValidationIssue],
) -> None:
    if len(manifest.rule_files) > limits.max_rules:
        issues.append(
            _issue(
                IssueCode.FILE_COUNT_EXCEEDED,
                IssueSeverity.ERROR,
                "manifest.yaml",
                "manifest declares too many rule files",
                "/rule_files",
            )
        )
    if len(manifest.test_vector_files) > limits.max_test_vectors:
        issues.append(
            _issue(
                IssueCode.FILE_COUNT_EXCEEDED,
                IssueSeverity.ERROR,
                "manifest.yaml",
                "manifest declares too many test vector files",
                "/test_vector_files",
            )
        )


def _validate_declaration_paths(
    manifest: DraftRulePackManifest, issues: list[ValidationIssue]
) -> None:
    paths = [item.path for item in (*manifest.rule_files, *manifest.test_vector_files)]
    folded: set[str] = set()
    for declaration_type, declarations in (
        ("rules/", manifest.rule_files),
        ("tests/", manifest.test_vector_files),
    ):
        for declaration in declarations:
            if not declaration.path.startswith(declaration_type):
                issues.append(
                    _issue(
                        IssueCode.PATH_INVALID,
                        IssueSeverity.ERROR,
                        "manifest.yaml",
                        "declared artifact is outside its required directory",
                        "/rule_files" if declaration_type == "rules/" else "/test_vector_files",
                    )
                )
    for path in sorted(paths):
        key = path.casefold()
        if key in folded:
            issues.append(
                _issue(
                    IssueCode.DUPLICATE_FILE_PATH,
                    IssueSeverity.ERROR,
                    "manifest.yaml",
                    "manifest contains duplicate or case-colliding paths",
                    "/rule_files",
                )
            )
        folded.add(key)


def _validate_source_registry(
    manifest: DraftRulePackManifest, issues: list[ValidationIssue]
) -> dict[tuple[str, str], object]:
    sources: dict[tuple[str, str], object] = {}
    for source in sorted(
        manifest.normative_sources, key=lambda item: (item.source_id, item.source_version)
    ):
        key = (source.source_id, source.source_version)
        if key in sources:
            issues.append(
                _issue(
                    IssueCode.DUPLICATE_SOURCE,
                    IssueSeverity.ERROR,
                    "manifest.yaml",
                    "normative source identity and version are duplicated",
                    "/normative_sources",
                )
            )
        sources[key] = source
        if (
            source.verification_status.value == "PENDING"
            or source.content_sha256 == "PENDING"
            or source.official_uri in {None, "PENDING"}
        ):
            issues.append(
                _issue(
                    IssueCode.SOURCE_PENDING,
                    IssueSeverity.WARNING,
                    "manifest.yaml",
                    "draft normative source contains pending editorial metadata",
                    "/normative_sources",
                )
            )
    return sources


def _validate_interpretation_registry(
    manifest: DraftRulePackManifest,
    sources: dict[tuple[str, str], object],
    issues: list[ValidationIssue],
) -> dict[tuple[str, str], object]:
    interpretations: dict[tuple[str, str], object] = {}
    for interpretation in sorted(
        manifest.interpretations,
        key=lambda item: (item.interpretation_id, item.interpretation_version),
    ):
        key = (interpretation.interpretation_id, interpretation.interpretation_version)
        if key in interpretations:
            issues.append(
                _issue(
                    IssueCode.DUPLICATE_INTERPRETATION,
                    IssueSeverity.ERROR,
                    "manifest.yaml",
                    "interpretation identity and version are duplicated",
                    "/interpretations",
                )
            )
        interpretations[key] = interpretation
        for reference in interpretation.source_refs:
            if (reference.source_id, reference.source_version) not in sources:
                issues.append(
                    _issue(
                        IssueCode.INTERPRETATION_SOURCE_NOT_FOUND,
                        IssueSeverity.ERROR,
                        "manifest.yaml",
                        "interpretation source reference cannot be resolved",
                        "/interpretations/source_refs",
                    )
                )
    return interpretations


def _check_expected_hash(
    expected: str,
    actual: str,
    source_file: str,
    issues: list[ValidationIssue],
) -> None:
    if expected == "PENDING":
        issues.append(
            _issue(
                IssueCode.SOURCE_HASH_PENDING,
                IssueSeverity.WARNING,
                source_file,
                "expected source hash is pending",
            )
        )
    elif not hmac.compare_digest(expected, actual):
        issues.append(
            _issue(
                IssueCode.SOURCE_HASH_MISMATCH,
                IssueSeverity.ERROR,
                source_file,
                "source hash does not match the manifest declaration",
            )
        )


def _schema_issues(
    error: ValidationError,
    source_file: str,
    rule_id: str | None = None,
    *,
    max_issues: int,
) -> tuple[ValidationIssue, ...]:
    issues = []
    details = error.errors(include_url=False, include_context=False, include_input=False)
    for detail in details[:max_issues]:
        location = (
            "/<extra>"
            if detail["type"] == "extra_forbidden"
            else "/" + "/".join(str(item) for item in detail["loc"])
        )
        issues.append(
            _issue(
                IssueCode.SCHEMA_INVALID,
                IssueSeverity.ERROR,
                source_file,
                "editorial document does not conform to its strict schema",
                location,
                rule_id,
            )
        )
    return tuple(issues)


def _issue(
    code: IssueCode,
    severity: IssueSeverity,
    source_file: str,
    message: str,
    field_path: str = "",
    rule_id: str | None = None,
) -> ValidationIssue:
    return ValidationIssue(
        source_file=source_file,
        field_path=field_path,
        issue_code=code,
        severity=severity,
        message=message,
        rule_id=rule_id,
    )


def _result(
    issues: list[ValidationIssue],
    artifacts: list[ArtifactDigest],
    manifest: DraftRulePackManifest | None,
    compiled_rules: list[CompiledEditorialRule],
    *,
    raw_manifest: dict[str, object] | None,
    limits: LoaderLimits,
) -> DraftRulePackValidation:
    original_errors = sum(issue.severity is IssueSeverity.ERROR for issue in issues)
    ordered_issues = _limit_issues(issues, limits.max_issues)
    unique_artifacts = {artifact.source_file: artifact for artifact in artifacts}
    ordered_artifacts = tuple(
        sorted(unique_artifacts.values(), key=lambda item: item.source_file)
    )
    errors = sum(issue.severity is IssueSeverity.ERROR for issue in ordered_issues)
    warnings = sum(issue.severity is IssueSeverity.WARNING for issue in ordered_issues)
    pack_hash = None
    if original_errors == 0 and manifest is not None:
        pack_hash = semantic_sha256(pack_projection(manifest, tuple(compiled_rules)))
    pack_id = manifest.pack_id if manifest is not None else _safe_identity(raw_manifest, "pack_id")
    pack_version = (
        manifest.pack_version
        if manifest is not None
        else _safe_identity(raw_manifest, "pack_version")
    )
    report = ValidationReport(
        pack_id=pack_id,
        pack_version=pack_version,
        is_structurally_valid=errors == 0,
        error_count=errors,
        warning_count=warnings,
        issues=ordered_issues,
        artifact_digests=ordered_artifacts,
        pack_semantic_sha256=pack_hash,
    )
    return DraftRulePackValidation(
        report=report,
        manifest=manifest,
        compiled_rules=(
            tuple(sorted(compiled_rules, key=lambda item: (item.rule.id, item.rule.rule_version)))
            if original_errors == 0
            else ()
        ),
    )


def _safe_identity(raw: dict[str, object] | None, field: str) -> str | None:
    if raw is None:
        return None
    value = raw.get(field)
    pattern = IDENTIFIER_PATTERN if field == "pack_id" else SEMVER_PATTERN
    if isinstance(value, str) and re.fullmatch(pattern, value) is not None:
        return value
    return None


def _is_raw_draft_unvalidated(raw: dict[str, object]) -> bool:
    return (
        raw.get("lifecycle_status") == "DRAFT"
        and raw.get("binding_level") == "UNVALIDATED"
    )


def _validate_raw_declaration_paths(
    raw_manifest: dict[str, object], issues: list[ValidationIssue]
) -> None:
    for field_name, required_directory in (
        ("rule_files", "rules"),
        ("test_vector_files", "tests"),
    ):
        declarations = raw_manifest.get(field_name)
        if not isinstance(declarations, list):
            continue
        for index, declaration in enumerate(declarations):
            if not isinstance(declaration, dict):
                continue
            value = declaration.get("path")
            field_path = f"/{field_name}/{index}/path"
            if not isinstance(value, str):
                issues.append(
                    _issue(
                        IssueCode.PATH_INVALID,
                        IssueSeverity.ERROR,
                        "manifest.yaml",
                        "declared artifact path is invalid",
                        field_path,
                    )
                )
                continue
            try:
                validate_safe_relative_path(
                    value,
                    required_directory=required_directory,
                    require_yaml=True,
                )
            except DeclaredPathError as exc:
                issues.append(
                    _issue(
                        exc.code,
                        IssueSeverity.ERROR,
                        "manifest.yaml",
                        exc.safe_message,
                        field_path,
                    )
                )


def _limit_issues(
    issues: list[ValidationIssue], max_issues: int
) -> tuple[ValidationIssue, ...]:
    ordered = tuple(sorted(issues, key=issue_sort_key))
    was_truncated = isinstance(issues, _IssueCollector) and issues.was_truncated
    if len(ordered) <= max_issues and not was_truncated:
        return ordered
    publication = next(
        issue
        for issue in ordered
        if issue.issue_code is IssueCode.PUBLICATION_GATE_NOT_EVALUATED
    )
    candidates = [issue for issue in ordered if issue is not publication]
    limit_issue = _issue(
        IssueCode.ISSUE_LIMIT_EXCEEDED,
        IssueSeverity.WARNING,
        "manifest.yaml",
        "validation issue limit was exceeded",
    )
    selected = [*candidates[: max_issues - 2], publication, limit_issue]
    return tuple(sorted(selected, key=issue_sort_key))


class _IssueCollector(list[ValidationIssue]):
    def __init__(self, max_issues: int) -> None:
        super().__init__()
        self.max_issues = max_issues
        self.was_truncated = False

    def append(self, issue: ValidationIssue) -> None:
        super().append(issue)
        if self.was_truncated or len(self) > self.max_issues:
            self.was_truncated = True
            self._retain_deterministic_prefix()

    def extend(self, issues) -> None:
        for issue in issues:
            self.append(issue)

    def _retain_deterministic_prefix(self) -> None:
        ordered = sorted(self, key=issue_sort_key)
        publication = next(
            issue
            for issue in ordered
            if issue.issue_code is IssueCode.PUBLICATION_GATE_NOT_EVALUATED
        )
        candidates = [issue for issue in ordered if issue is not publication]
        retained = [*candidates[: self.max_issues - 2], publication]
        super().clear()
        super().extend(sorted(retained, key=issue_sort_key))
