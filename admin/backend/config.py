from __future__ import annotations

import base64
import hmac
import hashlib
import json
import os
import re
import secrets
import shutil
import string
import tempfile
import time
import zipfile
from pathlib import Path
from urllib.parse import quote

from backend.security.secrets import protect_secret, reveal_secret


ROOT = Path(
    os.getenv("QQ_BOT_ROOT", str(Path(__file__).resolve().parents[2]))
).expanduser().resolve()
PROGRAM_DIR = ROOT / "program"
PLUGINS_DIR = ROOT / "plugins"
# 打包版由桌面主进程注入：内置插件位于 resources/plugins，用户插件位于 data 根目录。
BUNDLED_PLUGINS_DIR = Path(os.getenv("QQ_BOT_PLUGINS_DIR", "")).expanduser().resolve() if os.getenv("QQ_BOT_PLUGINS_DIR") else None
NONEBOT_DIR = PROGRAM_DIR / "NoneBot"
ASTRBOT_DIR = PROGRAM_DIR / "AstrBot"
NAPCAT_ROOT = PROGRAM_DIR / "NapCat"
DATA_DIR = ROOT / "data" / "admin"
DATABASE_FILE = DATA_DIR / "bots.db"
LEGACY_CONFIG_FILE = DATA_DIR / "bots.json"
EVENT_LOG_FILE = DATA_DIR / "events.jsonl"
RESOURCE_CONFIG_FILE = DATA_DIR / "resources.json"
SCRIPT_DIR = DATA_DIR / "scripts"
PROCESS_LOG_DIR = DATA_DIR / "process-logs"
# 控制台插件启停状态（plugin_id -> enabled 布尔值），独立于插件目录本身。
CONSOLE_PLUGIN_STATE_FILE = DATA_DIR / "console-plugins.json"
# 控制台插件配置（plugin_id -> JSON 对象），与启停状态分开保存。
CONSOLE_PLUGIN_SETTINGS_FILE = DATA_DIR / "console-plugin-settings.json"
# 管理服务行为设置，当前只有“退出时是否保留 Bot 进程”。
BEHAVIOR_SETTINGS_FILE = DATA_DIR / "behavior-settings.json"
ASTRBOT_PASSWORD_STORE_FILE = DATA_DIR / "astrbot-dashboard-passwords.json"
# FLLBot 后端连接配置（地址 + DPAPI 保护的 admin token）。
FLLBOT_CONFIG_FILE = DATA_DIR / "fllbot.json"
DEFAULT_FLLBOT_BASE_URL = "http://127.0.0.1:6701"

DEFAULT_NONEBOT_DIR = PROGRAM_DIR / "NoneBot"
DEFAULT_ASTRBOT_DIR = PROGRAM_DIR / "AstrBot"
DEFAULT_FLLBOT_DIR = PROGRAM_DIR / "FLLBot"
DEFAULT_NAPCAT_DIR = NAPCAT_ROOT / "app" / "NapCat.44498.Shell"
_ASTRBOT_PBKDF2_ITERATIONS = 600_000
_ASTRBOT_PBKDF2_SALT_BYTES = 16
_ASTRBOT_DASHBOARD_PASSWORD_LENGTH = 24
_NAPCAT_WEBUI_TOKEN_RE = re.compile(r"WebUi Token:\s*([^\s]+)", re.IGNORECASE)


def _load_resource_paths() -> dict[str, str]:
    try:
        raw = json.loads(RESOURCE_CONFIG_FILE.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, UnicodeError, ValueError):
        return {}


_resource_paths = _load_resource_paths()


