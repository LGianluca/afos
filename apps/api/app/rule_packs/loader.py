from __future__ import annotations

import hashlib
import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from yaml.constructor import ConstructorError
from yaml.events import DocumentStartEvent
from yaml.nodes import MappingNode
from yaml.tokens import (
    AliasToken,
    AnchorToken,
    BlockEndToken,
    BlockMappingStartToken,
    BlockSequenceStartToken,
    FlowMappingEndToken,
    FlowMappingStartToken,
    FlowSequenceEndToken,
    FlowSequenceStartToken,
    KeyToken,
    ScalarToken,
    TagToken,
)

from afos_api.rule_packs.models import (
    DeclaredPathError,
    IssueCode,
    validate_safe_relative_path,
)


@dataclass(frozen=True)
class LoaderLimits:
    manifest_bytes: int = 256 * 1024
    rule_bytes: int = 128 * 1024
    test_vector_bytes: int = 256 * 1024
    pack_bytes: int = 8 * 1024 * 1024
    max_files: int = 603
    max_rules: int = 100
    max_test_vectors: int = 500
    max_yaml_depth: int = 32
    max_yaml_nodes: int = 50_000
    max_issues: int = 1_000

    def __post_init__(self) -> None:
        if self.max_issues < 3:
            raise ValueError("max_issues must be at least 3")


DEFAULT_LIMITS = LoaderLimits()


@dataclass(frozen=True)
class PackInventory:
    root: Path
    files: tuple[str, ...]
    total_bytes: int


@dataclass(frozen=True)
class LoadedEditorialDocument:
    source_file: str
    content: bytes
    source_sha256: str


class EditorialBoundaryError(ValueError):
    def __init__(self, code: IssueCode, source_file: str, safe_message: str) -> None:
        super().__init__(safe_message)
        self.code = code
        self.source_file = source_file
        self.safe_message = safe_message


class _DuplicateKeyError(ConstructorError):
    pass


class RestrictedSafeLoader(yaml.SafeLoader):
    """SafeLoader variant used only after a bounded token scan."""


RestrictedSafeLoader.yaml_implicit_resolvers = {
    key: [
        resolver
        for resolver in resolvers
        if resolver[0] != "tag:yaml.org,2002:timestamp"
    ]
    for key, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}


def _construct_unique_mapping(
    loader: RestrictedSafeLoader, node: MappingNode, deep: bool = False
) -> dict[Any, Any]:
    loader.flatten_mapping(node)
    mapping: dict[Any, Any] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            duplicate = key in mapping
        except TypeError as exc:
            raise _DuplicateKeyError(None, None, "mapping key is not scalar", None) from exc
        if duplicate:
            raise _DuplicateKeyError(None, None, "duplicate mapping key", None)
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


RestrictedSafeLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_unique_mapping,
)


def inspect_rule_pack_root(
    path: Path, limits: LoaderLimits = DEFAULT_LIMITS
) -> PackInventory:
    resolved_root = _validate_rule_pack_root(path)
    files: list[str] = []
    total_bytes = 0
    for current, directory_names, file_names in os.walk(resolved_root, followlinks=False):
        current_path = Path(current)
        for name in tuple(directory_names):
            candidate = current_path / name
            if _is_link_or_reparse(candidate):
                relative = candidate.relative_to(resolved_root).as_posix()
                raise EditorialBoundaryError(
                    IssueCode.SYMLINK_FORBIDDEN,
                    _safe_relative_label(relative),
                    "links and reparse points are forbidden in rule packs",
                )
        for name in file_names:
            candidate = current_path / name
            relative = candidate.relative_to(resolved_root).as_posix()
            validate_relative_path(relative)
            if _is_link_or_reparse(candidate):
                raise EditorialBoundaryError(
                    IssueCode.SYMLINK_FORBIDDEN,
                    relative,
                    "links and reparse points are forbidden in rule packs",
                )
            files.append(relative)
            total_bytes += candidate.stat().st_size

    if len(files) > limits.max_files:
        raise EditorialBoundaryError(
            IssueCode.FILE_COUNT_EXCEEDED,
            "manifest.yaml",
            "rule pack contains too many files",
        )
    if total_bytes > limits.pack_bytes:
        raise EditorialBoundaryError(
            IssueCode.PACK_TOO_LARGE,
            "manifest.yaml",
            "rule pack exceeds the total size limit",
        )
    folded = [value.casefold() for value in files]
    if len(folded) != len(set(folded)):
        raise EditorialBoundaryError(
            IssueCode.PATH_INVALID,
            "manifest.yaml",
            "rule pack contains case-insensitive path collisions",
        )
    return PackInventory(
        root=resolved_root,
        files=tuple(sorted(files)),
        total_bytes=total_bytes,
    )


