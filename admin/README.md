# QQBot Desktop Launcher

QQBot Desktop Launcher 是一个面向 QQ Bot 的本地桌面启动与管理端，当前以 NoneBot2 为主要运行框架，兼容 NapCat 作为 QQ 协议端，并通过适配器边界为后续接入其他协议端保留扩展空间。桌面端采用 Electron + React/Vite + FastAPI 的分层架构；Electron 负责窗口、桌面生命周期和管理 API 的启动，账号管理、NapCat/OneBot 进程、日志、事件和数据持久化由 FastAPI 后端负责。

```text
React/Vite
    │ HTTP + WebSocket
Electron 桌面宿主
    │ 本地管理 API
FastAPI API
    │
BotService → BotManager → NapCatAdapter / OneBotAdapter
    │              │
SQLite Repository  EventBus → 日志与实时界面
```

## 后端目录

```text
backend/
├── api/          兼容现有 /api/* 接口
├── adapter/      NapCat、OneBot、子进程适配器
├── database/     SQLite 数据仓储与 bots.json 一次性迁移
├── domain/       Bot 模型和领域错误
├── event/        实时事件总线
├── manager/      Bot 生命周期编排
├── plugin/       插件注册边界
├── service/      业务用例
└── websocket/    /ws/events 实时推送
```

当前协议适配器是本地 NapCat + NoneBot/OneBot v11；以后增加其他协议时只需要新增 Adapter，并由 BotManager 编排，不需要改 React 页面。

## 启动前端

```powershell
cd admin/frontend
npm install
npm run dev
```

## 启动管理 API

```powershell
cd ..
..\.venv\Scripts\python.exe -m uvicorn server:app --host 127.0.0.1 --port 6700
```

也可以双击项目根目录的 `start-desktop.bat`（或在命令行运行它），它会按需构建前端并启动桌面程序；Electron 会复用已经运行的 6700 端口 API，不会重复启动管理服务。

当前 UI 不预置任何假账号。点击“新建账号”填写真实名称、QQ 号和端口后，配置会保存到 `data/admin/bots.db`，并自动生成该实例的独立启动脚本；之后即可在面板中启动、停止和重启。已有 `data/admin/bots.json` 会在首次启动时自动迁移。

点击 Bot 的“启动”时，管理器会先启动本机 NapCat，再启动 NoneBot。默认 NapCat 路径为 `program\NapCat\app\NapCat.44498.Shell\NapCatWinBootMain.exe`；如果安装位置不同，可设置环境变量 `NAPCAT_DIR` 指向包含 `NapCatWinBootMain.exe` 的目录。

设置 → 常规中的“退出时保留 Bot 进程”（默认开启）控制控制台退出时的行为：开启时 AstrBot 与 NapCat 继续在后台运行，下次启动控制台会通过端口探测自动接管；关闭时退出会一并停止这些进程。插件启动的子进程（如 DSH WebUI）始终会在退出时清理。


### 多个 FLLBot 账号

多个 QQ 账号可同时选择 FLLBot，共用一个后端服务与 OneBot 监听端口；每个账号仍拥有独立的 NapCat 登录进程和 WebUI 端口。启动后续账号会复用已有 FLLBot 服务。停止或删除一个账号不影响其他使用中的账号，最后一个账号停止时才关闭共享服务。

“重启账号”只重新连接当前账号；其他账号使用服务期间，“重启框架”会提示先停止其他账号，以免中断共享服务。切换离开 FLLBot 会自动分配独立 OneBot 端口。控制台重启后可重新接管共享服务，并分别恢复各账号运行状态。旧数据库首次升级时会自动备份并迁移端口约束，账号与消息统计保留。

### 官方 QQBot

从左上角「切换 WebUI → 官方 QQBot WebUI」进入工作区，也可在「服务 → 官方 QQBot」点击「打开 WebUI」。在工作区的「接入凭证」保存 AppID 和 AppSecret，再到「连接状态」点击「启动」。请在 QQ 机器人开放平台的「开发设置」确认事件订阅使用 WebSocket。如果启用了 IP 白名单，请添加运行本机控制台所使用的公网出口 IP。[QQ 官方事件订阅文档](https://bot.q.qq.com/wiki/develop/api-v2/dev-prepare/interface-framework/event-emit.html)

服务使用正式环境网关，订阅单聊和群聊 @ 事件。「运行日志」显示本次管理服务最近 200 条 QQ 网关、服务和插件记录，可搜索、按级别筛选并暂停自动滚动。收到消息后，日志记录 QQ 提供的群聊和发送者信息、正文预览及附件数量。名称缺失时显示 OpenID，正文预览最多显示 4000 字符。日志保存在内存中。AppSecret 在 Windows 上使用当前用户的 DPAPI 保护。管理 API 退出时连接会关闭，凭证会保留供下次手动启动。

在「插件管理」启用「在线检测」后，单聊发送 `/ping`，或在群里 @ 机器人并发送 `/ping`，即可验证收发。启用「命令帮助」后，`/help` 会列出当前启用的命令。插件默认关闭，开关更改即时生效并保存在本机。管理页会显示插件最近一次运行结果。

「Git 推送通知」是 Webhook 插件：在卡片中配置 GitHub Webhook 密钥、接收群 OpenID 和可选仓库筛选，然后在 GitHub 仓库 Webhooks 中设置 `https://你的公网域名/webhooks/official-qqbot/github`，Content type 选择 `application/json`，事件选择 `push`。管理服务默认只监听本机地址，需要由 HTTPS 反向代理或隧道转发到该地址。群 OpenID 可从运行日志中的 `group_openid` 获取（不是 QQ 群号）；Webhook 密钥在 Windows 上使用当前用户的 DPAPI 保护。GitHub compare 链接受 QQ 消息 URL 白名单设置影响。

官方 QQBot 群主动推送能力由 QQ 开放平台控制，接口政策或群设置不允许时，Webhook 会显示发送失败；插件不会绕过平台限制。[QQ 官方发送消息文档](https://github.com/tencent-connect/bot-docs/blob/main/docs/develop/api-v2/server-inter/message/send-receive/send.md)

官方 QQBot 插件在 `backend/domain/official_qqbot_plugins.py` 注册。命令插件使用回复处理函数；Webhook 插件另外在 `backend/api/official_qqbot_webhook.py` 注册公开回调路由，并在 `OfficialQQBotService` 中处理配置和投递。
