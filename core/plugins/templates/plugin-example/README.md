# Plugin Example — Aide 插件编写示例

这是一个**教学型**插件：代码注释即文档，演示 Aide 原生插件（`aide.plugin.json`）的三种能力。
拷贝到 `~/.aide/plugins/plugin-example/` 即被自动发现加载。

## 演示的能力

| 能力 | 注册 API | 如何触发 |
|------|---------|----------|
| 工具 | `api.register_tool(ToolDefinition(...))` | LLM Function Calling 自动调用；或 `//plugin-example:example_hello name=x` |
| 命令 | `api.register_command(CommandDefinition(...))` | `//plugin-example:example`（友好名别名 `//example`） |
| 上下文提供者 | `api.register_context_provider(obj)` | 每轮按相关性评分注入 system prompt |

## 如何编写插件

1. 复制本目录到 `~/.aide/plugins/<你的插件名>/`
2. 修改 `aide.plugin.json` 的 `id` / `name` / `version`
3. 在 `__init__.py` 用 `define_plugin("<id>")` 注册工具 / 命令 / 上下文提供者
4. 需要 API key 或系统包时，在 `aide.plugin.json` 声明 `requires`（见 `docs/plugins.md`）
5. 命令行用 `/plugin load <id>` 或 `/plugins` 加载，改文件后 `/plugin reload <id>` 热重载

## 如何调用插件（agent 指南）

插件工具既可被 LLM 经 Function Calling 自动调用，也可手动调用：

```
//plugin                           # 列出所有插件的工具
//plugin <插件ID>                  # 列出该插件的工具
//plugin <插件ID> <工具> [参数]     # 调用工具（参数 key=value 或 JSON）
//<插件ID>:<工具>                   # 插件工具自动注册的快捷命令
//<插件ID>:<命令>                   # 插件命令（另有友好名别名 //<命令名>）
```

完整规范见 `docs/plugins.md`。
