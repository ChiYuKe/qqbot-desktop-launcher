# 项目架构与目录规范

本项目由 Electron 桌面宿主、React 控制台和 FastAPI 管理服务构成。第三方机器人框架与协议端作为独立进程运行，控制台插件通过统一扩展接口接入。

## 系统关系

```mermaid
flowchart LR
    Desktop[Electron 桌面宿主] -->|启动、会话令牌、退出| API[FastAPI 管理服务]
    Desktop -->|加载与本机能力| UI[React 控制台]
    UI -->|HTTP 与 WebSocket| API
    API --> Services[应用服务]
    Services --> Manager[Bot 运行管理]
    Services --> Storage[数据库、配置、事件]
    Manager --> Adapters[进程与协议适配器]
    Adapters --> Runtimes[NapCat / NoneBot / AstrBot / FLLBot]
    Plugins[独立目录插件] -->|SDK 与生命周期| API
    Plugins -->|页面注册| UI
```

桌面宿主负责窗口、托盘、受控本机能力以及管理服务的生命周期。React 通过带会话鉴权的 API 请求执行操作；机器人启动、端口约束、数据持久化和进程管理由后端完成。FLLBot 的令牌与连接信息留在后端，由管理服务代理访问。

## 根目录职责

```text
.
├── admin/
│   ├── server.py             后端可执行入口，保留桌面与打包兼容
│   ├── backend/              Python 管理服务
│   ├── frontend/             React 控制台
│   └── desktop/              Electron 宿主与打包配置
├── plugins/<id>/             一插件一目录，代码与清单放在一起
├── scripts/                  开发、验证、插件生成与打包工具
├── tests/                    Python 回归与架构测试
├── docs/                     架构、插件规范和图片
├── .github/workflows/        持续集成，调用统一验证脚本
├── data/                     运行数据，不入库
├── program/                  第三方运行资源，不入库
├── release/                  打包输出，不入库
└── start-desktop.bat          用户启动入口
```

保持现有 `admin/` 路径，便于启动脚本、桌面资源映射和 PyInstaller 共用入口。源码、运行数据与构建产物各自独立，不把本机生成的脚本、日志或第三方程序放进业务源码目录。

## 后端分层

```text
backend/
  main.py                    应用工厂与路由装配
  bootstrap.py               共享服务创建、启动和退出顺序
  config.py                  路径、环境与现有框架配置兼容
  api/
    routes.py                功能路由聚合，不编写端点实现
    http.py                  会话鉴权、请求标识、CORS 与错误响应
    contracts.py             请求与响应数据模型
    dependencies.py          请求上下文中的应用服务入口
    bots.py                  账号、操作、凭据与框架控制接口
    runtime.py               资源、安装、行为配置、缓存与二维码接口
    plugins.py               机器人插件发现与控制台插件管理
    media.py                 图片传输接口
    stats.py                 消息统计接口
    system.py                健康、会话、诊断、系统信息和日志接口
    fllbot_routes.py          FLLBot 代理接口
  service/                   应用用例、资源安装、媒体读取与代理服务
  manager/                   Bot 生命周期、共享进程、监督和运行状态
  adapter/                   操作系统进程、启动脚本、协议与框架适配
  database/                  SQLite 仓库、统计存储和数据库迁移
  domain/                    领域模型和错误，无上层依赖
  event/                     事件记录、分发与订阅
  security/                  会话、票据和凭据保护
  plugin/                    插件清单、SDK、加载、配置和生命周期
  websocket/                 WebSocket 传输入口
  runtime_compat/            注入第三方 Python 进程的兼容层
```

调用职责：HTTP 接收参数并返回结果，应用服务处理业务用例，manager 协调长期运行的账号与进程，adapter 执行具体的平台操作，database 负责存储。阻塞的文件、网络或进程操作不要直接阻塞 API 事件循环。

依赖方向由 [架构检查工具](../scripts/check_architecture.py) 明确约束：

| 层 | 可以依赖的项目模块（除自身外） |
| --- | --- |
| domain、security | 无 |
| config | security |
| database | domain、config |
| event | config |
| adapter | domain、config、security |
| manager | adapter、database、domain、event、config、security |
| service | manager、adapter、database、domain、event、config、security |
| plugin | domain、config、security |
| api | service、domain、security、config |
| websocket | domain、event、security、config |

