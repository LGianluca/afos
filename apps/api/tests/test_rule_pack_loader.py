from __future__ import annotations

from pathlib import Path

import pytest
from rule_pack_builders import write_pack

from afos_api.rule_packs import (
    EditorialBoundaryError,
    IssueCode,
    LoaderLimits,
    inspect_rule_pack_root,
    load_editorial_document,
    parse_editorial_yaml,
    validate_draft_rule_pack,
)
from afos_api.rule_packs.loader import validate_relative_path


def parse(content: bytes):
    return parse_editorial_yaml(content, source_file="manifest.yaml")


def test_inspects_valid_draft_pack_root(tmp_path: Path) -> None:
    root = write_pack(tmp_path / "pack")
    inventory = inspect_rule_pack_root(root)
    assert inventory.files == ("manifest.yaml", "rules/RULE-001.yaml")


def test_rejects_pack_root_symlink(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = write_pack(tmp_path / "pack")
    monkeypatch.setattr(
        "afos_api.rule_packs.loader._is_link_or_reparse", lambda path: path == root.absolute()
    )
    with pytest.raises(EditorialBoundaryError) as raised:
        inspect_rule_pack_root(root)
    assert raised.value.code is IssueCode.ROOT_UNSAFE


def test_rejects_malformed_yaml() -> None:
    with pytest.raises(EditorialBoundaryError) as raised:
        parse(b"key: [unterminated")
    assert raised.value.code is IssueCode.YAML_MALFORMED


def test_rejects_multiple_yaml_documents() -> None:
    with pytest.raises(EditorialBoundaryError) as raised:
        parse(b"---\na: 1\n---\nb: 2\n")
    assert raised.value.code is IssueCode.YAML_MULTIPLE_DOCUMENTS


def test_rejects_explicit_yaml_tag() -> None:
    with pytest.raises(EditorialBoundaryError) as raised:
        parse(b"value: !custom x\n")
    assert raised.value.code is IssueCode.YAML_TAG_FORBIDDEN


def test_rejects_python_constructor_tag() -> None:
    with pytest.raises(EditorialBoundaryError) as raised:
        parse(b"value: !!python/object:builtins.object {}\n")
    assert raised.value.code is IssueCode.YAML_TAG_FORBIDDEN


def test_rejects_yaml_anchor() -> None:
    with pytest.raises(EditorialBoundaryError) as raised:
        parse(b"value: &shared x\n")
    assert raised.value.code is IssueCode.YAML_ANCHOR_FORBIDDEN


def test_rejects_yaml_alias() -> None:
    with pytest.raises(EditorialBoundaryError) as raised:
        parse(b"value: *shared\n")
    assert raised.value.code is IssueCode.YAML_ALIAS_FORBIDDEN


def test_rejects_yaml_merge_key() -> None:
    with pytest.raises(EditorialBoundaryError) as raised:
        parse(b"<<: value\n")
    assert raised.value.code is IssueCode.YAML_MERGE_KEY_FORBIDDEN


def test_accepts_quoted_merge_key_as_literal_string() -> None:
    assert parse(b"'<<': legitimate\n") == {"<<": "legitimate"}


def test_accepts_quoted_merge_token_as_value() -> None:
    assert parse(b"message: '<<'\n") == {"message": "<<"}


def test_accepts_text_containing_merge_token() -> None:
    assert parse(b"message: 'prefix << suffix'\n") == {"message": "prefix << suffix"}


def test_rejects_duplicate_mapping_key() -> None:
    with pytest.raises(EditorialBoundaryError) as raised:
        parse(b"outer:\n  key: first\n  key: second\n")
    assert raised.value.code is IssueCode.YAML_DUPLICATE_KEY


def test_rejects_invalid_utf8() -> None:
    with pytest.raises(EditorialBoundaryError) as raised:
        parse(b"title: \xff\n")
    assert raised.value.code is IssueCode.UTF8_INVALID


def test_rejects_utf8_bom() -> None:
    with pytest.raises(EditorialBoundaryError) as raised:
        parse(b"\xef\xbb\xbftitle: value\n")
    assert raised.value.code is IssueCode.UTF8_BOM_FORBIDDEN


def test_rejects_manifest_over_size_limit(tmp_path: Path) -> None:
    root = write_pack(tmp_path / "pack")
    with pytest.raises(EditorialBoundaryError) as raised:
        load_editorial_document(root, "manifest.yaml", max_bytes=8)
    assert raised.value.code is IssueCode.FILE_TOO_LARGE


def test_load_editorial_document_rejects_root_symlink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = write_pack(tmp_path / "pack")
    monkeypatch.setattr(
        "afos_api.rule_packs.loader._is_link_or_reparse", lambda path: path == root.absolute()
    )
    with pytest.raises(EditorialBoundaryError) as raised:
        load_editorial_document(root, "manifest.yaml")
    assert raised.value.code is IssueCode.ROOT_UNSAFE


def test_load_editorial_document_rejects_missing_root(tmp_path: Path) -> None:
    with pytest.raises(EditorialBoundaryError) as raised:
        load_editorial_document(tmp_path / "missing", "manifest.yaml")
    assert raised.value.code is IssueCode.ROOT_NOT_FOUND


def test_load_editorial_document_rejects_non_directory_root(tmp_path: Path) -> None:
    root_file = tmp_path / "root-file"
    root_file.write_text("not a directory", encoding="utf-8")
    with pytest.raises(EditorialBoundaryError) as raised:
        load_editorial_document(root_file, "manifest.yaml")
    assert raised.value.code is IssueCode.ROOT_NOT_DIRECTORY


def test_load_editorial_document_loads_regular_root(tmp_path: Path) -> None:
    root = write_pack(tmp_path / "pack")
    loaded = load_editorial_document(root, "manifest.yaml")
    assert loaded.source_file == "manifest.yaml"
    assert loaded.content


def test_rejects_pack_over_total_size_limit(tmp_path: Path) -> None:
    root = write_pack(tmp_path / "pack")
    with pytest.raises(EditorialBoundaryError) as raised:
        inspect_rule_pack_root(root, LoaderLimits(pack_bytes=8))
    assert raised.value.code is IssueCode.PACK_TOO_LARGE


def test_rejects_excessive_yaml_depth() -> None:
    limits = LoaderLimits(max_yaml_depth=2)
    with pytest.raises(EditorialBoundaryError) as raised:
        parse_editorial_yaml(b"a: [[[value]]]\n", source_file="manifest.yaml", limits=limits)
    assert raised.value.code is IssueCode.YAML_DEPTH_EXCEEDED


def test_rejects_excessive_yaml_node_count() -> None:
    limits = LoaderLimits(max_yaml_nodes=2)
    with pytest.raises(EditorialBoundaryError) as raised:
        parse_editorial_yaml(b"a: one\nb: two\n", source_file="manifest.yaml", limits=limits)
    assert raised.value.code is IssueCode.YAML_NODE_COUNT_EXCEEDED


def test_rejects_too_many_inventory_files(tmp_path: Path) -> None:
    root = write_pack(tmp_path / "pack")
    with pytest.raises(EditorialBoundaryError) as raised:
        inspect_rule_pack_root(root, LoaderLimits(max_files=1))
    assert raised.value.code is IssueCode.FILE_COUNT_EXCEEDED


def test_rejects_relative_path_traversal() -> None:
    with pytest.raises(EditorialBoundaryError) as raised:
        validate_relative_path("rules/../outside.yaml")
    assert raised.value.code is IssueCode.PATH_TRAVERSAL


def test_rejects_absolute_drive_or_backslash_path() -> None:
    for path in ("/absolute.yaml", "C:/drive.yaml", "rules\\bad.yaml"):
        with pytest.raises(EditorialBoundaryError) as raised:
            validate_relative_path(path)
        assert raised.value.code is IssueCode.PATH_INVALID


def test_rejects_forbidden_file_extension(tmp_path: Path) -> None:
    root = write_pack(tmp_path / "pack")
    (root / "rules" / "bad.json").write_text("{}", encoding="utf-8")
    with pytest.raises(EditorialBoundaryError) as raised:
        load_editorial_document(root, "rules/bad.json")
    assert raised.value.code is IssueCode.FILE_EXTENSION_FORBIDDEN
    assert IssueCode.FILE_EXTENSION_FORBIDDEN in {
        issue.issue_code for issue in validate_draft_rule_pack(root).report.issues
    }


def test_rejects_ambiguous_unicode_or_percent_path() -> None:
    for path in ("rules/rulè.yaml", "rules/%2e%2e.yaml"):
        with pytest.raises(EditorialBoundaryError) as raised:
            validate_relative_path(path)
        assert raised.value.code is IssueCode.PATH_INVALID


def test_timestamp_scalar_is_not_implicitly_constructed() -> None:
    parsed = parse(b"date: 2026-07-31\n")
    assert parsed["date"] == "2026-07-31"