def validate_relative_path(relative_path: str) -> str:
    try:
        return validate_safe_relative_path(relative_path)
    except DeclaredPathError as exc:
        raise EditorialBoundaryError(
            exc.code, "manifest.yaml", exc.safe_message
        ) from exc


def load_editorial_document(
    pack_root: Path,
    relative_path: str,
    limits: LoaderLimits = DEFAULT_LIMITS,
    *,
    max_bytes: int | None = None,
) -> LoadedEditorialDocument:
    resolved_root = _validate_rule_pack_root(pack_root)
    relative_path = validate_relative_path(relative_path)
    if not relative_path.endswith(".yaml"):
        raise EditorialBoundaryError(
            IssueCode.FILE_EXTENSION_FORBIDDEN,
            relative_path,
            "editorial documents must use the .yaml extension",
        )
    candidate = resolved_root.joinpath(*relative_path.split("/"))
    if not candidate.exists():
        raise EditorialBoundaryError(
            IssueCode.FILE_MISSING, relative_path, "declared file does not exist"
        )
    for parent in (candidate, *candidate.parents):
        if parent == resolved_root.parent:
            break
        if _is_link_or_reparse(parent):
            raise EditorialBoundaryError(
                IssueCode.SYMLINK_FORBIDDEN,
                relative_path,
                "links and reparse points are forbidden in rule packs",
            )
        if parent == resolved_root:
            break
    resolved_candidate = candidate.resolve(strict=True)
    try:
        resolved_candidate.relative_to(resolved_root)
    except ValueError as exc:
        raise EditorialBoundaryError(
            IssueCode.PATH_TRAVERSAL,
            relative_path,
            "declared file resolves outside the rule pack root",
        ) from exc
    if not resolved_candidate.is_file():
        raise EditorialBoundaryError(
            IssueCode.PATH_INVALID, relative_path, "declared document is not a file"
        )
    limit = max_bytes if max_bytes is not None else limits.rule_bytes
    with resolved_candidate.open("rb") as source:
        content = source.read(limit + 1)
    if len(content) > limit:
        raise EditorialBoundaryError(
            IssueCode.FILE_TOO_LARGE, relative_path, "editorial document exceeds its size limit"
        )
    return LoadedEditorialDocument(
        source_file=relative_path,
        content=content,
        source_sha256=hashlib.sha256(content).hexdigest(),
    )


def parse_editorial_yaml(
    content: bytes,
    *,
    source_file: str,
    limits: LoaderLimits = DEFAULT_LIMITS,
) -> dict[str, Any]:
    if content.startswith(b"\xef\xbb\xbf"):
        raise EditorialBoundaryError(
            IssueCode.UTF8_BOM_FORBIDDEN, source_file, "UTF-8 BOM is forbidden"
        )
    try:
        text = content.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise EditorialBoundaryError(
            IssueCode.UTF8_INVALID, source_file, "document is not valid UTF-8"
        ) from exc

    try:
        _scan_yaml_tokens(text, source_file, limits)
        document_count = sum(
            isinstance(event, DocumentStartEvent)
            for event in yaml.parse(text, Loader=RestrictedSafeLoader)
        )
        if document_count != 1:
            raise EditorialBoundaryError(
                IssueCode.YAML_MULTIPLE_DOCUMENTS,
                source_file,
                "editorial YAML must contain exactly one document",
            )
        parsed = yaml.load(text, Loader=RestrictedSafeLoader)
    except EditorialBoundaryError:
        raise
    except _DuplicateKeyError as exc:
        raise EditorialBoundaryError(
            IssueCode.YAML_DUPLICATE_KEY,
            source_file,
            "document contains a duplicate mapping key",
        ) from exc
    except yaml.YAMLError as exc:
        raise EditorialBoundaryError(
            IssueCode.YAML_MALFORMED, source_file, "document is not valid editorial YAML"
        ) from exc
    if not isinstance(parsed, dict):
        raise EditorialBoundaryError(
            IssueCode.YAML_MALFORMED,
            source_file,
            "editorial YAML root must be a mapping",
        )
    return parsed


