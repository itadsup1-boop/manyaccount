"""AST-based Architecture Boundary Guard Tests.

Enforces clean one-way Modular Monolith + Ports & Adapters dependency rules:
- ``shared.contracts``  -> stdlib ONLY
- ``shared.infra``   -> stdlib ONLY
- ``shared.ports``      -> stdlib + ``shared.contracts`` ONLY
- ``shared.core``       -> NEVER imports ``apps``, ``adsup_central_hub``, or ``shared.adapters``
- ``shared.application``-> NEVER imports ``apps`` or ``adsup_central_hub``
"""

from __future__ import annotations

import ast
import subprocess
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SHARED_ROOT = PROJECT_ROOT / "shared"

# Wave 1 complete: ZERO legacy shared/core -> apps inversions remain!
LEGACY_CORE_TO_APPS_ALLOWLIST: frozenset[str] = frozenset()


def _iter_imported_modules(py_file: Path) -> list[tuple[int, str]]:
    source = py_file.read_text(encoding="utf-8", errors="ignore")
    tree = ast.parse(source, filename=str(py_file))
    imports: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append((node.lineno, node.module))
    return imports


def _scan_violations(
    directory: Path,
    forbidden_prefixes: tuple[str, ...],
    *,
    allowlist: frozenset[str] = frozenset(),
) -> list[str]:
    if not directory.is_dir():
        return []
    violations: list[str] = []
    for py_file in sorted(directory.rglob("*.py")):
        rel = py_file.relative_to(PROJECT_ROOT).as_posix()
        if rel in allowlist:
            continue
        for lineno, mod in _iter_imported_modules(py_file):
            if any(mod == prefix or mod.startswith(prefix + ".") for prefix in forbidden_prefixes):
                violations.append(f"{rel}:{lineno} imports forbidden module {mod!r}")
    return violations


class TestArchitectureBoundaries(unittest.TestCase):
    def test_contracts_layer_has_zero_internal_dependencies(self) -> None:
        violations = _scan_violations(
            SHARED_ROOT / "contracts",
            (
                "shared.core",
                "shared.ports",
                "shared.adapters",
                "shared.application",
                "shared.infra",
                "shared.services",
                "shared.modules",
                "shared.database",
                "apps",
                "adsup_central_hub",
            ),
        )
        self.assertEqual(violations, [], "\n".join(violations))

    def test_infra_layer_has_zero_domain_or_app_dependencies(self) -> None:
        violations = _scan_violations(
            SHARED_ROOT / "infra",
            (
                "shared.core",
                "shared.ports",
                "shared.adapters",
                "shared.application",
                "shared.services",
                "shared.modules",
                "shared.database",
                "apps",
                "adsup_central_hub",
            ),
        )
        self.assertEqual(violations, [], "\n".join(violations))

    def test_ports_layer_only_depends_on_contracts(self) -> None:
        violations = _scan_violations(
            SHARED_ROOT / "ports",
            (
                "shared.core",
                "shared.adapters",
                "shared.application",
                "shared.services",
                "shared.modules",
                "shared.database",
                "apps",
                "adsup_central_hub",
            ),
        )
        self.assertEqual(violations, [], "\n".join(violations))

    def test_core_layer_never_imports_hub_or_adapters(self) -> None:
        violations = _scan_violations(
            SHARED_ROOT / "core",
            ("adsup_central_hub", "shared.adapters"),
        )
        self.assertEqual(violations, [], "\n".join(violations))

    def test_core_layer_has_no_new_app_inversions(self) -> None:
        violations = _scan_violations(
            SHARED_ROOT / "core",
            ("apps",),
            allowlist=LEGACY_CORE_TO_APPS_ALLOWLIST,
        )
        self.assertEqual(violations, [], "\n".join(violations))

    def test_application_layer_never_imports_apps_or_hub(self) -> None:
        violations = _scan_violations(
            SHARED_ROOT / "application",
            ("apps", "adsup_central_hub"),
        )
        self.assertEqual(violations, [], "\n".join(violations))

    def test_apps_layer_never_imports_hub(self) -> None:
        violations = _scan_violations(
            PROJECT_ROOT / "apps",
            ("adsup_central_hub",),
        )
        self.assertEqual(violations, [], "\n".join(violations))

    def test_no_top_level_package_shadows_python_stdlib(self) -> None:
        """Prevent directories under sys.path roots (e.g. shared/) from shadowing stdlib modules."""
        stdlib_names = set(sys.stdlib_module_names)
        shadows: list[str] = []
        for root in (
            PROJECT_ROOT,
            SHARED_ROOT,
            PROJECT_ROOT / "apps",
            PROJECT_ROOT / "adsup_central_hub" / "backend",
        ):
            if not root.is_dir():
                continue
            for entry in sorted(root.iterdir()):
                if entry.name.startswith(".") or entry.name == "__pycache__":
                    continue
                mod_name = entry.stem if entry.is_file() and entry.suffix == ".py" else entry.name
                if (entry.is_dir() or entry.suffix == ".py") and mod_name in stdlib_names:
                    rel = entry.relative_to(PROJECT_ROOT).as_posix()
                    shadows.append(f"{rel} shadows Python stdlib module {mod_name!r}")
        self.assertEqual(shadows, [], "\n".join(shadows))

    def test_worker_cli_boots_without_stdlib_shadowing(self) -> None:
        """Simulate scheduler launching shared/core/worker.py directly (adds shared/ to sys.path)."""
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "import os, sys; "
                    f"sys.path.insert(0, {str(SHARED_ROOT)!r}); "
                    f"sys.path.insert(0, {str(PROJECT_ROOT)!r}); "
                    "import platform; assert hasattr(platform, 'python_implementation'); "
                    "import zstandard; import httpx; "
                    "import shared.core.worker as w; assert hasattr(w, 'run_worker_process')"
                ),
            ],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)


if __name__ == "__main__":
    unittest.main()
