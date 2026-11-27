# 开发模板

`console-plugin/` 是控制台插件包的标准源模板，不作为运行插件扫描。

通过 `scripts/manage_plugins.py create <id> --name <名称> --template full|backend|frontend|settings` 生成插件，不要直接复制含占位符的文件。
文件以 `.tmpl` 结尾，生成时去掉该后缀。清单由生成工具根据所选能力填写，用户文档、开发文档和代码文件头均替换为当前插件标识。
