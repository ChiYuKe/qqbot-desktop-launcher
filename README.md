# QQBot Desktop Launcher

QQBot Desktop Launcher 是一个面向 Windows 的个人本地 QQ Bot 快速启动与管理项目。它属于个人维护的本地 Windows UI 项目，桌面界面基于 Electron + Chromium，不是云端 SaaS，也不是原生 WinUI 框架。

程序运行在用户自己的 Windows 电脑上，负责启动和管理本机的 QQ 协议端、机器人框架、账号配置和运行日志。

当前主要组合为：

- NapCat：QQ 协议端
- NoneBot：主要机器人框架
- AstrBot：可选机器人框架

后续可以继续接入其他协议端或机器人框架。

## 界面预览

### 深色与浅色主题

| 深色主题 | 浅色主题 |
| --- | --- |
| ![深色主题](docs/images/P1_dark.png) | ![浅色主题](docs/images/P1_light.png) |

### 运行状态与管理界面

![运行状态](docs/images/P2.png)

## 主要功能

- Windows 桌面端快速启动和关闭本地管理服务
- 管理多个 QQ 账号及各自的 OneBot、NapCat WebUI 端口
- 启动、停止和查看 Bot 运行状态
- 实时查看当前运行日志、登录二维码和安全验证信息
- 在 NapCat WebUI、AstrBot WebUI 和插件 WebUI 之间切换，嵌入式页面可收起为可拖拽悬浮球
- 选择或一键配置 NoneBot、AstrBot 和 NapCat 运行资源
- 管理 NoneBot 与 AstrBot 的插件信息
- 发现 FLLBot 插件：连接本机 FLLBot 后端，只读展示已加载的插件、处理器与说明，启停与配置仍在 FLLBot WebUI 里做
- 支持浅色、深色和系统主题，以及主题插件包
- 桌面控制台插件扩展：plugins/ 目录下的插件可新增导航页面、后端接口、配置弹窗（声明式 settings.json 自动渲染表单）和顶部 WebUI 菜单项，无需重新打包
- 账号、日志、资源路径和运行配置保存在本机

NapCat 是 QQ 协议端，NoneBot 和 AstrBot 是机器人框架。一个 QQ 账号应选择一个机器人框架，NapCat 负责连接 QQ，框架负责消息处理和插件运行。

## 本地部署

### 环境要求

- Windows 10 或更高版本
- Python 3.12
- Node.js 24
- PowerShell 5.1 或 PowerShell 7

QQ、NapCat、NoneBot 和 AstrBot 属于独立的第三方运行资源。首次启动后，可以在控制台的资源配置页面选择本机已有目录，或使用一键配置向导获取资源。

### 安装开发依赖

在项目根目录执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
npm --prefix admin\frontend ci
npm --prefix admin\desktop ci
```

### 启动桌面端

推荐直接双击项目根目录的 `start-desktop.bat`，也可以在命令行运行：

```bat
start-desktop.bat
```

启动脚本会在前端源码有改动时重新构建面板（否则跳过构建直接启动），然后启动 Electron 桌面端。桌面端会启动本地 FastAPI 管理服务，再加载 React 管理面板。

也可以手动启动桌面端：

```powershell
cd admin\desktop
npm run desktop
```

### 单独启动管理 API

如果只需要调试后端：

```powershell
cd admin
..\.venv\Scripts\python.exe server.py
```

默认管理 API 地址为 `http://127.0.0.1:6700`。桌面端会为当前会话生成本地访问 Token，不建议把 Token 写入代码、日志或提交到 Git。

## 首次配置

1. 启动桌面端并进入资源配置页面。
2. 为 NapCat、NoneBot 或 AstrBot 选择本机目录，或使用一键配置。
3. 进入“QQ 账号”，创建账号并填写 QQ 号、OneBot 端口和可选的 NapCat WebUI 端口。
4. 选择该账号使用的机器人框架。
5. 点击启动，根据日志中的二维码或安全验证完成登录。

资源配置完成后，路径会保存在本机 `data/admin/resources.json`，账号数据库默认位于 `data/admin/bots.db`。这些文件属于本地运行数据，不应上传到 Git。

## FLLBot 插件接入

面板的「插件管理 → FLLBot 插件」会以只读方式发现本机运行的 FLLBot 后端
（自研 QQ 机器人后端，默认监听 `127.0.0.1:6701`，与 NoneBot / AstrBot 并列作为机器人框架）
加载的插件；启停、配置项和 LLM 设置都交给 FLLBot 自己的 WebUI，控制台不再代写。

1. 侧边栏「服务 → FLLBot」选择 FLLBot 目录（含 `pyproject.toml` 与 `fllbot/`），
   面板会自动读取该目录的 `data/admin_token.txt`，不需要手工填令牌。
   推荐放在 `program\FLLBot`；如果仓库在别处，可以用目录联接指过来，避免复制 `.venv` 与 `data/`：

   ```powershell
   cmd /c mklink /J "program\FLLBot" "E:\path\to\FLLBot"
   ```

2. 在「QQ 账号 → 配置 → 机器人框架」里选 FLLBot 并保存（OneBot 端口会自动对齐到 6701），
   回到账号页点「启动」即可拉起 FLLBot；日志在账号页的「实时活动 / 日志」里
3. 回到「插件管理 → FLLBot 插件」即可看到已发现的插件、处理器与说明（只读）
4. 顶部「切换 WebUI」里还有 **FLLBot WebUI**：内嵌打开 FLLBot 自带的 `/ui` 控制台
   （运行状态、连接、插件、日志），令牌同样由管理服务代填

