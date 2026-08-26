"""run_shell — 执行 Shell 命令。

安全限制：超时上限 60s，输出上限 6000 字符（展示开头，模型自行 grep/head/tail），无命令白名单（Soul 软引导）。
Windows 用系统 shell（cmd.exe），macOS/Linux 用 sh。

输出策略：重复行压缩 → 保留开头给模型看结构 → 元信息告知总量让模型自行精准查询。
实现：asyncio.create_subprocess_shell（原生异步子进程），超时时 kill 进程树——
避免 to_thread 的 subprocess.run 在外层 wait_for 取消后线程仍跑、命令进程后台残留。
"""

import asyncio
import logging
import os
import subprocess as _subprocess
from pathlib import Path

from core.locale import t
from core.setup import aide_dir
from .definition import ToolDefinition
from core.platform import IS_WINDOWS
from core.tools.truncation import truncate_output

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 30      # 默认超时（秒）
MAX_TIMEOUT = 60           # 超时硬上限（秒）
MAX_OUTPUT_CHARS = 6000    # 输出字符硬上限（展示开头，超出部分由模型自行 grep/head/tail）
_REPEAT_THRESHOLD = 5      # 连续重复行压缩阈值

# shell 输出统一 UTF-8：Windows 通过 _child_env() + chcp 65001 强制子进程输出 UTF-8，
# Aide 统一按 UTF-8 解码。修复中文系统 GBK 管道下 Python 脚本 print(emoji) 崩溃
# （UnicodeEncodeError: 'gbk' codec can't encode '❌'）。
_SHELL_ENCODING = "utf-8"


def _child_env() -> dict | None:
    """子进程环境：Windows 强制 Python 子进程 UTF-8 输出（PEP 540）。

    管道 stdout 下 Python 用 ANSI 代码页（中文系统 GBK），emoji 无法编码直接崩溃。
    PYTHONUTF8=1 使子进程 stdout/stderr 统一 UTF-8；Unix 本就 UTF-8，返回 None 继承。
    """
    if not IS_WINDOWS:
        return None
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _windows_utf8_prefix(command: str) -> str:
    """Windows 下让 cmd 内置命令（dir/type 等）也输出 UTF-8。

    cmd.exe 内置命令输出按控制台代码页编码；chcp 65001 统一为 UTF-8，
    与 Python 子进程（PYTHONUTF8）一致，Aide 才能统一按 UTF-8 解码。
    """
    if not IS_WINDOWS:
        return command
    return f"chcp 65001 >nul & {command}"


def _workspace_dir() -> Path:
    """模型生成文件的工作目录（~/.aide/workspace/）——避免在主目录/系统目录乱建。"""
    ws = aide_dir() / "workspace"
    ws.mkdir(parents=True, exist_ok=True)
    return ws


def _resolve_cwd(cwd: str) -> Path:
    """解析 cwd 参数；未传时默认工作目录。~ 前缀展开，非法路径回退工作目录。"""
    if not cwd:
        return _workspace_dir()
    path = Path(cwd).expanduser()
    if path.is_dir():
        return path
    return _workspace_dir()


def _compress_repeats(text: str, threshold: int = _REPEAT_THRESHOLD) -> str:
    """压缩连续重复行，节省上下文。

    Lines repeated >= threshold times in a row are collapsed:
    "error" × 30 → "error\\n…（以上重复 30 次）"
    """
    if not text or threshold <= 0:
        return text

    # 统一换行符：Windows cmd.exe 输出 \r\n，split 后每行末尾残留 \r
    text = text.replace("\r\n", "\n")

    lines = text.split("\n")
    if len(lines) < threshold:
        return text

    result: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        count = 1
        while i + count < len(lines) and lines[i + count] == line:
            count += 1
        if count >= threshold:
            result.append(line)
            result.append(f"…（以上重复 {count} 次）")
        else:
            result.extend(lines[i : i + count])
        i += count

    return "\n".join(result)


def _shell_hint() -> str:
    """告诉 LLM 该用什么 shell 语法（当前语言）。"""
    key = "tool.run_shell.win_hint" if IS_WINDOWS else "tool.run_shell.nix_hint"
    return t(key)


