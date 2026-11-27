from __future__ import annotations

import runpy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CHECKER = runpy.run_path(str(ROOT / "scripts" / "check_architecture.py"))


def test_backend_dependency_rules():
    assert CHECKER["check_backend"]() == []


@pytest.mark.parametrize("source", [
    "from backend.service.bot_service import BotService",
    "from ..service.bot_service import BotService",
    "def hidden():\n    import backend.api.routes",
    "from backend import main",
])
def test_domain_rejects_upper_layer_imports(tmp_path, source):
    domain = tmp_path / "domain"
    domain.mkdir()
    (domain / "models.py").write_text(source, encoding="utf-8")
    assert CHECKER["check_backend"](tmp_path)


def test_service_cannot_import_http_layer(tmp_path):
    service = tmp_path / "service"
    service.mkdir()
    (service / "example.py").write_text("from backend.api import contracts", encoding="utf-8")
    assert CHECKER["check_backend"](tmp_path)


def test_domain_allows_standard_library_and_own_types(tmp_path):
    domain = tmp_path / "domain"
    domain.mkdir()
    (domain / "models.py").write_text("from dataclasses import dataclass\nfrom .errors import DomainError", encoding="utf-8")
    assert CHECKER["check_backend"](tmp_path) == []
