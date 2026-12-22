from __future__ import annotations

import ast
from pathlib import Path


MODULE_DIR = Path(__file__).resolve().parents[1]


def _is_forbidden_app_import(path: str) -> bool:
    if path == "app.core" or path.startswith("app.core."):
        return True
    if path.startswith("app.modules."):
        module_name = path[len("app.modules."):].split(".", 1)[0]
        return module_name != "consanguinity"
    return False


def _forbidden_imports(path: Path) -> list[str]:
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(path))
    violations: list[str] = []

    for node in ast.walk(tree):
        candidates: list[str] = []
        if isinstance(node, ast.Import):
            candidates = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            if node.module:
                candidates.append(node.module)
                for alias in node.names:
                    if alias.name != "*":
                        candidates.append(f"{node.module}.{alias.name}")

        for candidate in candidates:
            if _is_forbidden_app_import(candidate):
                violations.append(
                    f"{path.relative_to(MODULE_DIR)}:{node.lineno}: {candidate}"
                )

    return violations


def test_module_has_no_imports_from_other_app_modules_or_app_core() -> None:
    violations: list[str] = []
    module_files = sorted(MODULE_DIR.rglob("*.py"))
    assert module_files

    for path in module_files:
        violations.extend(_forbidden_imports(path))

    assert violations == []