### 把 FLLBot 用作账号的机器人框架

「QQ 账号 → 配置 → 机器人框架」里可以直接选 FLLBot。选中后启动账号会执行
`python -m fllbot run --root <FLLBot 目录> --port <OneBot 端口>`，
NapCat 的反向 WS 自动指向 `ws://127.0.0.1:<端口>/onebot/v11/ws`。

限制：

- FLLBot 目前是单实例：一个进程、一份 `data/`，因此只允许一个账号选择它
- 保存框架时会自动把 OneBot 端口对齐到 FLLBot 的监听端口（默认 6701）；手动改成别的值会被拒绝
- 需要先在「服务 → FLLBot」选好目录并确认 `.venv` 可用，否则启动会直接提示

实现要点：

- 面板不直接跨端口访问 FLLBot（前端 CSP 只放行 6700），而是经管理服务代理
  `/api/fllbot/*`；连接地址与令牌只由管理服务持有（令牌默认取自 FLLBot 目录里的
  `admin_token.txt`），不会回传到页面，插件页也不再提供填写令牌的表单
- 只允许连接回环地址（`127.0.0.1` / `localhost`），避免代理被当成任意 URL 转发器
- 插件页与 NoneBot / AstrBot tab 一致，只做发现：列表、处理器、配置项数量和 README 都来自
  `/api/plugins`，页面上不提供启停与配置入口，需要修改时点「打开 FLLBot WebUI」

## Windows 打包

先完成开发依赖安装，然后执行：

```powershell
cd admin\desktop
npm run dist:win
```

打包流程会：

1. 构建 React 管理面板。
2. 使用 PyInstaller 构建 FastAPI 管理服务。
3. 准备 Python 运行时。
4. 使用 electron-builder 生成 Portable 和 NSIS 安装包。

产物位于项目根目录的 `release/`：

- `QQBot-Desktop-Launcher-Portable.exe`
- `QQBot-Desktop-Launcher-Setup.exe`

打包程序只包含桌面端、管理服务和 Python 运行时。NapCat、NoneBot、AstrBot 等第三方资源会在用户首次配置时单独选择或下载，不会被提交到仓库。

## 项目结构

完整的分层职责、依赖规则和新增功能放置约定见 [项目架构规范](docs/ARCHITECTURE.md)；控制台扩展见 [插件统一框架](docs/PLUGIN_FRAMEWORK.md)。

```text
.
├── admin/
│   ├── backend/       FastAPI 管理服务、账号管理、进程和资源配置
│   ├── frontend/      React/Vite 管理界面
│   └── desktop/       Electron 桌面宿主和 Windows 打包配置
├── docs/               架构规范、插件规范与界面截图
├── scripts/            验证与 Windows 后端打包脚本
├── data/               本地数据库、配置和日志，运行时生成
├── program/            NapCat、NoneBot、AstrBot 等运行资源，运行时生成
├── plugins/            桌面控制台插件（前端页面 + 后端 API），运行时加载
└── release/            Windows 打包产物，运行时生成
```

## 环境变量

常用环境变量如下：

| 变量 | 用途 | 默认值 |
| --- | --- | --- |
| `QQ_BOT_ROOT` | 指定项目或本地运行数据根目录 | 当前项目根目录 |
| `QQ_CONSOLE_HOST` | 管理 API 监听地址 | `127.0.0.1` |
| `QQ_CONSOLE_PORT` | 管理 API 端口 | `6700` |
| `NAPCAT_DIR` | 指定 NapCat 启动目录 | `program\NapCat` |
| `QQ_BOT_PYTHON` | 指定创建 Bot 虚拟环境时使用的 Python | 当前 Python |

默认只监听本机回环地址，不建议直接暴露管理 API 到局域网或公网。

## 开发检查

完整验证命令：

```powershell
.\scripts\verify.ps1
```

该命令会执行架构依赖与插件规范检查、Python 测试和静态检查、前端 lint、类型检查、测试、生产构建和 Electron 检查。架构与接口契约测试随源码维护，持续集成使用同一入口。

## 数据与隐私

- QQ 账号配置、密码回退配置、日志和资源路径只保存在本机数据目录。
- 管理 API 默认绑定 `127.0.0.1`，桌面端通过本地会话 Token 访问。
- 项目不会默认把 QQ 聊天消息上传到远程服务。
- `data/`、`program/`、`release/`、虚拟环境和密钥文件已加入 Git 排除规则。
- 不要提交 QQ 密码、NapCat Token、AstrBot 密码、Cookie 或其他个人凭据。

## 项目定位与限制

这是一个个人维护的 Windows 本地 UI 项目，当前优先服务本地部署和个人使用场景。第三方协议端、机器人框架、登录流程和签名服务由各自项目维护，版本变化可能影响下载、登录或启动结果。

项目许可证见 [LICENSE](LICENSE)。


### 多个 FLLBot 账号

多个 QQ 账号可同时选择 FLLBot，共用一个后端服务与 OneBot 监听端口；每个账号仍拥有独立的 NapCat 登录进程和 WebUI 端口。启动后续账号会复用已有 FLLBot 服务。停止或删除一个账号不影响其他使用中的账号，最后一个账号停止时才关闭共享服务。

“重启账号”只重新连接当前账号；其他账号使用服务期间，“重启框架”会提示先停止其他账号，以免中断共享服务。切换离开 FLLBot 会自动分配独立 OneBot 端口。控制台重启后可重新接管共享服务，并分别恢复各账号运行状态。旧数据库首次升级时会自动备份并迁移端口约束，账号与消息统计保留。
