"""Check backend dependency direction without importing or starting the application."""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "admin" / "backend"

# Each layer may import itself and the explicitly listed lower-level modules.
DEPENDENCIES = {
    "domain": {"domain"},
    "security": {"security"},
    "config": {"config", "security"},
    "database": {"database", "domain", "config"},
    "event": {"event", "config"},
    "adapter": {"adapter", "domain", "config", "security"},
    "manager": {"manager", "adapter", "database", "domain", "event", "config", "security"},
    "service": {"service", "manager", "adapter", "database", "domain", "event", "config", "security"},
    "plugin": {"plugin", "domain", "config", "security"},
    "api": {"api", "service", "domain", "security", "config"},
    "websocket": {"websocket", "domain", "event", "security", "config"},
}
COMPOSITION_MODULES = {"main.py", "bootstrap.py"}


def imported_modules(tree: ast.AST, module: str, *, package: bool = False):
    """Resolve absolute and relative imports, including local function imports."""
    base = module.split(".") if package else module.split(".")[:-1]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                prefix = base[:len(base) - node.level + 1]
                target = ".".join(prefix + ([node.module] if node.module else []))
            else:
                target = node.module or ""
            yield node.lineno, target
            # Covers `from backend import main` and `from . import routes`.
            for alias in node.names:
                yield node.lineno, f"{target}.{alias.name}"


def check_backend(directory: Path = BACKEND) -> list[str]:
    errors = []
    for path in sorted(directory.rglob("*.py")):
        relative = path.relative_to(directory)
        if relative.parts[0] == "runtime_compat" or relative.as_posix() in COMPOSITION_MODULES:
            continue
        layer = relative.parts[0] if len(relative.parts) > 1 else path.stem
        if path.name == "__init__.py" and len(relative.parts) == 1:
            continue
        if layer not in DEPENDENCIES:
            errors.append(f"{relative}: 新模块必须在架构规则中声明所属层")
            continue
        parts = list(relative.with_suffix("").parts)
        if parts[-1] == "__init__":
            parts.pop()
        module = ".".join(["backend", *parts])
        tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
        for line, target in imported_modules(tree, module, package=path.name == "__init__.py"):
            if not target.startswith("backend."):
                continue
            target_layer = target.split(".")[1]
            if target_layer not in DEPENDENCIES[layer]:
                errors.append(f"{relative}:{line}: {layer} 不允许依赖 {target}；允许：{', '.join(sorted(DEPENDENCIES[layer]))}")
        if relative.as_posix() == "api/routes.py":
            if any(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) for node in tree.body):
                errors.append("api/routes.py: 路由聚合文件不能定义端点或请求模型，请放入功能模块")
    return list(dict.fromkeys(errors))


def main() -> int:
    errors = check_backend()
    for error in errors:
        print(error)
    if not errors:
        print("Architecture OK: backend dependency boundaries are valid.")
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
