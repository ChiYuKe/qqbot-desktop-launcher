# DeepSeek Harness WebUI · 开发说明

> 插件标识：`deepseek-harness-webui`。本文件面向维护者，用户使用说明放在根目录 README.md。

## 文件职责

- `plugin.json`：插件头信息的唯一来源；维护 id、名称、版本、作者、分类和入口。
- `settings.json`：声明配置字段，添加或修改字段时同步更新 README 的配置表。
- `backend/__init__.py`：可选后端入口，只负责 setup 与注册清理。
- `backend/routes.py`：可选接口定义；复杂逻辑继续放在 backend 下按功能拆分。
- `frontend/index.js`：可选页面注册；使用宿主 React 和 props.api。
- `assets/`：可选 CSS、图标与字体；CSS 必须限定当前插件作用域。
- `CHANGELOG.md`：记录对用户有影响的行为、配置和兼容性变化。

未选择的能力不会生成对应代码目录。需要添加能力时，建立目录并修改 plugin.json 的入口声明。

## 文件头约定

Python 入口用模块文档字符串、JavaScript/CSS 用块注释，写明 `Plugin: deepseek-harness-webui`、入口或职责以及清单位置。
版本、作者、依赖等可变信息统一维护在 plugin.json 和 README 中，不在每个文件重复填写。

## 接口与资源约定

路由使用相对路径，宿主统一加上 `/api/plugins/deepseek-harness-webui`；辅助模块使用相对导入。
启动线程、订阅事件或创建子进程后立即登记 `context.on_cleanup()`。前端全局资源在 dispose 中释放，组件资源通过 useEffect 清理。
配置从宿主读取，数据放 `context.data_dir`，临时文件不要放源码目录。

## 开发检查

在宿主根目录运行：

```powershell
.venv/Scripts/python.exe scripts/manage_plugins.py check deepseek-harness-webui
.venv/Scripts/python.exe scripts/check_architecture.py
```

修改后验证启用、打开页面或调用接口、配置保存、停用、再次启用，并检查有没有残留任务。
发布前更新 plugin.json 的版本及 CHANGELOG。复制、安装和升级均以整个插件文件夹为单位；保留宿主中已有的数据和配置。
