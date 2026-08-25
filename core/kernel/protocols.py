"""Kernel 协议定义 — ExecutorUI 等回调接口。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


class ExecutorUI(Protocol):
    """FC 循环 → UI 层回调接口。UI 层实现此接口，Kernel 零 Textual 依赖。"""

    def on_text_token(self, token: str) -> None: ...
    def on_thinking_token(self, token: str) -> None:
        """深度思考 token（Anthropic extended thinking）。
        UI 层用 dimmed 样式渲染，区分于普通文本。"""
        ...
    def on_text_done(self) -> None: ...
    def on_tool_start(self, tool_name: str, arguments: dict) -> None: ...
    def on_tool_done(self, tool_name: str, result: str) -> None: ...
    def on_tool_error(self, tool_name: str, error: str) -> None: ...
    def on_max_turns(self, rounds: int = 0) -> None: ...
    def on_replace_streamed_text(self, clean_text: str) -> None:
        """XML fallback: 用干净文本替换已流式渲染的带 <invoke> 的文本。"""
        ...


@dataclass
class TokenUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0  # 上下文估算 token 数（状态栏使用）
    context_pct: float = 0.0  # 0.0 ~ 1.0，上下文字窗口使用率


@dataclass
class ChatResult:
    conversation: list[dict] = field(default_factory=list)
    assistant_text: str = ""
    usage: TokenUsage = field(default_factory=TokenUsage)


class NullUI:
    """静默 ExecutorUI — 子 agent 使用，所有回调为空操作。

    delegate 工具派生子 agent 时传入此对象，使子 agent 的流式输出、
    工具调用过程全部静默，不打扰主对话 UI。
    """

    def on_text_token(self, token: str) -> None: ...
    def on_thinking_token(self, token: str) -> None: ...
    def on_text_done(self) -> None: ...
    def on_tool_start(self, tool_name: str, arguments: dict) -> None: ...
    def on_tool_done(self, tool_name: str, result: str) -> None: ...
    def on_tool_error(self, tool_name: str, error: str) -> None: ...
    def on_max_turns(self, rounds: int = 0) -> None: ...
    def on_replace_streamed_text(self, clean_text: str) -> None: ...
