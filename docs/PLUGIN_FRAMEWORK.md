# 控制台插件统一开发规范（API 1）

本规范适用于本项目 `plugins/` 内的控制台扩展。NoneBot、AstrBot、FLLBot 插件继续使用各自框架的协议，由控制台提供管理入口。

## 新建与校验

在项目根目录运行：

```powershell
.venv/Scripts/python.exe scripts/manage_plugins.py create my-plugin --name "我的插件"
.venv/Scripts/python.exe scripts/manage_plugins.py check
```

第一条生成可直接运行的前后端示例、清单、配置表单及说明文档；已有目录不会被覆盖。第二条检查所有插件的清单和入口文件，不执行插件代码，发现错误时返回非零退出码。可通过命令前的 `--directory 路径` 指定其他插件根目录。

## 一个插件，一个文件夹

```text
plugins/my-plugin/
  plugin.json          # 唯一标识、名称、版本、API 版本和入口
  backend.py           # 可选：setup(context)
  frontend.js          # 可选：注册页面、配置或 WebUI 菜单
  settings.json        # 可选：声明式配置表单
  README.md            # 用途、配置、接口、依赖和清理说明
  helpers.py           # 可选：后端辅助模块，通过 from .helpers import ... 引用
  assets/              # 可选：样式、图标和其他静态资源
```

目录名必须等于 `plugin.json.id`。id 为 1–64 个字母、数字、点、下划线或连字符，以字母或数字开头，不得使用 Windows 保留目录名或以点结尾。不要修改已发布插件的 id，否则原有配置和启停状态不会自动迁移。

所有插件代码与静态资源放在自己的目录；配置由宿主统一保存，运行数据写入 `context.data_dir`。更新插件文件时无需复制运行数据，也不要把账号、令牌等写入插件源码。

## 插件清单

```json
{
  "apiVersion": 1,
  "id": "my-plugin",
  "name": "我的插件",
  "version": "1.0.0",
  "description": "插件的用途",
  "author": "作者",
  "readme": "README.md",
  "backend": "backend.py",
  "frontend": "frontend.js",
  "nav": { "key": "page:my-plugin", "label": "我的插件", "icon": "Puzzle" }
}
```

`id`、`name` 必填，新插件应声明 `apiVersion: 1` 和 `version`。旧清单省略 API 版本时按 1 处理。入口必须是目录内存在的文件，支持子目录，禁止绝对路径和向上跳转。导航 key 固定为 `page:<id>`，避免插件间冲突。没有页面的插件可以省略 `nav`；纯配置插件可以省略前后端入口。

本地发现与 Git 安装使用相同的清单校验。Git 仓库根目录放插件文件，安装后宿主按 id 创建目录。打包版本优先使用用户目录中的同名插件，再使用内置插件。

## 后端统一接口

```python
from fastapi import APIRouter
from backend.plugin import PluginContext


def setup(context: PluginContext) -> None:
    router = APIRouter()

    @router.get("/hello")
    async def hello():
        return {"message": context.get_settings().get("message", "你好")}

    context.include_router(router)
```

宿主自动挂载为 `GET /api/plugins/my-plugin/hello`，并使用控制台会话鉴权。传入的 router 不要再次填写完整 API 前缀。

| 接口 | 用途 |
| --- | --- |
| `context.id` | 当前插件 id |
| `context.directory` | 插件源码目录 |
| `context.data_dir` | 自动创建的 `data/admin/plugins/<id>/` 数据目录 |
| `context.logger` | 带插件名称的日志记录器 |
| `context.get_settings()` | 配置深拷贝，合并 settings.json 中的默认值；`include_defaults=False` 只读取已保存值 |
| `context.save_settings(values)` | 通过宿主持久化配置并通知配置回调 |
| `context.include_router(router)` | 注册当前插件的接口 |
| `context.on_cleanup(callback)` | 注册同步清理函数，按注册的逆序执行 |
| `context.host_state` | 高级扩展：宿主服务状态，访问前检查服务是否存在 |

生命周期约定：

1. 扫描只读取清单，不执行插件代码。
2. 启用时加载隔离的模块包，调用一次同步 `setup(context)`；重复启用不会重复注册接口。路由处理器可以使用 `async`。
3. 保存配置后，宿主调用可选的同步 `on_settings_changed(settings)`。需要响应动态配置的任务在此更新或停止，下次启动读取新值。
4. 停用、移除后刷新或宿主退出时，调用清理函数以及可选同步 `shutdown()`，移除该插件注册的接口及模块缓存。清理函数应能够重复调用。
5. 加载失败时回滚已挂载接口并执行清理，其他插件继续运行。失败插件通过停用再启用重试，避免定时刷新反复执行失败的初始化。

后端辅助模块使用相对导入，避免不同插件的 `helpers.py` 互相覆盖。线程、定时器、事件订阅、子进程必须显式登记清理。初始化失败前已创建的资源也需要释放。

兼容旧插件的同步 `register(app)`，同时存在时优先调用 `setup(context)`。旧插件通过 `app.include_router()` 添加的接口也会在停用时移除；直接修改宿主全局状态、挂载中间件或启动任务的行为由插件自行清理。

## 前端统一接口

宿主提供 `window.React` 与 `window.__QQBOT_PLUGINS__`；原 `window.__DSH_PLUGINS__` 是兼容别名。

```javascript
(function () {
  const host = window.__QQBOT_PLUGINS__
  const removeStyle = host.addStyle('my-plugin', 'assets/style.css')
  host.register({
    id: 'my-plugin',
    pages: {
      'page:my-plugin': function Page(props) {
        return window.React.createElement('h1', null, '我的插件')
      },
    },
    dispose: function () {
      removeStyle()
      // 清理全局事件、定时器等资源；组件自身的副作用使用 useEffect 清理。
    },
  })
})()
```

`host.apiVersion` 为 1。`host.assetUrl(id, path)` 生成静态资源地址，`host.addStyle(id, path)` 添加宿主可回收的样式。插件停用后宿主注销页面、清除入口脚本缓存、移除宿主管理的样式并执行 `dispose()`。

页面从 `props.api(path, options)` 调用管理接口，自动携带令牌；不要自行拼接管理服务的鉴权信息。页面还可使用 `notify`、`navigate`、`refresh` 与运行状态。配置组件、声明式表单和 WebUI 菜单的完整格式见 [插件说明](../plugins/README.md)。

## 管理和更新

插件管理页提供搜索、状态筛选、启停、配置、说明文档和 Git 安装。清单错误显示在列表上方，后端和前端加载错误显示在插件卡片上。修改已加载的后端入口或版本后显示“待重启”；辅助模块更新也应重启管理服务。前端文件更新后刷新控制台页面。

配置保存在 `data/admin/console-plugin-settings.json`，启停状态保存在 `data/admin/console-plugins.json`。停用保留配置和运行数据。

插件在宿主进程中运行。模块命名和配置按 id 隔离，但这不是权限沙箱；安装插件前应确认来源。依赖写进插件 README 并由维护者统一安装，宿主不会自动执行依赖安装命令。