`main.py` 与 `bootstrap.py` 是装配入口，可以连接这些层。API 通过 `dependencies.py` 或宿主状态访问已装配的服务，不在请求中重新创建 manager、仓库或插件注册表。

例如，启动脚本由 `adapter/launch_script.py` 统一生成，应用服务与进程适配器都可以调用它；适配器不能为了生成脚本反向导入 `BotService`。当前配置模块仍承接第三方框架的既有配置兼容，新业务流程应放入 service 或 adapter。

## 前端组织

```text
src/
  main.jsx                   浏览器挂载、基础样式、插件运行时暴露
  app/
    App.jsx                  应用状态与页面组装、导航和操作衔接
    AppErrorBoundary.jsx     渲染错误恢复与本机错误记录
    PluginPageShell.jsx      插件页面的统一外壳
  hooks/
    useAppearance.js         外观与偏好状态、持久化和系统主题订阅
    useNotifications.js      通知同步、已读状态与轮询清理
  pages/                     按功能划分的页面与页面内组件
  settings/                  设置页面和声明式配置表单
  components.jsx             现有共享展示组件
  lib/                       API 客户端、插件宿主与独立转换工具
  theme-packages/            主题定义和对应样式
  constants.js               共享常量、默认值与读取兼容
  styles.css / layout.css    基础界面和布局样式
```

依赖由 app 向页面、hooks 和基础工具展开。页面通过 props 接收应用操作；通用工具和 hooks 不导入页面或 app。ESLint 会拒绝这些反向引用。页面内只使用一次的组件留在所在功能文件，确认多个功能都需要后再提取共享组件；不要为了拆文件增加空的转发层。

React 的副作用放在 hook 或组件的 `useEffect` 中，并返回取消订阅、停止轮询等清理函数。主题和通知状态由各自 hook 管理，App 负责把它们连接到页面。HTTP 统一使用 `lib/api.js`，插件通过宿主提供的 API 能力访问后端。

## 桌面宿主和插件

`admin/desktop/main.cjs` 是桌面启动入口，`preload.cjs` 暴露受控桥接能力，`lib/` 按 API 监督、IPC、窗口、托盘、退出、配置和状态拆分。保持渲染页面与操作系统能力的边界，后端业务不要复制进 Electron。

控制台扩展遵循 [插件统一框架规范](PLUGIN_FRAMEWORK.md)。一个插件一个目录，使用稳定 id，配置按 id 隔离，通过 `setup(context)` 注册接口和清理。NoneBot、AstrBot、FLLBot 插件继续使用各自框架协议，不混用控制台 SDK。

## 新增功能时放在哪里

| 需求 | 主要位置 |
| --- | --- |
| 新增账号操作 | `api/bots.py` + `service/bot_service.py`，涉及进程时下沉 manager / adapter |
| 新增资源安装或缓存能力 | `api/runtime.py` + 对应 service |
| 新增持久化字段 | domain 模型 + database 仓库与迁移，补迁移回归 |
| 新增控制台功能插件 | `plugins/<id>/`，使用插件生成工具 |
| 新增页面 | `pages/`，在 app 中组装；复用副作用放 hooks |
| 新增系统窗口或托盘能力 | `desktop/lib/`，通过现有 preload / IPC 边界暴露 |
| 新增接口入参或返回结构 | `api/contracts.py`，保持外部协议兼容 |

Python 文件使用 `snake_case.py`，React 组件导出使用 PascalCase，hooks 使用 `useXxx`，Electron 模块使用现有 `.cjs` 约定。避免另建含义不清的 `common`、`misc` 或通用工具集合。新增文件应先能回答“属于哪一层、负责什么、可以依赖谁”。

## 验证和维护

```powershell
.venv/Scripts/python.exe scripts/check_architecture.py
.venv/Scripts/python.exe scripts/manage_plugins.py check
.\scripts\verify.ps1
```

完整验证会执行后端依赖检查、插件清单检查、Python 测试与静态检查、前端 lint / 类型检查 / 测试 / 构建，以及桌面检查。CI 使用同一脚本。架构测试检查反向依赖，接口契约测试保留重构前的 49 个 HTTP 方法与路径，生命周期和业务回归验证具体行为。

新增边界调整应同步更新检查工具与本文，并说明依赖方向变化的原因。`data/`、`program/`、虚拟环境、生成的构建产物和凭据不提交；测试的预期数据使用合成示例。