def _load_behavior_settings() -> dict[str, bool]:
    try:
        raw = json.loads(BEHAVIOR_SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {str(key): bool(value) for key, value in raw.items() if isinstance(value, bool)}


def behavior_settings() -> dict[str, bool]:
    # 默认保留：管理服务退出时 AstrBot/NapCat 继续运行，下次启动通过外部进程发现自动接管。
    settings = _load_behavior_settings()
    return {"keep_bot_processes_on_exit": settings.get("keep_bot_processes_on_exit", True)}


def keep_bot_processes_on_exit() -> bool:
    return behavior_settings()["keep_bot_processes_on_exit"]


def set_keep_bot_processes_on_exit(enabled: bool) -> dict[str, bool]:
    settings = _load_behavior_settings()
    settings["keep_bot_processes_on_exit"] = bool(enabled)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    BEHAVIOR_SETTINGS_FILE.write_text(json.dumps(settings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return behavior_settings()


def load_fllbot_connection() -> dict[str, str]:
    """读取 FLLBot 连接配置；token 保持 DPAPI 密文，由调用方按需解出。"""
    try:
        raw = json.loads(FLLBOT_CONFIG_FILE.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {
        "base_url": str(raw.get("base_url") or ""),
        "token_secret": str(raw.get("token_secret") or ""),
    }


def save_fllbot_connection(base_url: str, token_secret: str) -> dict[str, str]:
    payload = {"version": 1, "base_url": str(base_url), "token_secret": str(token_secret or "")}
    _write_json_atomic(FLLBOT_CONFIG_FILE, payload)
    return payload


def fllbot_token_file(directory: Path | None = None) -> Path:
    return (directory or FLLBOT_DIR) / "data" / "admin_token.txt"


def fllbot_token_from_dir(directory: Path | None = None) -> str:
    """读取 FLLBot 首次启动生成的 admin token；目录未配置时返回空串。"""
    try:
        return fllbot_token_file(directory).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return ""


def _relocate_project_path(raw_path: object) -> Path:
    """Rebase a persisted project path when the whole project was moved.

    Resource settings are stored as absolute paths for the desktop app, but
    the project itself is portable.  If a saved path contains the current
    project directory name and the equivalent path exists below ``ROOT``, use
    that path instead of the stale location.
    """
    candidate = Path(str(raw_path or "")).expanduser()
    if not candidate.is_absolute():
        return candidate

    root_name = ROOT.name.casefold()
    parts = candidate.parts
    for index, part in enumerate(parts[:-1]):
        if part.casefold() != root_name:
            continue
        relocated = ROOT.joinpath(*parts[index + 1:])
        if relocated.exists():
            return relocated.resolve()
        break
    return candidate


def _configured_project_path(env_name: str, setting_name: str, default: Path) -> Path:
    configured = os.getenv(env_name)
    if configured:
        return Path(configured).expanduser()
    candidate = _relocate_project_path(_resource_paths.get(setting_name) or default)
    # 资源配置允许存相对路径（文件夹版把资源放在数据根目录内，方便整个目录搬移）。
    # 这里统一按数据根解析成绝对路径，保证 env / 启动脚本拿到的都是绝对路径。
    if not candidate.is_absolute():
        candidate = ROOT / candidate
    return candidate


NONEBOT_DIR = _configured_project_path("NONEBOT_DIR", "nonebot_dir", DEFAULT_NONEBOT_DIR)
ASTRBOT_DIR = _configured_project_path("ASTRBOT_DIR", "astrbot_dir", DEFAULT_ASTRBOT_DIR)
FLLBOT_DIR = _configured_project_path("FLLBOT_DIR", "fllbot_dir", DEFAULT_FLLBOT_DIR)


def _resolve_napcat_paths(configured_path: Path) -> tuple[Path, Path]:
    """Resolve the NapCat working directory and launcher executable.

    NapCat packages normally keep QQ.exe in the package root and the launcher
    in a nested ``bootmain`` directory.  Older resource records in this
    project stored that nested directory as ``napcat_dir``; using it as the
    process cwd makes NapCat look for ``bootmain/QQ.exe`` and fail with
    Windows error 2.  Prefer the executable whose parent tree also contains
    QQ.exe and use that package root as the cwd.
    """
    configured_path = configured_path.expanduser().resolve()
    node_root = configured_path.parent if configured_path.is_file() else configured_path
    if (node_root / "node.exe").is_file() and (node_root / "index.js").is_file() and (node_root / "napcat" / "napcat.mjs").is_file():
        return node_root, node_root / "node.exe"
    search_roots = [configured_path]
    # Searching the whole parent directory can select a stale NapCat package
    # beside the user's chosen Shell directory. Only widen the search when the
    # configured path itself is an executable file.
    if configured_path.is_file():
        search_roots.append(configured_path.parent)

    candidates: list[Path] = []
    for root in search_roots:
        if root.is_file() and root.name.lower() == "napcatwinbootmain.exe":
            candidates.append(root)
        elif root.exists():
            direct = root / "NapCatWinBootMain.exe"
            if direct.exists():
                candidates.append(direct)
            candidates.extend(root.rglob("NapCatWinBootMain.exe"))

    unique_candidates = list(dict.fromkeys(path.resolve() for path in candidates))
    valid_candidates: list[tuple[int, Path, Path]] = []
    for executable in unique_candidates:
        direct_root = executable.parent
        if (direct_root / "QQ.exe").exists():
            # NapCat.44498.Shell is the self-contained pair of launcher and
            # QQ.exe. Prefer it over the outer app\bootmain helper directory.
            priority = 100 if "napcat" in direct_root.name.lower() else 90
            valid_candidates.append((priority, direct_root, executable))
            continue
        package_root = executable.parent.parent if executable.parent.name.lower() == "bootmain" else direct_root
        if (package_root / "QQ.exe").exists():
            valid_candidates.append((70, package_root, executable))

    if valid_candidates:
        _, package_root, executable = max(valid_candidates, key=lambda item: item[0])
        return package_root, executable

    if unique_candidates:
        executable = unique_candidates[0]
        return executable.parent, executable

    return configured_path, configured_path / "NapCatWinBootMain.exe"


NAPCAT_DIR, NAPCAT_EXE = _resolve_napcat_paths(
    _configured_project_path("NAPCAT_DIR", "napcat_dir", DEFAULT_NAPCAT_DIR)
)


def installed_qq_path(package_root: Path | None = None) -> Path | None:
    """Find QQ for both the self-contained OneKey layout and Shell layout.

    The official Shell package keeps QQ outside the NapCat directory and its
    launcher resolves QQ from the Windows uninstall registry entry. Mirror that
    behavior so a Shell fallback can use an existing QQ installation.
    """
    roots = [package_root or NAPCAT_DIR]
    direct_candidates = [root / "QQ.exe" for root in roots]
    configured = os.getenv("NAPCAT_QQ_EXE", "").strip() or str(_resource_paths.get("qq_exe") or "")
    if configured:
        direct_candidates.append(Path(configured).expanduser())
    for candidate in direct_candidates:
        if candidate.is_file():
            return candidate.resolve()

    if os.name != "nt":
        return None
    try:
        import winreg

        registry_paths = (
            r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\QQ",
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\QQ",
        )
        for registry_path in registry_paths:
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, registry_path) as key:
                    value, _ = winreg.QueryValueEx(key, "UninstallString")
            except OSError:
                continue
            raw_value = str(value).strip()
            if raw_value.startswith('"'):
                end_quote = raw_value.find('"', 1)
                uninstall_value = raw_value[1:end_quote] if end_quote > 1 else ""
            else:
                match = re.match(r"^\s*(.*?\.exe)(?:\s|$)", raw_value, flags=re.IGNORECASE)
                uninstall_value = match.group(1) if match else raw_value.split()[0] if raw_value else ""
            if not uninstall_value:
                continue
            uninstall_path = Path(uninstall_value)
            candidate = uninstall_path.parent / "QQ.exe"
            if candidate.is_file():
                return candidate.resolve()
    except (ImportError, OSError):
        return None
    return None


NAPCAT_QQ_EXE = installed_qq_path()

API_HOST = os.getenv("QQ_CONSOLE_HOST", "127.0.0.1")
API_PORT = int(os.getenv("QQ_CONSOLE_PORT", "6700"))
EVENT_HISTORY_LIMIT = 500
DEFAULT_NAPCAT_PORT = 6099
DEFAULT_NONEBOT_PORT = 8082
DEFAULT_ASTRBOT_PORT = 6199
ONEBOT_TOKEN_FILE = DATA_DIR / "onebot-access-token"


def nonebot_env_file() -> Path:
    return NONEBOT_DIR / ".env"


def astrbot_instance_dir(bot_id: str) -> Path:
    return DATA_DIR / "astrbot" / "instances" / bot_id


def astrbot_config_file(bot_id: str) -> Path:
    return astrbot_instance_dir(bot_id) / "data" / "cmd_config.json"


def astrbot_dashboard_port(napcat_port: int) -> int:
    candidate = int(napcat_port) + 10000
    return candidate if candidate <= 65535 else max(1024, int(napcat_port) - 1000)


def ensure_astrbot_dashboard(bot_id: str) -> dict[str, str | bool]:
    """Make the per-account AstrBot dashboard available before startup.

    AstrBot resolves its data root from ``ASTRBOT_ROOT`` but its dashboard
    downloader extracts relative to the process working directory. Managed
    instances therefore need an explicit, instance-local dashboard check.
    """
    instance = astrbot_instance_dir(bot_id)
    data_dir = instance / "data"
    dist_dir = data_dir / "dist"
    index_file = dist_dir / "index.html"
    if index_file.is_file():
        return {"available": True, "path": str(dist_dir)}

    archive = data_dir / "dashboard.zip"
    source_candidates = [
        ASTRBOT_DIR / "data" / "dist",
        ASTRBOT_DIR / "astrbot" / "dashboard" / "dist",
    ]
    source = next((candidate for candidate in source_candidates if (candidate / "index.html").is_file()), None)
    if source is not None:
        dist_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, dist_dir, dirs_exist_ok=True)
        return {"available": True, "path": str(dist_dir)}

    if not archive.is_file():
        return {"available": False, "path": str(dist_dir)}

    data_root = data_dir.resolve()
    try:
        with zipfile.ZipFile(archive) as package:
            for member in package.infolist():
                target = (data_root / member.filename).resolve()
                if not target.is_relative_to(data_root):
                    raise ValueError(f"AstrBot Dashboard 压缩包包含不安全路径：{member.filename}")
                package.extract(member, data_root)
    except (OSError, zipfile.BadZipFile) as error:
        raise ValueError(f"AstrBot Dashboard 压缩包无法解压：{archive}") from error

    return {"available": index_file.is_file(), "path": str(dist_dir)}


def _load_astrbot_config(bot_id: str) -> tuple[Path, dict[str, object]]:
    path = astrbot_config_file(bot_id)
    if not path.exists():
        return path, {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ValueError(f"AstrBot 配置文件无法解析：{path}") from error
    if not isinstance(raw, dict):
        raise ValueError(f"AstrBot 配置文件格式无效：{path}")
    return path, raw


def _write_json_atomic(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = ""
    try:
        fd, temporary_path = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
        with os.fdopen(fd, "w", encoding="utf-8-sig") as output:
            json.dump(payload, output, ensure_ascii=False, indent=2)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path:
            try:
                Path(temporary_path).unlink(missing_ok=True)
            except OSError:
                pass


def _load_astrbot_password_store() -> dict[str, dict[str, str]]:
    try:
        raw = json.loads(ASTRBOT_PASSWORD_STORE_FILE.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}
    records = raw.get("credentials") if isinstance(raw, dict) else None
    if not isinstance(records, dict):
        return {}
    result: dict[str, dict[str, str]] = {}
    for bot_id, record in records.items():
        if not isinstance(bot_id, str) or not isinstance(record, dict):
            continue
        password_secret = record.get("password_secret")
        if not isinstance(password_secret, str) or not password_secret:
            continue
        result[bot_id] = {
            "username": str(record.get("username") or "astrbot"),
            "password_secret": password_secret,
        }
    return result


def _save_astrbot_password_store(records: dict[str, dict[str, str]]) -> None:
    _write_json_atomic(ASTRBOT_PASSWORD_STORE_FILE, {"version": 1, "credentials": records})


def save_astrbot_dashboard_password(bot_id: str, username: str, password: str) -> dict[str, object]:
    if not password:
        raise ValueError("AstrBot WebUI 密码不能为空")
    records = _load_astrbot_password_store()
    records[bot_id] = {
        "username": username or "astrbot",
        "password_secret": protect_secret(password),
    }
    _save_astrbot_password_store(records)
    return {"username": records[bot_id]["username"], "saved": True}


def astrbot_dashboard_password(bot_id: str) -> dict[str, str]:
    record = _load_astrbot_password_store().get(bot_id)
    if not record:
        raise ValueError("当前没有保存的 AstrBot WebUI 密码")
    try:
        password = reveal_secret(record["password_secret"])
    except RuntimeError as error:
        raise ValueError(str(error)) from error
    if not password:
        raise ValueError("保存的 AstrBot WebUI 密码无效")
    return {"username": record["username"], "password": password}


def forget_astrbot_dashboard_password(bot_id: str) -> None:
    records = _load_astrbot_password_store()
    if bot_id not in records:
        return
    records.pop(bot_id, None)
    _save_astrbot_password_store(records)


def _generate_astrbot_dashboard_password() -> str:
    """Generate a password compatible with AstrBot's dashboard policy."""
    alphabet = string.ascii_letters + string.digits
    chars = [
        secrets.choice(string.ascii_uppercase),
        secrets.choice(string.ascii_lowercase),
        secrets.choice(string.digits),
        *(secrets.choice(alphabet) for _ in range(_ASTRBOT_DASHBOARD_PASSWORD_LENGTH - 3)),
    ]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def _hash_astrbot_dashboard_password(password: str) -> tuple[str, str]:
    """Return AstrBot's PBKDF2 hash and legacy MD5 fallback hash.

    Keep this format aligned with AstrBot's ``auth_password`` utility so the
    management console can recover an instance without importing its runtime.
    """
    salt = secrets.token_hex(_ASTRBOT_PBKDF2_SALT_BYTES)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt),
        _ASTRBOT_PBKDF2_ITERATIONS,
    ).hex()
    pbkdf2 = f"pbkdf2_sha256${_ASTRBOT_PBKDF2_ITERATIONS}${salt}${digest}"
    return pbkdf2, hashlib.md5(password.encode("utf-8")).hexdigest()


def _encode_astrbot_dashboard_jwt(username: str, secret: str, lifetime: int = 60) -> str:
    """Create a short-lived HS256 token without importing AstrBot's runtime."""
    def encode_part(value: object) -> str:
        raw = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")

    header = encode_part({"alg": "HS256", "typ": "JWT"})
    payload = encode_part({
        "username": username,
        "exp": int(time.time()) + max(10, int(lifetime)),
        "purpose": "qq-console-astrbot-webui",
    })
    signing_input = f"{header}.{payload}".encode("ascii")
    signature = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header}.{payload}.{base64.urlsafe_b64encode(signature).rstrip(b'=').decode('ascii')}"


def _napcat_log_file(bot_id: str) -> Path:
    return PROCESS_LOG_DIR / f"{bot_id}.napcat.log"


def napcat_webui_credentials(bot_id: str, napcat_port: int) -> dict[str, object]:
    """Read the latest NapCat WebUI token from the local process log.

    NapCat intentionally does not persist this token in ``webui.json``. The
    managed process log is the only stable local source after the dashboard
    log view is cleared or filtered to the current session.
    """
    path = _napcat_log_file(bot_id)
    token = ""
    try:
        # Process logs can grow for a long-running account; only the tail can
        # contain the latest token and is enough for recovery.
        with path.open("rb") as stream:
            stream.seek(0, os.SEEK_END)
            size = stream.tell()
            stream.seek(max(0, size - 1_000_000))
            text = stream.read().decode("utf-8", errors="replace")
        matches = _NAPCAT_WEBUI_TOKEN_RE.findall(text)
        if matches:
            token = matches[-1].strip()
    except (OSError, UnicodeError):
        pass

    base_url = f"http://127.0.0.1:{int(napcat_port)}/webui"
    url = f"{base_url}?token={quote(token, safe='')}" if token else base_url
    return {
        "available": bool(token),
        "url": url,
        "token": token,
    }


def astrbot_dashboard_status(bot_id: str, napcat_port: int) -> dict[str, object]:
    """Return non-secret AstrBot dashboard recovery status."""
    _, config = _load_astrbot_config(bot_id)
    dashboard = config.get("dashboard")
    dashboard = dashboard if isinstance(dashboard, dict) else {}
    username = str(dashboard.get("username") or "astrbot")
    return {
        "available": bool(dashboard.get("enable", True)),
        "url": f"http://127.0.0.1:{astrbot_dashboard_port(napcat_port)}",
        "username": username,
        "password_configured": bool(dashboard.get("pbkdf2_password") or dashboard.get("password")),
        "password_change_required": bool(dashboard.get("password_change_required", False)),
        "password_saved": bool(_load_astrbot_password_store().get(bot_id)),
    }


def astrbot_webui_credentials(bot_id: str, napcat_port: int) -> dict[str, object]:
    """Return a short-lived URL that lets the local console enter AstrBot WebUI."""
    _, config = _load_astrbot_config(bot_id)
    dashboard = config.get("dashboard")
    dashboard = dashboard if isinstance(dashboard, dict) else {}
    username = str(dashboard.get("username") or "astrbot")
    secret = str(dashboard.get("jwt_secret") or "")
    base_url = f"http://127.0.0.1:{astrbot_dashboard_port(napcat_port)}"
    if not secret:
        return {"available": False, "url": base_url, "username": username}
    token = _encode_astrbot_dashboard_jwt(username, secret)
    return {
        "available": bool(dashboard.get("enable", True)),
        "url": f"{base_url}/?auto_login_token={quote(token, safe='')}",
        "username": username,
    }


def reset_astrbot_dashboard_password(bot_id: str) -> dict[str, object]:
    """Generate and persist a new AstrBot dashboard password.

    The cleartext password is returned only to the authenticated local API
    caller and is never sent through the event bus or process logs.
    """
    path, config = _load_astrbot_config(bot_id)
    dashboard = config.setdefault("dashboard", {})
    if not isinstance(dashboard, dict):
        dashboard = {}
        config["dashboard"] = dashboard
    password = _generate_astrbot_dashboard_password()
    pbkdf2, md5 = _hash_astrbot_dashboard_password(password)
    dashboard.update(
        {
            "enable": True,
            "username": str(dashboard.get("username") or "astrbot"),
            "pbkdf2_password": pbkdf2,
            "password": md5,
            "password_storage_upgraded": True,
            "password_change_required": False,
        }
    )
    config.setdefault("config_version", 2)
    _write_json_atomic(path, config)
    save_astrbot_dashboard_password(bot_id, str(dashboard["username"]), password)
    return {
        "username": dashboard["username"],
        "password": password,
        "password_saved": True,
        "restart_required": True,
    }


def _read_env_value(path: Path, key: str) -> str:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return ""
    prefix = f"{key}="
    for line in lines:
        value = line.strip()
        if value.startswith(prefix):
            return value[len(prefix):].strip().strip('"').strip("'")
    return ""


def ensure_nonebot_environment(port: int = DEFAULT_NONEBOT_PORT, host: str = "127.0.0.1") -> dict[str, str]:
    """Create the local NoneBot environment used by the reverse WebSocket link."""
    path = nonebot_env_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    except (OSError, UnicodeError):
        lines = []
    token = ensure_onebot_access_token()
    values = {
        "HOST": host,
        "PORT": str(int(port)),
        "ONEBOT_ACCESS_TOKEN": token,
    }
    updated: list[str] = []
    seen: set[str] = set()
    for line in lines:
        stripped = line.strip()
        key = stripped.split("=", 1)[0].strip() if "=" in stripped and not stripped.startswith("#") else ""
        if key in values:
            if key not in seen:
                updated.append(f"{key}={values[key]}")
                seen.add(key)
            continue
        updated.append(line)
    for key, value in values.items():
        if key not in seen:
            updated.append(f"{key}={value}")
    path.write_text("\n".join(updated).rstrip() + "\n", encoding="utf-8")
    return {"path": str(path), **values}


def onebot_access_token() -> str:
    try:
        return _read_env_value(nonebot_env_file(), "ONEBOT_ACCESS_TOKEN") or ONEBOT_TOKEN_FILE.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return ""


def ensure_onebot_access_token() -> str:
    token = onebot_access_token()
    if not token:
        token = secrets.token_urlsafe(32)
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        ONEBOT_TOKEN_FILE.write_text(token + "\n", encoding="utf-8")
    return token


def ensure_astrbot_config(
    bot_id: str,
    onebot_port: int,
    napcat_port: int,
    token: str | None = None,
) -> dict[str, str | int]:
    """Create the per-account AstrBot OneBot reverse-WebSocket configuration."""
    root = astrbot_instance_dir(bot_id)
    path, config = _load_astrbot_config(bot_id)
    platforms = config.setdefault("platform", [])
    if not isinstance(platforms, list):
        platforms = []
        config["platform"] = platforms
    platform_id = f"qqbot-{bot_id}"
    platform = next((item for item in platforms if isinstance(item, dict) and item.get("id") == platform_id), None)
    if not isinstance(platform, dict):
        platform = {}
        platforms.append(platform)
    platform.update(
        {
            "id": platform_id,
            "type": "aiocqhttp",
            "enable": True,
            "ws_reverse_host": "127.0.0.1",
            "ws_reverse_port": int(onebot_port),
            "ws_reverse_token": token if token is not None else ensure_onebot_access_token(),
        }
    )
    dashboard = config.setdefault("dashboard", {})
    if not isinstance(dashboard, dict):
        dashboard = {}
        config["dashboard"] = dashboard
    dashboard.update({"enable": True, "host": "127.0.0.1", "port": astrbot_dashboard_port(napcat_port)})
    config.setdefault("config_version", 2)
    _write_json_atomic(path, config)
    return {
        "root": str(root),
        "path": str(path),
        "platform_id": platform_id,
        "port": int(onebot_port),
        "dashboard_port": astrbot_dashboard_port(napcat_port),
    }


def napcat_installer_path() -> Path | None:
    """Find the official Windows one-key installer in existing package layouts."""
    if not NAPCAT_DIR.exists():
        return None
    roots = [NAPCAT_DIR]
    if NAPCAT_DIR == NAPCAT_ROOT or NAPCAT_ROOT in NAPCAT_DIR.parents:
        roots.append(NAPCAT_ROOT)
    for root in dict.fromkeys(path.resolve() for path in roots if path.exists()):
        direct = root / "NapCatInstaller.exe"
        if direct.is_file():
            return direct
        for candidate in root.rglob("NapCatInstaller.exe"):
            if candidate.is_file():
                return candidate
    return None


def napcat_config_directory(create: bool = False) -> Path | None:
    """Locate NapCat's config directory across Shell package layouts."""
    if not NAPCAT_DIR.exists():
        return None
    if NAPCAT_EXE.name.lower() == "node.exe":
        directory = NAPCAT_DIR / "napcat" / "config"
        if create:
            directory.mkdir(parents=True, exist_ok=True)
        return directory if directory.is_dir() else None
    candidates: list[Path] = []
    for filename in ("webui.json", "onebot11.json"):
        candidates.extend(path.parent for path in NAPCAT_DIR.rglob(filename))
    for directory in NAPCAT_DIR.rglob("config"):
        if directory.is_dir() and directory.parent.name.lower() == "napcat":
            candidates.append(directory)
    candidates.extend(
        [
            NAPCAT_DIR / "config",
            NAPCAT_DIR / "resources" / "app" / "app_launcher" / "napcat" / "config",
            NAPCAT_DIR / "resources" / "app" / "napcat" / "config",
            NAPCAT_DIR / "app" / "app_launcher" / "napcat" / "config",
            NAPCAT_DIR / "app" / "napcat" / "config",
        ]
    )
    for candidate in dict.fromkeys(path.resolve() for path in candidates):
        if candidate.exists() or create:
            if create:
                candidate.mkdir(parents=True, exist_ok=True)
            return candidate
    return None


def resource_status() -> dict[str, object]:
    global NAPCAT_QQ_EXE
    napcat_exe = NAPCAT_EXE
    node_mode = napcat_exe.name.lower() == "node.exe"
    qq_exe = None if node_mode else installed_qq_path()
    NAPCAT_QQ_EXE = qq_exe
    installer = napcat_installer_path()
    nonebot_valid = (NONEBOT_DIR / "bot.py").exists() and (NONEBOT_DIR / "pyproject.toml").exists()
    astrbot_valid = (ASTRBOT_DIR / "main.py").exists() and (ASTRBOT_DIR / "pyproject.toml").exists()
    fllbot_valid = (FLLBOT_DIR / "pyproject.toml").exists() and (FLLBOT_DIR / "fllbot" / "__init__.py").exists()
    fllbot_token = fllbot_token_file()
    napcat_launcher_exists = napcat_exe.exists()
    napcat_qq_exists = all((NAPCAT_DIR / name).is_file() for name in (
        "index.js", "wrapper.node", "QQNT.dll", "package.json", "config.json", "napcat/napcat.mjs",
    )) if node_mode else qq_exe is not None
    napcat_valid = napcat_launcher_exists and napcat_qq_exists
    napcat_missing = "" if napcat_valid else "qq" if napcat_launcher_exists and not napcat_qq_exists else "launcher"
    direct_qq = NAPCAT_DIR / "QQ.exe"
    mode = "node" if node_mode else "onekey" if direct_qq.is_file() else "shell" if napcat_launcher_exists else ""
    return {
        "initialized": (nonebot_valid or astrbot_valid) and napcat_valid,
        "setup_scope": "per-resource",
        "nonebot": {"path": str(NONEBOT_DIR), "exists": NONEBOT_DIR.exists(), "valid": nonebot_valid},
        "astrbot": {"path": str(ASTRBOT_DIR), "exists": ASTRBOT_DIR.exists(), "valid": astrbot_valid},
        "fllbot": {
            "path": str(FLLBOT_DIR),
            "exists": FLLBOT_DIR.exists(),
            "valid": fllbot_valid,
            "token_file": str(fllbot_token),
            "token_file_exists": fllbot_token.is_file(),
            "config_file_exists": (FLLBOT_DIR / "config.toml").is_file(),
        },
        "napcat": {
            "path": str(NAPCAT_DIR),
            "exists": NAPCAT_DIR.exists(),
            "valid": napcat_valid,
            "launcher_exists": napcat_launcher_exists,
            "qq_exists": napcat_qq_exists,
            "qq_path": str(qq_exe) if qq_exe else "",
            "mode": mode,
            "installer_exists": installer is not None,
            "installer_path": str(installer) if installer else "",
            "missing": napcat_missing,
        },
        "defaults": {
            "nonebot": str(DEFAULT_NONEBOT_DIR),
            "astrbot": str(DEFAULT_ASTRBOT_DIR),
            "napcat": str(DEFAULT_NAPCAT_DIR),
            "fllbot": str(DEFAULT_FLLBOT_DIR),
        },
        "official": {
            "nonebot": "https://nonebot.dev/docs/quick-start",
            "astrbot": "https://docs.astrbot.app/deploy/astrbot/cli.html",
            "napcat": "https://github.com/NapNeko/NapCatQQ/releases",
            "fllbot": "",
        },
    }


def set_resource_path(kind: str, path: str) -> dict[str, object]:
    global NONEBOT_DIR, ASTRBOT_DIR, FLLBOT_DIR, NAPCAT_DIR, NAPCAT_EXE, NAPCAT_QQ_EXE, _resource_paths
    if kind not in {"nonebot", "astrbot", "napcat", "fllbot"}:
        raise ValueError("资源类型必须是 nonebot、astrbot、napcat 或 fllbot")
    candidate = Path(path).expanduser().resolve()
    if kind == "nonebot":
        if not (candidate / "bot.py").exists() or not (candidate / "pyproject.toml").exists():
            raise ValueError("选择的目录不是有效的 NoneBot 项目目录（缺少 bot.py 或 pyproject.toml）")
        NONEBOT_DIR = candidate
        _resource_paths["nonebot_dir"] = str(candidate)
    elif kind == "astrbot":
        if not (candidate / "main.py").exists() or not (candidate / "pyproject.toml").exists():
            raise ValueError("选择的目录不是有效的 AstrBot 项目目录（缺少 main.py 或 pyproject.toml）")
        ASTRBOT_DIR = candidate
        _resource_paths["astrbot_dir"] = str(candidate)
    elif kind == "fllbot":
        if not (candidate / "pyproject.toml").exists() or not (candidate / "fllbot" / "__init__.py").exists():
            raise ValueError("选择的目录不是有效的 FLLBot 目录（缺少 pyproject.toml 或 fllbot/__init__.py）")
        FLLBOT_DIR = candidate
        _resource_paths["fllbot_dir"] = str(candidate)
    elif kind == "napcat":
        candidate, executable = _resolve_napcat_paths(candidate)
        if not executable.exists():
            raise ValueError("选择的目录不是有效的 NapCat 目录（找不到 NapCatWinBootMain.exe）")
        node_mode = executable.name.lower() == "node.exe"
        qq_exe = None if node_mode else installed_qq_path(candidate)
        if node_mode and not all((candidate / name).is_file() for name in (
            "index.js", "wrapper.node", "QQNT.dll", "package.json", "config.json", "napcat/napcat.mjs",
        )):
            raise ValueError("NapCat Node 资源不完整：缺少内置 QQ 运行文件")
        if not node_mode and qq_exe is None:
            raise ValueError("未检测到 QQ.exe，请先安装 QQ，或选择同时包含 QQ.exe 和 NapCatWinBootMain.exe 的目录")
        NAPCAT_DIR = candidate
        NAPCAT_EXE = executable
        NAPCAT_QQ_EXE = qq_exe
        _resource_paths["napcat_dir"] = str(candidate)
        if qq_exe is not None:
            _resource_paths["qq_exe"] = str(qq_exe)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    RESOURCE_CONFIG_FILE.write_text(json.dumps(_resource_paths, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return resource_status()
