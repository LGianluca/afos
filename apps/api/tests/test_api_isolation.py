from __future__ import annotations

import ast
import importlib.util
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1] / "app"


def _python_files(*parts: str) -> tuple[Path, ...]:
    root = APP.joinpath(*parts)
    return tuple(sorted(root.rglob("*.py")))


def _package_for(path: Path) -> str:
    relative = path.relative_to(APP)
    package_parts = ("app", *relative.parent.parts)
    if path.name == "__init__.py":
        return ".".join(package_parts)
    return ".".join(package_parts)


def _resolve_from(module: str | None, level: int, package: str) -> str:
    if level == 0:
        return module or ""
    return importlib.util.resolve_name(f"{'.' * level}{module or ''}", package)


def _imports_from_source(source: str, package: str, filename: str = "<source>") -> set[str]:
    tree = ast.parse(source, filename=filename)
    result: set[str] = set()
    importlib_aliases = {"importlib"}
    import_module_aliases: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                result.add(alias.name)
                if alias.name == "importlib":
                    importlib_aliases.add(alias.asname or alias.name)
        elif isinstance(node, ast.ImportFrom):
            base = _resolve_from(node.module, node.level, package)
            if base:
                result.add(base)
            for alias in node.names:
                if alias.name != "*":
                    result.add(f"{base}.{alias.name}" if base else alias.name)
                if base == "importlib" and alias.name == "import_module":
                    import_module_aliases.add(alias.asname or alias.name)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        target = node.args[0]
        if not isinstance(target, ast.Constant) or not isinstance(target.value, str):
            continue
        function = node.func
        is_import_module = (
            isinstance(function, ast.Attribute)
            and function.attr == "import_module"
            and isinstance(function.value, ast.Name)
            and function.value.id in importlib_aliases
        ) or (isinstance(function, ast.Name) and function.id in import_module_aliases)
        is_builtin_import = isinstance(function, ast.Name) and function.id == "__import__"
        if is_import_module or is_builtin_import:
            destination = target.value
            if destination.startswith("."):
                destination = importlib.util.resolve_name(destination, package)
            result.add(destination)
    return result


def _imports(path: Path) -> set[str]:
    return _imports_from_source(
        path.read_text(encoding="utf-8"), _package_for(path), filename=str(path)
    )


def _forbidden_imports(source: str, package: str, forbidden: str) -> set[str]:
    return {name for name in _imports_from_source(source, package) if name.startswith(forbidden)}


@pytest.mark.parametrize(
    ("version", "other"),
    [("v1", "v2"), ("v2", "v1")],
)
@pytest.mark.parametrize(
    "template",
    [
        "import app.api.{other}.schema",
        "import app.api.{other}.schema as schema",
        "from app.api.{other} import schema",
        "from app.api import {other}",
        "from ..{other} import schema",
        "import importlib\nimportlib.import_module('app.api.{other}.schema')",
        "import importlib as loader\nloader.import_module('app.api.{other}.schema')",
        "from importlib import import_module as load\nload('app.api.{other}.schema')",
        "__import__('app.api.{other}.schema')",
    ],
)
def test_analyzer_detects_cross_version_imports(version: str, other: str, template: str) -> None:
    source = template.format(other=other)
    forbidden = f"app.api.{other}"
    assert _forbidden_imports(source, f"app.api.{version}", forbidden)


@pytest.mark.parametrize(
    ("version", "other"),
    [("v1", "v2"), ("v2", "v1")],
)
@pytest.mark.parametrize(
    "source",
    [
        "from app.api.lib import errors",
        "from app.services import pre_eligibility",
        "import json",
        "value = 'app.api.{other}.schema'",
        "item: 'app.api.{other}.schema'  # app.api.{other}",
        "from . import schema",
    ],
)
def test_analyzer_allows_legitimate_imports_and_plain_text(
    version: str, other: str, source: str
) -> None:
    forbidden = f"app.api.{other}"
    assert not _forbidden_imports(source.format(other=other), f"app.api.{version}", forbidden)


