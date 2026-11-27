"""Generate platform launch scripts shared by services and process adapters."""

from pathlib import Path


def write_launch_script(script: Path, bot_id: str, port: int, framework: str) -> None:
    script.parent.mkdir(parents=True, exist_ok=True)
    root = '$root = Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $PSScriptRoot))\n'
    if framework == "astrbot":
        content = (
            root
            + '$astrbot = if ($env:QQ_ASTRBOT_DIR) { $env:QQ_ASTRBOT_DIR } else { Join-Path $root "program\\AstrBot" }\n'
            + f'$instance = if ($env:QQ_ASTRBOT_INSTANCE_DIR) {{ $env:QQ_ASTRBOT_INSTANCE_DIR }} else {{ Join-Path $astrbot "instances\\{bot_id}" }}\n'
            + '$python = Join-Path $astrbot ".venv\\Scripts\\python.exe"\n'
            + 'if (-not (Test-Path $python)) { $python = Join-Path $root ".venv\\Scripts\\python.exe" }\n'
            + 'if (-not (Test-Path $python)) { $python = "python" }\n'
            + 'Set-Location $instance\n'
            + '$env:ASTRBOT_ROOT = $instance\n'
            + f'$env:ASTRBOT_BOT_ID = "{bot_id}"\n'
            + f'$env:ASTRBOT_ONEBOT_PORT = "{port}"\n'
            + '$env:PYTHONIOENCODING = "utf-8"\n'
            + '$env:PYTHONUTF8 = "1"\n'
            + '$env:PYTHONUNBUFFERED = "1"\n'
            + '& $python (Join-Path $astrbot "main.py")\n'
        )
    elif framework == "fllbot":
        content = (
            root
            + '$fllbot = if ($env:QQ_FLLBOT_DIR) { $env:QQ_FLLBOT_DIR } else { Join-Path $root "program\\FLLBot" }\n'
            + '$python = Join-Path $fllbot ".venv\\Scripts\\python.exe"\n'
            + 'if (-not (Test-Path $python)) { $python = "python" }\n'
            + 'Set-Location $fllbot\n'
            + '$env:PYTHONIOENCODING = "utf-8"\n'
            + '$env:PYTHONUTF8 = "1"\n'
            + '$env:PYTHONUNBUFFERED = "1"\n'
            + f'& $python -m fllbot run --root $fllbot --port {port}\n'
        )
    else:
        content = (
            root
            + '$nonebot = if ($env:QQ_NONEBOT_DIR) { $env:QQ_NONEBOT_DIR } else { Join-Path $root "program\\NoneBot" }\n'
            + '$python = Join-Path $root ".venv\\Scripts\\python.exe"\n'
            + 'if (-not (Test-Path $python)) { $python = "python" }\n'
            + 'Set-Location $nonebot\n'
            + '$env:HOST = "127.0.0.1"\n'
            + f'$env:PORT = "{port}"\n'
            + '$env:PYTHONIOENCODING = "utf-8"\n'
            + '$env:PYTHONUTF8 = "1"\n'
            + '$env:PYTHONUNBUFFERED = "1"\n'
            + '& $python (Join-Path $nonebot "bot.py")\n'
        )
    # Windows PowerShell 5.1 otherwise decodes UTF-8 scripts as the system ANSI
    # codepage, breaking paths when the project or account name contains Chinese.
    script.write_text(content, encoding="utf-8-sig")