async def _run_shell_process(command: str, timeout: float,
                             encoding: str,
                             env: dict | None = None,
                             cwd: Path | None = None) -> tuple[int, str] | None:
    """原生异步执行 shell 命令，超时 kill 进程树。

    Args:
        command: shell 命令
        timeout: 超时秒数
        encoding: 输出解码编码（统一 UTF-8）
        env: 子进程环境变量（Windows 注入 PYTHONUTF8）
        cwd: 工作目录（默认 ~/.aide/workspace/，避免相对路径落在主目录）

    Returns:
        (exit_code, output) — 成功/正常结束
        None — 超时（进程树已被 kill）
    """
    kwargs = dict(
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=env,
        cwd=cwd,
    )
    if IS_WINDOWS:
        # CREATE_NEW_PROCESS_GROUP：taskkill /T 才能杀整棵进程树
        kwargs["creationflags"] = _subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True  # 独立进程组，超时 killpg

    proc = await asyncio.create_subprocess_shell(command, **kwargs)
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        await _kill_process_tree(proc)
        return None

    output = (
        (stdout or b"").decode(encoding, errors="replace")
        + (stderr or b"").decode(encoding, errors="replace")
    ).strip()
    return (proc.returncode or 0, output)


async def _kill_process_tree(proc) -> None:
    """超时后强制终止整棵进程树（shell 及其子进程）。"""
    if IS_WINDOWS:
        try:
            await asyncio.to_thread(
                _subprocess.run,
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                capture_output=True, timeout=5,
            )
        except Exception:
            pass
    else:
        try:
            import os as _os
            import signal
            _os.killpg(_os.getpgid(proc.pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
    try:
        proc.kill()
    except ProcessLookupError:
        pass
    try:
        await proc.wait()
    except Exception:
        pass


async def execute(arguments: dict) -> str:
    """异步执行 shell 命令（asyncio.create_subprocess_shell）。

    Args:
        arguments: {"command": str, "timeout": int (可选)}

    Returns:
        命令输出（stdout + stderr 合并），或超时/错误描述
    """
    command = arguments.get("command", "").strip()
    if not command:
        return t("tool.run_shell.empty_command")

    timeout = arguments.get("timeout", DEFAULT_TIMEOUT)
    if not isinstance(timeout, (int, float)) or timeout <= 0:
        timeout = DEFAULT_TIMEOUT
    timeout = min(timeout, MAX_TIMEOUT)

    # ── 工作目录：显式 cwd 或默认 ~/.aide/workspace/（避免相对路径落在主目录）──
    cwd = _resolve_cwd(arguments.get("cwd", ""))

    # ── Windows 强制 UTF-8：chcp 65001（cmd 内置命令）+ PYTHONUTF8（Python 子进程）──
    command = _windows_utf8_prefix(command)

    try:
        result = await _run_shell_process(
            command, timeout, _SHELL_ENCODING, env=_child_env(), cwd=cwd,
        )
    except Exception as e:
        logger.warning("run_shell exception: %s", e, exc_info=True)
        return t("tool.run_shell.failed", e=e)

    if result is None:
        return t("tool.run_shell.timeout", timeout=timeout, command=command)

    exit_code, output = result

    # ── 重复行压缩 ──
    output = _compress_repeats(output)

    # ── 输出截断：保留首尾（错误信息常在结尾，只留开头会让模型盲试再试）──
    if len(output) > MAX_OUTPUT_CHARS:
        line_count = output.count("\n") + 1
        output = truncate_output(
            output, MAX_OUTPUT_CHARS,
            label=(f"输出过长（{line_count} 行，{len(output)} 字符），"
                   "用 head/tail/grep 缩小范围"),
        )

    # 头部带工作目录，让模型知道相对路径解析基座（少踩"文件写哪了"的坑）
    cwd_line = t("tool.run_shell.cwd", cwd=cwd)
    if output:
        header = t("tool.run_shell.exit_code", code=exit_code) + "\n" + cwd_line
    else:
        header = t("tool.run_shell.exit_code_no_output", code=exit_code) + "\n" + cwd_line
    return header + "\n" + output if output else header


# ── JSON Schema ───────────────────────────────────────────────────

schema = {
    "type": "object",
    "properties": {
        "command": {
            "type": "string",
            "description": f"要执行的 shell 命令。{_shell_hint()}",
        },
        "timeout": {
            "type": "number",
            "description": f"命令超时秒数（默认 {DEFAULT_TIMEOUT}s，1~30s 生效，>30 被外层硬超时掐断）",
        },
        "cwd": {
            "type": "string",
            "description": "工作目录（绝对路径，~ 可展开）。默认 ~/.aide/workspace/；"
                           "相对路径按工作目录解析。生成的文件请放在工作目录内，"
                           "不要在用户主目录（如 C:\\Users\\xxx）或系统根目录直接新建。",
        },
    },
    "required": ["command"],
}


definition = ToolDefinition(
    name="run_shell",
    description=t("tool_desc.run_shell"),
    parameters=schema,
    execute=execute,
)