def test_api_versions_never_import_each_other() -> None:
    for version, forbidden in (("v1", "app.api.v2"), ("v2", "app.api.v1")):
        for path in _python_files("api", version):
            assert not any(name.startswith(forbidden) for name in _imports(path)), path


def test_domain_and_service_layers_do_not_import_http_or_orm_layers() -> None:
    files = (
        *_python_files("services"),
        *_python_files("models"),
        *_python_files("rules"),
        *_python_files("rule_packs"),
    )
    for path in files:
        imports = _imports(path)
        assert not any(
            name.startswith(("fastapi", "starlette", "sqlalchemy", "psycopg", "app.db"))
            for name in imports
        ), path
        assert not any(name.startswith("app.api.v1") for name in imports), path
        assert not any(name.startswith("app.api.v2") for name in imports), path


def test_infrastructure_and_persistence_do_not_import_http_schemas() -> None:
    for path in (
        *_python_files("adapters"),
        *_python_files("db"),
        *_python_files("persistence"),
    ):
        assert not any(name.startswith("app.api") for name in _imports(path)), path
    for path in _python_files("persistence"):
        assert not any(
            name.startswith("app.adapters") or name.startswith("app.db") for name in _imports(path)
        ), path


def test_service_layer_has_no_http_version_paths_or_app_initialization() -> None:
    for path in _python_files("services"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        strings = {
            node.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
        }
        assert not any(value.startswith(("/v1", "/v2")) for value in strings), path
        assert not any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in {"FastAPI", "create_app", "create_engine"}
            for node in ast.walk(tree)
        ), path


def test_version_modules_do_not_import_the_composition_root() -> None:
    for version in ("v1", "v2"):
        for path in _python_files("api", version):
            imports = _imports(path)
            assert "app.main" not in imports


def test_tenancy_boundary_direction_is_enforced() -> None:
    service = APP / "services" / "tenancy.py"
    service_imports = _imports(service)
    assert not any(
        name.startswith(("fastapi", "starlette", "sqlalchemy", "psycopg", "app.db", "app.api"))
        for name in service_imports
    )

    router = APP / "api" / "v1" / "routers" / "tenancy.py"
    router_imports = _imports(router)
    assert not any(name.startswith(("sqlalchemy", "psycopg", "app.db")) for name in router_imports)

    adapter = APP / "db" / "tenancy.py"
    assert not any(
        name.startswith(("fastapi", "starlette", "app.api")) for name in _imports(adapter)
    )


def test_project_boundary_direction_is_enforced() -> None:
    service = APP / "services" / "projects.py"
    service_imports = _imports(service)
    assert not any(
        name.startswith(("fastapi", "starlette", "sqlalchemy", "psycopg", "app.db", "app.api"))
        for name in service_imports
    )

    router = APP / "api" / "v1" / "routers" / "projects.py"
    assert not any(
        name.startswith(("sqlalchemy", "psycopg", "app.db")) for name in _imports(router)
    )

    adapter = APP / "db" / "projects.py"
    assert adapter.exists()
    assert not any(
        name.startswith(("fastapi", "starlette", "app.api")) for name in _imports(adapter)
    )

    assert (APP / "db" / "models" / "projects.py").exists()
    assert any("0005" in path.name for path in (APP.parents[0] / "alembic").rglob("*.py"))

    tree = ast.parse(service.read_text(encoding="utf-8"), filename=str(service))
    assert not any(
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "os"
        and node.attr in {"environ", "getenv"}
        for node in ast.walk(tree)
    )


def test_deterministic_modules_never_import_tenancy_orm() -> None:
    files = (
        *_python_files("models"),
        *_python_files("rules"),
        *_python_files("rule_packs"),
        *_python_files("services", "workflows"),
    )
    for path in files:
        assert not any(name.startswith("app.db.models.tenancy") for name in _imports(path)), path
        assert not any(name.startswith("app.services.projects") for name in _imports(path)), path


