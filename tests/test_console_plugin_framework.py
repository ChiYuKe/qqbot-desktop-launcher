from __future__ import annotations

import json
import runpy
import shutil
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import backend.config as config
from backend.plugin import ConsolePluginRegistry


@pytest.fixture
def plugin_env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BUNDLED_PLUGINS_DIR", None)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "CONSOLE_PLUGIN_STATE_FILE", tmp_path / "data" / "states.json")
    monkeypatch.setattr(config, "CONSOLE_PLUGIN_SETTINGS_FILE", tmp_path / "data" / "settings.json")
    root = tmp_path / "plugins"
    root.mkdir()
    return root


def plugin(root, plugin_id="test-plugin", code=None, **fields):
    directory = root / plugin_id
    directory.mkdir()
    manifest = {"id": plugin_id, "name": plugin_id, "apiVersion": 1, **fields}
    if code is not None:
        manifest["backend"] = "backend.py"
        (directory / "backend.py").write_text(code, encoding="utf-8")
    (directory / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    return directory


BACKEND = '''
from fastapi import APIRouter
from dataclasses import dataclass
from .helper import MESSAGE
@dataclass
class Result:
    message: str
def setup(context):
    router = APIRouter()
    @router.get('/hello')
    def hello():
        return Result(MESSAGE)
    context.include_router(router)
    context.on_cleanup(lambda: context.host_state.closed.append(context.id))
'''


def test_repeated_enable_disable_cleans_routes_modules_and_resources(plugin_env):
    directory = plugin(plugin_env, code=BACKEND)
    (directory / "helper.py").write_text("MESSAGE = 'hello'", encoding="utf-8")
    registry = ConsolePluginRegistry(plugin_env)
    app = FastAPI()
    app.state.closed = []
    registry.load_backend(app)
    client = TestClient(app)
    count = len(app.routes)
    for _ in range(3):
        registry.set_enabled("test-plugin", True)
        registry.refresh()
        assert len(app.routes) == count
        assert client.get("/api/plugins/test-plugin/hello").json() == {"message": "hello"}
        registry.set_enabled("test-plugin", False)
        assert client.get("/api/plugins/test-plugin/hello").status_code == 404
        assert not any(name.startswith(registry._module_name("test-plugin")) for name in sys.modules)
        registry.set_enabled("test-plugin", True)
    registry.shutdown_all()
    assert app.state.closed == ["test-plugin"] * 4


def test_loading_failure_rolls_back_routes_and_resources(plugin_env):
    plugin(plugin_env, code='''
from fastapi import APIRouter
def setup(context):
    router = APIRouter()
    @router.get('/leaked')
    def leaked(): return {}
    context.include_router(router)
    context.on_cleanup(lambda: context.host_state.closed.append('closed'))
    raise RuntimeError('broken setup')
''')
    plugin(plugin_env, "healthy")
    registry = ConsolePluginRegistry(plugin_env)
    app = FastAPI()
    app.state.closed = []
    registry.load_backend(app)
    assert TestClient(app).get("/api/plugins/test-plugin/leaked").status_code == 404
    assert app.state.closed == ["closed"]
    assert "broken setup" in registry.errors["test-plugin"]
    registry.refresh()
    assert "broken setup" in registry.errors["test-plugin"]
    assert app.state.closed == ["closed"]
    assert "healthy" in registry.plugins


def test_legacy_register_routes_are_owned_and_removed(plugin_env):
    plugin(plugin_env, code='''
from fastapi import APIRouter
def register(app):
    router = APIRouter()
    @router.get('/api/plugins/legacy')
    def hello(): return {'legacy': True}
    app.include_router(router)
''')
    registry = ConsolePluginRegistry(plugin_env)
    app = FastAPI()
    registry.load_backend(app)
    assert TestClient(app).get("/api/plugins/legacy").status_code == 200
    registry.set_enabled("test-plugin", False)
    assert TestClient(app).get("/api/plugins/legacy").status_code == 404


def test_removed_plugin_is_shutdown_on_refresh(plugin_env):
    directory = plugin(plugin_env, code=BACKEND)
    (directory / "helper.py").write_text("MESSAGE = 'hello'", encoding="utf-8")
    registry = ConsolePluginRegistry(plugin_env)
    app = FastAPI()
    app.state.closed = []
    registry.load_backend(app)
    shutil.rmtree(directory)
    registry.refresh()
    assert app.state.closed == ["test-plugin"]
    assert TestClient(app).get("/api/plugins/test-plugin/hello").status_code == 404


@pytest.mark.parametrize("fields", [
    {"apiVersion": 2}, {"backend": "../outside.py"}, {"frontend": "missing.js"},
    {"id": "different"}, {"id": "CON"}, {"nav": {"key": "page:other", "label": "Other"}},
])
def test_discovery_rejects_invalid_manifest(plugin_env, fields):
    directory = plugin(plugin_env)
    path = directory / "plugin.json"
    path.write_text(json.dumps({"id": "test-plugin", "name": "Test", **fields}), encoding="utf-8")
    registry = ConsolePluginRegistry(plugin_env)
    assert not registry.plugins
    assert "test-plugin" in registry.errors


def test_import_names_do_not_collide(plugin_env):
    for plugin_id in ("test-plugin", "test_plugin"):
        directory = plugin(plugin_env, plugin_id, code=BACKEND)
        (directory / "helper.py").write_text(f"MESSAGE = {plugin_id!r}", encoding="utf-8")
    registry = ConsolePluginRegistry(plugin_env)
    app = FastAPI()
    app.state.closed = []
    registry.load_backend(app)
    for plugin_id in registry.plugins:
        assert TestClient(app).get(f"/api/plugins/{plugin_id}/hello").json() == {"message": plugin_id}
    registry.shutdown_all()


def test_plugin_routes_require_host_session(plugin_env, monkeypatch):
    from backend.main import create_app

    monkeypatch.setenv("QQ_CONSOLE_TOKEN", "test-plugin-session")
    directory = plugin(plugin_env, code=BACKEND)
    (directory / "helper.py").write_text("MESSAGE = 'hello'", encoding="utf-8")
    registry = ConsolePluginRegistry(plugin_env)
    app = create_app()
    app.state.closed = []
    registry.load_backend(app)
    client = TestClient(app)
    assert client.get("/api/plugins/test-plugin/hello").status_code == 401
    assert client.get("/api/plugins/test-plugin/hello", headers={"Authorization": "Bearer test-plugin-session"}).status_code == 200
    registry.shutdown_all()


def test_failed_persistence_does_not_change_effective_state(plugin_env, monkeypatch):
    directory = plugin(plugin_env, code=BACKEND)
    (directory / "helper.py").write_text("MESSAGE = 'hello'", encoding="utf-8")
    registry = ConsolePluginRegistry(plugin_env)
    app = FastAPI()
    app.state.closed = []
    registry.load_backend(app)

    def cannot_save():
        raise ValueError("cannot save")

    monkeypatch.setattr(registry, "_save_states", cannot_save)
    monkeypatch.setattr(registry, "_save_settings", cannot_save)
    with pytest.raises(ValueError):
        registry.set_enabled("test-plugin", False)
    with pytest.raises(ValueError):
        registry.set_settings("test-plugin", {"message": "lost"})
    assert registry.is_enabled("test-plugin")
    assert registry.get_settings("test-plugin") == {}
    assert app.state.closed == []
    assert TestClient(app).get("/api/plugins/test-plugin/hello").status_code == 200
    registry.shutdown_all()


def test_generated_template_settings_and_data_are_scoped(plugin_env):
    functions = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts" / "manage_plugins.py"))
    create = functions["create_plugin"]
    directory = create(plugin_env, "created-plugin", "Created")
    with pytest.raises(FileExistsError):
        create(plugin_env, "created-plugin", "Do not overwrite")
    registry = ConsolePluginRegistry(plugin_env)
    app = FastAPI()
    registry.load_backend(app)
    assert not registry.errors
    context = registry._contexts["created-plugin"]
    assert context.get_settings(include_defaults=False) == {}
    assert context.data_dir == config.DATA_DIR / "plugins" / "created-plugin"
    assert context.data_dir.is_dir()
    client = TestClient(app)
    assert client.get("/api/plugins/created-plugin/hello").json()["message"] == "你好，插件已就绪！"
    context.save_settings({"message": "Changed", "nested": {"a": 1}})
    copied = context.get_settings()
    copied["nested"]["a"] = 2
    assert context.get_settings()["nested"]["a"] == 1
    assert client.get("/api/plugins/created-plugin/hello").json()["message"] == "Changed"
    assert registry._validate_git_manifest(directory)["apiVersion"] == 1
    (directory / "backend" / "__init__.py").write_text("# changed", encoding="utf-8")
    assert registry.snapshot()["plugins"][0]["restartRequired"] is True
    registry.shutdown_all()


@pytest.mark.parametrize("profile,has_backend,has_frontend", [
    ("full", True, True), ("backend", True, False), ("frontend", False, True), ("settings", False, False),
])
def test_standard_package_profiles(plugin_env, profile, has_backend, has_frontend):
    functions = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts" / "manage_plugins.py"))
    directory = functions["create_plugin"](plugin_env, "profile-plugin", "测试插件", template=profile, category="tools", author="Tester")
    manifest = json.loads((directory / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["packageVersion"] == 1
    assert manifest["category"] == "tools"
    assert (directory / "backend").is_dir() is has_backend
    assert (directory / "frontend").is_dir() is has_frontend
    assert (directory / "assets").is_dir() is has_frontend
    for document in ("README.md", "CHANGELOG.md", "docs/DEVELOPMENT.md"):
        assert "profile-plugin" in (directory / document).read_text(encoding="utf-8")
    for path in directory.rglob("*"):
        if path.is_file():
            assert "__PLUGIN_" not in path.read_text(encoding="utf-8")
    registry = ConsolePluginRegistry(plugin_env)
    app = FastAPI()
    registry.load_backend(app)
    assert not registry.errors
    if has_backend:
        assert TestClient(app).get("/api/plugins/profile-plugin/hello").status_code == 200
    registry.shutdown_all()


def test_package_contract_requires_documentation_and_preserves_legacy(plugin_env):
    functions = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts" / "manage_plugins.py"))
    directory = functions["create_plugin"](plugin_env, "standard", "Standard")
    (directory / "CHANGELOG.md").unlink()
    plugin(plugin_env, "legacy")
    registry = ConsolePluginRegistry(plugin_env)
    assert "standard" not in registry.plugins
    assert "CHANGELOG.md" in registry.errors["standard"]
    assert "legacy" in registry.plugins


def test_invalid_package_metadata_leaves_no_partial_folder(plugin_env):
    functions = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts" / "manage_plugins.py"))
    with pytest.raises(ValueError, match="author"):
        functions["create_plugin"](plugin_env, "invalid", "Invalid", author="")
    assert not (plugin_env / "invalid").exists()
    assert not list(plugin_env.glob(".create-plugin-*"))


def test_builtin_standard_packages_load_and_serve_nested_assets(plugin_env, monkeypatch):
    directory = Path(__file__).resolve().parents[1] / "plugins"
    registry = ConsolePluginRegistry(directory)
    app = FastAPI()
    app.state.console_plugin_registry = registry
    registry.load_backend(app)
    assert not registry.errors
    assert set(registry._backend_modules) == {"example-plugin", "deepseek-harness-webui"}
    for plugin_id in registry.plugins:
        assert registry.plugins[plugin_id]["packageVersion"] == 1
        assert registry.read_documentation(plugin_id)["exists"]
    assert registry.resolve_asset("example-plugin", "assets/style.css") is not None
    assert registry.resolve_asset("example-plugin", "backend/__init__.py") is None
    # Do not inspect or stop real local WebUI processes during the regression.
    module = registry._backend_modules["deepseek-harness-webui"]
    monkeypatch.setattr(module, "_find_by_port", lambda port: None)
    registry.shutdown_all()
    assert not hasattr(app.state, "deepseek_harness_processes")
