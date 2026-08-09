from __future__ import annotations

import hashlib
import shutil
import tempfile
from pathlib import Path

REAL_PACK_ROOT = (
    Path(__file__).resolve().parents[3]
    / "rule-packs"
    / "it"
    / "piemonte"
    / "voucher-digitalizzazione-pmi-2026"
)
OLD_TEST_HASHES = (
    "355adb2f2ed6228a97d5c981c2505ff65737ee6b65c26a02a11af29ff059f400",
    "33fe15bf5e3d2221c1ec62c31f18f34de1dd7382449316ed6c1e0a00b5bab504",
    "c0105afa5cd300d2fb68d70419d01009c8fc5a6afc276c911c46edfe5db3f299",
    "b3e9fa9f9271a8da7df7ae4a893a9c9a2f9370c1ca29989506775dd343ca0245",
    "a12b73d1326a9f680df039c30b2229a10581d59a42bc8d1bf966a79cb4e46c1a",
    "112d7f632a936b16fed783e9193b23010dd6107337bac9ac5484fc05c4b405f9",
    "b4d39a0e75d270fbb71884a39ef6b59548a7a442a8d64d93ca78325115d97ac3",
    "c7260ca8ab12b90d91e789d9b50025d99b97b51756260d17d86c3fa9364f799f",
    "389e0f1c3c5eb45453e787bbed71d6df788cf26edfbed595b8664cb282ea9027",
    "a5590ae538e600f2ba74c3f93fcdb5b97baa4d2d95b60efc9894d5c5daa420a7",
    "74d6ed9ec0a21ac4c12e0bbb8ec64f9d8ff6c43ca6f98c19cdea0a2ba0c962a0",
    "15cc12ac56a19e98ff786dc21b0f3666146d90379b45d8477d224e9862b0e133",
)
NEW_TEST_HASHES = (
    "30d0fdb2fdcfa2b905c38e0e093b8600f3a662de0dab8d66566dbfbb390ae3ea",
    "4796f9447184b1f6d7fbab4801b773d8b5e3f83248db73bde19b99cfe10c963b",
    "7a1e65a940e38096133ac953a054d65bedf0ba8401c02e1d47e9f07e05ffdf39",
    "d12da0bc1d7a74562e73c3e38faa62cbc283c0b45ea2a992a4f34a6df12aee6b",
    "e3570b55b4caf6b1c5f250811f70cc723914d1729c925dc5ee3b0581468d1a1e",
    "48aa21952b09835bd8dbb6606587b44e02d0b29a5434c5fcaa6c42d44642fad0",
    "191b5287c688a9928a15b19db1699add37156ca131fd60c48c97f4eb30e5ae47",
    "cade1f77373466774b1ccaa945cbaaecffb215182656859a4fd72c5e92014cac",
    "8476236d4a17941d790e334815475c9ddf3003d45fb0d9c101c6e9b20ccea31c",
    "04a3b7b8bc19803097bb7681664894d109609cfca412b756aff17bf281b7aeab",
    "13c6713fad94c8ad5f9ee20b219d1959ad992da823f1f70007dbf59f92a45d16",
    "f53ffafea0c49a03970b16970886323a17ef785b8aed9083810f5a51b23cadc0",
)


def build_pre_application_pack() -> Path:
    parent = Path(tempfile.mkdtemp(prefix="afos-piemonte-pre-application-"))
    root = parent / "pack"
    shutil.copytree(REAL_PACK_ROOT, root)
    manifest_path = root / "manifest.yaml"
    manifest = manifest_path.read_bytes()
    manifest = _replace_once(manifest, b"pack_version: 0.2.1", b"pack_version: 0.2.0")
    for index, (old_hash, new_hash) in enumerate(
        zip(OLD_TEST_HASHES, NEW_TEST_HASHES, strict=True), start=1
    ):
        manifest = _replace_first(manifest, b"    status: APPROVED", b"    status: DRAFT")
        manifest = _replace_first(
            manifest,
            b"    reviewed_by: YEPA_RESEARCH_LLM_REVIEWER",
            b"    reviewed_by: null",
        )
        manifest = _replace_once(
            manifest,
            (
                "    decision_record_id: "
                f"IT.PIE.VDPMI2026.EDITORIAL-DECISION.002.SUBJ.{index:03d}"
            ).encode(),
            b"    decision_record_id: null",
        )
        manifest = _replace_once(manifest, new_hash.encode(), old_hash.encode())
        suite_path = root / "tests" / f"SUBJ-{index:03d}.yaml"
        suite_path.write_bytes(
            _replace_once(
                suite_path.read_bytes(),
                b"pack_version: 0.2.1",
                b"pack_version: 0.2.0",
            )
        )
    manifest_path.write_bytes(manifest)
    assert hashlib.sha256(manifest).hexdigest() == (
        "ab7712fbc0a8f5cfa25834c1dd3f23883f7f0d116792f321256e5e60dff8e103"
    )
    return root


def _replace_once(value: bytes, old: bytes, new: bytes) -> bytes:
    if value.count(old) != 1:
        raise AssertionError("historical fixture anchor is not unique")
    return value.replace(old, new, 1)


def _replace_first(value: bytes, old: bytes, new: bytes) -> bytes:
    if old not in value:
        raise AssertionError("historical fixture anchor is missing")
    return value.replace(old, new, 1)
