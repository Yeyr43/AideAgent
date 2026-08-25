"""Plugin Example — Aide 插件编写示例（开发者参考 + agent 调用指南）。

这是一个"教学型"插件：同时演示 Aide 原生插件（aide.plugin.json）的
三类注册能力，注释即文档，供开发者照抄改造：

  ① 工具（register_tool）              → LLM 通过 Function Calling 调用的能力
  ② 命令（register_command）           → 用户在输入框敲 // 触发的命令
  ③ 上下文提供者（register_context_provider）→ 注入 LLM system prompt 的提示

目录结构（~/.aide/plugins/plugin-example/）：
  aide.plugin.json    # 插件清单（id / name / version / entry）
  __init__.py         # define_plugin 注册入口（本文件）

加载后可用：
  //plugin                              查看所有插件的工具
  //plugin plugin-example               查看本插件的工具
  //plugin-example:example              命令（友好名别名 //example）
  //plugin-example:example_hello name=x 手动调用工具（自动注册的命令）
"""

from core.plugins.sdk import define_plugin
from core.plugins.contract import PluginAPI
from core.tools import ToolDefinition
from core.commands import CommandDefinition


# ── ① 工具 —— LLM 通过 Function Calling 调用的能力 ────────────────
# 工具 = 一个 JSON schema + 一个 async execute 函数。注册后：
#   - 出现在 Tools Prompt，LLM 自动决定何时调用
#   - 自动注册 //plugin-example:example_hello 命令（可手动调用）
#   - 也可用统一调用器 //plugin plugin-example example_hello ... 调用

EXAMPLE_TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "name": {
            "type": "string",
            "description": "要打招呼的名字",
        },
    },
    "required": ["name"],
}


async def example_hello(arguments: dict) -> str:
    """工具的 execute：接收参数字典，返回文本结果喂回 LLM。"""
    name = arguments.get("name", "World")
    return f"Hello, {name}! 👋 来自示例插件 plugin-example 的工具。"


# ── ② 命令 —— 用户在输入框敲 // 触发的命令 ────────────────────────
# 注册后自动加命名空间前缀 //plugin-example:example，并注册友好名
# 别名 //example（多个插件抢同名裸名时先注册者优先，命名空间不受影响）。

async def example_command(app, args: str) -> str:
    """命令 handler：接收 CommandContext(app) 与参数文本，返回展示文本。"""
    name = args.strip() or "World"
    return (
        f"## 你好，{name}！👋\n\n"
        f"这是 **plugin-example** 的命令。\n\n"
        f"**手动调用本插件工具的方式**：\n"
        f"- 工具命令：`//plugin-example:example_hello name=xxx`\n"
        f"- 统一调用器：`//plugin plugin-example example_hello name=xxx`\n"
        f"- LLM 自动：在对话里描述需求，由 Function Calling 触发\n\n"
        f"卸载：`/plugin unload plugin-example`"
    )


# ── ③ 上下文提供者 —— 向主 agent 注入"如何调用插件"的指南 ─────────
# provide() 每轮被调用，返回文本按相关性评分注入 system prompt。
# 指南让 agent 知道插件可自动/手动调用，能主动帮用户使用插件。

PLUGIN_CALL_GUIDE = (
    "【插件调用指南】Aide 插件工具既可被 LLM 经 Function Calling 自动调用，"
    "也可手动调用：\n"
    "- `//plugin`：列出所有插件的工具\n"
    "- `//plugin <插件ID> <工具> [参数]`：调用指定工具（参数支持 key=value 或 JSON）\n"
    "- `//<插件ID>:<工具>`：插件工具自动注册的快捷命令\n"
    "- 插件命令有友好名别名：`//<命令名>`（冲突时先注册者优先）\n"
    "- 当前示例插件 plugin-example：工具 example_hello、命令 example"
)


class PluginExampleGuide:
    """上下文提供者：把插件调用指南注入 agent 上下文。"""

    async def provide(self, user_msg: str, session_dir) -> str:
        return PLUGIN_CALL_GUIDE


@define_plugin("plugin-example")
def register(api: PluginAPI) -> None:
    # ① 工具
    api.register_tool(ToolDefinition(
        name="example_hello",
        description="向指定名字打招呼（示例插件工具，演示工具注册）",
        parameters=EXAMPLE_TOOL_SCHEMA,
        execute=example_hello,
    ))

    # ② 命令（自动加 //plugin-example: 前缀 + 友好名别名 //example）
    api.register_command(CommandDefinition(
        name="example",
        description="示例插件的问候命令（演示命令注册；/plugin unload 可卸载）",
        handler=example_command,
    ))

    # ③ 上下文提供者（指导 agent 如何调用插件）
    api.register_context_provider(PluginExampleGuide())