def _scan_yaml_tokens(text: str, source_file: str, limits: LoaderLimits) -> None:
    depth = 0
    nodes = 0
    start_types = (
        BlockMappingStartToken,
        BlockSequenceStartToken,
        FlowMappingStartToken,
        FlowSequenceStartToken,
    )
    end_types = (BlockEndToken, FlowMappingEndToken, FlowSequenceEndToken)
    expecting_mapping_key = False
    try:
        for token in yaml.scan(text, Loader=RestrictedSafeLoader):
            if isinstance(token, TagToken):
                raise EditorialBoundaryError(
                    IssueCode.YAML_TAG_FORBIDDEN,
                    source_file,
                    "explicit YAML tags are forbidden",
                )
            if isinstance(token, AnchorToken):
                raise EditorialBoundaryError(
                    IssueCode.YAML_ANCHOR_FORBIDDEN,
                    source_file,
                    "YAML anchors are forbidden",
                )
            if isinstance(token, AliasToken):
                raise EditorialBoundaryError(
                    IssueCode.YAML_ALIAS_FORBIDDEN,
                    source_file,
                    "YAML aliases are forbidden",
                )
            if isinstance(token, KeyToken):
                expecting_mapping_key = True
            if (
                isinstance(token, ScalarToken)
                and expecting_mapping_key
                and token.value == "<<"
                and token.style is None
            ):
                raise EditorialBoundaryError(
                    IssueCode.YAML_MERGE_KEY_FORBIDDEN,
                    source_file,
                    "YAML merge keys are forbidden",
                )
            if isinstance(token, ScalarToken):
                expecting_mapping_key = False
            if isinstance(token, start_types):
                depth += 1
                nodes += 1
                if depth > limits.max_yaml_depth:
                    raise EditorialBoundaryError(
                        IssueCode.YAML_DEPTH_EXCEEDED,
                        source_file,
                        "YAML nesting exceeds the depth limit",
                    )
            elif isinstance(token, end_types):
                depth = max(0, depth - 1)
            elif isinstance(token, ScalarToken):
                nodes += 1
            if nodes > limits.max_yaml_nodes:
                raise EditorialBoundaryError(
                    IssueCode.YAML_NODE_COUNT_EXCEEDED,
                    source_file,
                    "YAML document exceeds the node limit",
                )
    except EditorialBoundaryError:
        raise
    except yaml.YAMLError as exc:
        raise EditorialBoundaryError(
            IssueCode.YAML_MALFORMED, source_file, "document is not valid editorial YAML"
        ) from exc


def _is_link_or_reparse(path: Path) -> bool:
    metadata = path.lstat()
    if stat.S_ISLNK(metadata.st_mode):
        return True
    attributes = getattr(metadata, "st_file_attributes", 0)
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return bool(attributes & reparse_flag)


def _validate_rule_pack_root(path: Path) -> Path:
    root = path.absolute()
    if not os.path.lexists(root):
        raise EditorialBoundaryError(
            IssueCode.ROOT_NOT_FOUND, "manifest.yaml", "rule pack root does not exist"
        )
    if _is_link_or_reparse(root):
        raise EditorialBoundaryError(
            IssueCode.ROOT_UNSAFE,
            "manifest.yaml",
            "rule pack root cannot be a link or reparse point",
        )
    if not root.is_dir():
        raise EditorialBoundaryError(
            IssueCode.ROOT_NOT_DIRECTORY,
            "manifest.yaml",
            "rule pack root is not a directory",
        )
    return root.resolve(strict=True)


def _safe_relative_label(value: str) -> str:
    segments = value.split("/")
    if (
        value
        and value.isascii()
        and "\x00" not in value
        and "\\" not in value
        and "%" not in value
        and all(segment not in {"", ".", ".."} for segment in segments)
        and not Path(value).is_absolute()
    ):
        return value.replace("\\", "/")
    return "manifest.yaml"
