"""Shared manifest contract for discovery, installation and scaffolding."""

from __future__ import annotations

import re
from pathlib import Path, PureWindowsPath
from typing import Any

PLUGIN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def validate_id(plugin_id: str) -> None:
    if (not PLUGIN_ID_RE.fullmatch(plugin_id) or plugin_id.endswith(".")
            or plugin_id.split(".", 1)[0].upper() in RESERVED_NAMES):
        raise ValueError("插件 id 必须是安全目录名：字母、数字、点、下划线或连字符，最多 64 字符")


def validate_manifest(raw: dict[str, Any], directory: Path, *, require_folder: bool = True) -> dict[str, Any]:
    """Validate without executing plugin code. Legacy manifests default to API 1."""
    manifest = dict(raw)
    plugin_id = manifest.get("id")
    if not isinstance(plugin_id, str):
        raise ValueError("plugin.json 必须提供字符串 id")
    validate_id(plugin_id)
    if require_folder and directory.name != plugin_id:
        raise ValueError(f"目录名必须与插件 id 一致：{plugin_id}")
    name = manifest.get("name")
    if not isinstance(name, str) or not name.strip() or len(name) > 120:
        raise ValueError("plugin.json 必须提供不超过 120 字符的 name")
    api_version = manifest.get("apiVersion", 1)
    if type(api_version) is not int or api_version != 1:
        raise ValueError("不支持的 apiVersion，当前宿主支持 1")
    manifest["apiVersion"] = api_version
    package_version = manifest.get("packageVersion")
    if package_version is not None:
        if "apiVersion" not in raw:
            raise ValueError("标准插件包必须声明 apiVersion")
        if type(package_version) is not int or package_version != 1:
            raise ValueError("不支持的 packageVersion，当前标准插件包版本为 1")
        for field in ("version", "description", "author", "category"):
            if not isinstance(manifest.get(field), str) or not manifest[field].strip():
                raise ValueError(f"标准插件包必须填写 {field}")
        if manifest.get("readme") != "README.md":
            raise ValueError("标准插件包的 readme 必须是 README.md")
        for filename in ("README.md", "CHANGELOG.md", "docs/DEVELOPMENT.md"):
            document = (directory / filename).resolve()
            try:
                valid_document = (document.is_relative_to(directory.resolve()) and document.is_file()
                                  and document.stat().st_size > 0)
            except OSError as error:
                raise ValueError(f"无法读取插件包文档：{filename}") from error
            if not valid_document:
                raise ValueError(f"标准插件包缺少非空文档：{filename}")
        for field, entry in {"backend": "backend/__init__.py", "frontend": "frontend/index.js"}.items():
            if field in manifest and manifest[field] != entry:
                raise ValueError(f"标准插件包的 {field} 入口必须是 {entry}")
        if not manifest.get("backend") and not manifest.get("frontend") and not (directory / "settings.json").is_file():
            raise ValueError("标准插件包至少提供后端、前端或 settings.json 配置模式")
    for key in ("version", "description", "author"):
        if key in manifest and not isinstance(manifest[key], str):
            raise ValueError(f"plugin.json 的 {key} 必须是字符串")
    for key, suffixes in {
        "frontend": {".js", ".mjs"}, "backend": {".py"}, "readme": {".md", ".markdown"},
    }.items():
        if key not in manifest:
            continue
        value = manifest[key]
        if not isinstance(value, str) or not value.strip() or "\x00" in value:
            raise ValueError(f"plugin.json 的 {key} 路径无效")
        relative = value.replace("\\", "/")
        if Path(relative).is_absolute() or PureWindowsPath(relative).drive or ".." in relative.split("/"):
            raise ValueError(f"{key} 必须使用插件目录内的相对路径")
        candidate = (directory / relative).resolve()
        if not candidate.is_relative_to(directory.resolve()) or not candidate.is_file() or candidate.suffix.lower() not in suffixes:
            raise ValueError(f"plugin.json 声明的 {key} 文件不存在或类型不正确")
        manifest[key] = relative
    nav = manifest.get("nav")
    if nav is not None:
        if (not isinstance(nav, dict) or nav.get("key") != f"page:{plugin_id}"
                or not isinstance(nav.get("label"), str) or not nav["label"].strip() or not manifest.get("frontend")):
            raise ValueError("nav 必须提供 label、前端入口以及 key=page:<插件 id>")
    return manifest