@pytest.mark.parametrize(
    "module",
    [
        "app.application",
        "app.workflows",
        "app.api.shared",
        "app.api.composition",
        "app.schemas.system",
        "app.models.test",
        "app.api.v1.auth",
        "app.api.v1.pre_eligibility",
        "app.api.v1.projects",
        "app.api.v1.tenancy",
        "app.api.v1.schemass",
        "app.api.v2.pre_eligibility",
        "app.api.v2.schemass",
    ],
)
def test_obsolete_import_paths_fail(module: str) -> None:
    try:
        specification = importlib.util.find_spec(module)
    except ModuleNotFoundError:
        specification = None
    assert specification is None


@pytest.mark.parametrize(
    "module",
    [
        "app.main",
        "app.services.authentication",
        "app.services.workflows.pre_eligibility",
        "app.api.lib.runtime_state",
        "app.api.routers.system",
        "app.api.schemas.system",
        "app.api.v1.dependencies",
        "app.api.v1.routers.pre_eligibility",
        "app.api.v1.schemas.pre_eligibility",
        "app.api.v1.errors.pre_eligibility",
        "app.api.v2.routers.pre_eligibility",
        "app.api.v2.schemas.pre_eligibility",
        "app.api.v2.errors.pre_eligibility",
        "app.models.rule_pack_test",
        "app.cli.governed_v2_operational_smoke",
    ],
)
def test_normalized_import_paths_resolve(module: str) -> None:
    assert importlib.util.find_spec(module) is not None


def test_obsolete_packages_are_absent() -> None:
    for relative in (
        "application",
        "workflows",
        "api/shared",
        "api/composition.py",
        "api/v1/schemas",
        "schemas",
        "models/test.py",
    ):
        assert not (APP / relative).exists()


def test_version_package_roots_contain_only_approved_modules() -> None:
    for version in ("v1", "v2"):
        root = APP / "api" / version
        direct_files = {path.name for path in root.iterdir() if path.is_file()}
        assert direct_files == {"__init__.py", "dependencies.py", "policy.py"}
        assert {
            path.name for path in root.iterdir() if path.is_dir() and path.name != "__pycache__"
        } == {
            "errors",
            "routers",
            "schema",
        }


def test_http_modules_live_only_in_owned_subpackages() -> None:
    for version in ("v1", "v2"):
        root = APP / "api" / version
        assert all(path.parent.name == "routers" for path in (root / "routers").glob("*.py"))
        assert all(path.parent.name == "schema" for path in (root / "schema").glob("*.py"))
        assert all(path.parent.name == "errors" for path in (root / "errors").glob("*.py"))


def test_main_is_the_only_composition_root_and_db_runtime_keeps_lifecycle() -> None:
    composition_calls: list[Path] = []
    for path in _python_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        if any(
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name in {"create_app", "create_configured_app"}
            for node in ast.walk(tree)
        ):
            composition_calls.append(path)
    assert composition_calls == [APP / "main.py"]
    assert not any(name.startswith("sqlalchemy") for name in _imports(APP / "main.py"))
    runtime = APP / "db" / "runtime.py"
    runtime_source = runtime.read_text(encoding="utf-8")
    assert "class DatabaseRuntime" in runtime_source
    assert "def initialize(" in runtime_source
    assert "def is_ready(" in runtime_source
    assert "def dispose(" in runtime_source


def test_import_time_code_creates_no_engine_or_runtime_singleton() -> None:
    for path in _python_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in tree.body:
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
                function = node.value.func
                name = function.id if isinstance(function, ast.Name) else ""
                assert name not in {
                    "DatabaseRuntime",
                    "create_engine",
                    "create_engine_from_url",
                }, path
