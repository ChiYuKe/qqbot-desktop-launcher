"""Create a self-contained plugin package from maintained source templates."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "templates" / "console-plugin"
PROFILES = ("full", "backend", "frontend", "settings")
sys.path.insert(0, str(ROOT / "admin"))

from backend.plugin.manifest import validate_id, validate_manifest  # noqa: E402


def create_plugin(root: Path, plugin_id: str, name: str, *, template: str = "full", category: str = "general",
                  author: str = "请填写作者", description: str = "请填写插件用途") -> Path:
    validate_id(plugin_id)
    if not name.strip() or len(name) > 120:
        raise ValueError("插件名称必须是 1-120 字符")
    if template not in PROFILES:
        raise ValueError(f"不支持的模板：{template}")
    if not TEMPLATES.is_dir():
        raise ValueError(f"插件模板目录不存在：{TEMPLATES}")
    root = root.expanduser().resolve()
    target = root / plugin_id
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"插件文件夹已存在，不会覆盖：{target}")
    has_backend = template in {"full", "backend"}
    has_frontend = template in {"full", "frontend"}
    manifest = {
        "packageVersion": 1, "apiVersion": 1, "id": plugin_id, "name": name, "version": "1.0.0",
        "description": description, "author": author, "category": category, "readme": "README.md",
    }
    if has_backend:
        manifest["backend"] = "backend/__init__.py"
    if has_frontend:
        manifest["frontend"] = "frontend/index.js"
        manifest["nav"] = {"key": f"page:{plugin_id}", "label": name, "icon": "Puzzle"}
    api_doc = (f"GET /api/plugins/{plugin_id}/hello：返回当前配置的欢迎语，使用宿主会话鉴权。" if has_backend
               else "无自定义后端接口；配置通过宿主的插件配置 API 读写。")
    replacements = {
        "__PLUGIN_ID__": plugin_id, "__PLUGIN_ID_JSON__": json.dumps(plugin_id),
        "__PLUGIN_NAME__": name, "__PLUGIN_TEMPLATE__": template,
        "__HAS_BACKEND_JSON__": json.dumps(has_backend), "__PLUGIN_API_DOC__": api_doc,
    }
    root.mkdir(parents=True, exist_ok=True)
    # Render and validate outside the final folder; errors leave no half package.
    with tempfile.TemporaryDirectory(prefix=".create-plugin-", dir=root) as staging:
        package = Path(staging) / plugin_id
        package.mkdir()
        for source in sorted(TEMPLATES.rglob("*.tmpl")):
            relative = source.relative_to(TEMPLATES)
            if relative.parts[0] == "backend" and not has_backend:
                continue
            if relative.parts[0] in {"frontend", "assets"} and not has_frontend:
                continue
            output = package / relative.with_suffix("")
            output.parent.mkdir(parents=True, exist_ok=True)
            content = source.read_text(encoding="utf-8")
            for marker, value in replacements.items():
                content = content.replace(marker, value)
            output.write_text(content, encoding="utf-8")
        (package / "plugin.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        validate_manifest(manifest, package)
        package.rename(target)
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description="控制台插件包开发工具")
    parser.add_argument("--directory", type=Path, default=ROOT / "plugins", help="插件包根目录")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create", help="按标准目录新建完整插件包，不覆盖已有文件夹")
    create.add_argument("id")
    create.add_argument("--name", required=True)
    create.add_argument("--template", choices=PROFILES, default="full")
    create.add_argument("--category", default="general", help="插件分类标签，不增加目录层级")
    create.add_argument("--author", default="请填写作者")
    create.add_argument("--description", default="请填写插件用途")
    check = commands.add_parser("check", help="检查插件包结构、元信息和入口，不执行插件代码")
    check.add_argument("id", nargs="?", help="只检查指定插件，省略时检查全部")
    args = parser.parse_args()
    try:
        if args.command == "create":
            print(create_plugin(args.directory, args.id, args.name, template=args.template, category=args.category,
                                author=args.author, description=args.description))
            return 0
        if not args.directory.is_dir():
            raise ValueError(f"插件目录不存在：{args.directory}")
        if args.id:
            validate_id(args.id)
            directories = [args.directory / args.id]
        else:
            directories = [path for path in sorted(args.directory.iterdir())
                           if path.is_dir() and not path.name.startswith((".", "_"))]
        failed = False
        for directory in directories:
            try:
                path = directory / "plugin.json"
                if path.stat().st_size > 128 * 1024:
                    raise ValueError("plugin.json 超过 128 KiB 限制")
                raw = json.loads(path.read_text(encoding="utf-8-sig"))
                if not isinstance(raw, dict):
                    raise ValueError("plugin.json 必须是对象")
                validate_manifest(raw, directory)
                print(f"OK  {directory.name}")
            except (ValueError, OSError) as error:
                failed = True
                print(f"ERROR  {directory.name}: {error}")
        return int(failed)
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
