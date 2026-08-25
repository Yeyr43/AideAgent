"""Tests for AppBootstrap — composition root."""

import asyncio

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from pathlib import Path

from core.kernel.bootstrap import AppBootstrap, BootstrapResult


class TestBootstrapResult:
    def test_dataclass_fields(self, tmp_path):
        result = BootstrapResult(
            config=MagicMock(),
            provider=MagicMock(),
            model_name="gpt-4o",
            tool_registry=MagicMock(),
            mcp_adapter=MagicMock(),
            cmd_registry=MagicMock(),
            ingester=MagicMock(),
            pipeline=MagicMock(),
            kernel=MagicMock(),
            store=MagicMock(),
            errors=[],
        )
        assert result.model_name == "gpt-4o"
        assert result.config is not None
        assert result.provider is not None
        assert result.kernel is not None


class TestAppBootstrap:
    @pytest.mark.asyncio
    async def test_init_returns_bootstrap_result(self, tmp_path):
        """Verify init() returns a valid BootstrapResult with mocked dependencies."""
        aide_root = tmp_path / ".aide"
        aide_root.mkdir(parents=True)
        (aide_root / "agent").mkdir()

        with patch("core.kernel.bootstrap.Config") as mock_cfg, \
             patch("core.kernel.bootstrap.create_provider") as mock_prov, \
             patch("core.kernel.bootstrap.JsonStore") as mock_store, \
             patch("core.kernel.bootstrap.ToolRegistry") as mock_tr, \
             patch("core.kernel.bootstrap.register_builtin_tools"), \
             patch("core.kernel.bootstrap.MCPAdapter") as mock_mcp, \
             patch("core.kernel.bootstrap.CommandRegistry") as mock_cr, \
             patch("core.kernel.bootstrap.ContextPipeline") as mock_pipe, \
             patch("core.kernel.bootstrap.ContextIngester") as mock_ingest, \
             patch("core.kernel.bootstrap.ReflectEngine") as mock_re, \
             patch("core.kernel.bootstrap.SlotRegistry") as mock_sr, \
             patch("core.kernel.bootstrap.PluginHost") as mock_ph, \
             patch("core.kernel.bootstrap.SessionManager") as mock_sm, \
             patch("core.kernel.bootstrap.AgentKernel") as mock_ak:

            # Config mock
            mock_cfg.load.return_value = MagicMock(
                aide_root=aide_root,
                sessions_root=aide_root / "sessions",
                llm=MagicMock(model="gpt-4o", provider="openai"),
            )
            # Provider mock
            mock_prov.return_value = MagicMock()
            # MCP mock
            mock_mcp.return_value = MagicMock()
            mock_mcp.return_value.load_builtin_servers = AsyncMock(return_value=(0, []))
            mock_mcp.return_value.discover_all_tools = AsyncMock(return_value=[])
            mock_mcp.return_value.start_watcher = MagicMock()
            mock_mcp.return_value.connected_servers = []
            # Store mock
            mock_store.return_value = MagicMock()
            mock_store.return_value.start = AsyncMock()
            # Command registry mock
            mock_cr.return_value.list_all.return_value = []
            # Pipeline mock
            mock_pipe.return_value = MagicMock()
            # Kernel mock
            mock_ak.return_value = MagicMock()
            # Other mocks
            mock_ingest.return_value = MagicMock()
            mock_re.return_value = MagicMock()
            mock_sr.return_value = MagicMock()
            mock_sm.return_value = MagicMock()
            mock_ph.return_value = MagicMock()

            result = await AppBootstrap.init()
            assert isinstance(result, BootstrapResult)
            assert result.model_name is not None
            assert result.kernel is not None

    @pytest.mark.asyncio
    async def test_provider_failure_degrades_gracefully(self, tmp_path):
        """If provider creation fails, bootstrap should still succeed with None provider."""
        aide_root = tmp_path / ".aide"
        aide_root.mkdir(parents=True)
        (aide_root / "agent").mkdir()

        with patch("core.kernel.bootstrap.Config") as mock_cfg, \
             patch("core.kernel.bootstrap.create_provider") as mock_prov, \
             patch("core.kernel.bootstrap.JsonStore") as mock_store, \
             patch("core.kernel.bootstrap.ToolRegistry"), \
             patch("core.kernel.bootstrap.register_builtin_tools"), \
             patch("core.kernel.bootstrap.MCPAdapter") as mock_mcp, \
             patch("core.kernel.bootstrap.CommandRegistry"), \
             patch("core.kernel.bootstrap.ContextPipeline"), \
             patch("core.kernel.bootstrap.ContextIngester"), \
             patch("core.kernel.bootstrap.ReflectEngine"), \
             patch("core.kernel.bootstrap.SlotRegistry"), \
             patch("core.kernel.bootstrap.PluginHost"), \
             patch("core.kernel.bootstrap.SessionManager"), \
             patch("core.kernel.bootstrap.AgentKernel"):

            mock_cfg.load.return_value = MagicMock(
                aide_root=aide_root,
                sessions_root=aide_root / "sessions",
                llm=MagicMock(model="unknown-model", provider="openai"),
            )
            mock_prov.side_effect = ValueError("API key missing")
            mock_mcp.return_value = MagicMock()
            mock_mcp.return_value.load_builtin_servers = AsyncMock(return_value=(0, []))
            mock_mcp.return_value.discover_all_tools = AsyncMock(return_value=[])
            mock_mcp.return_value.start_watcher = MagicMock()
            mock_mcp.return_value.connected_servers = []
            mock_store.return_value = MagicMock()
            mock_store.return_value.start = AsyncMock()

            result = await AppBootstrap.init()
            assert isinstance(result, BootstrapResult)
            assert result.provider is None
            assert result.model_name == "未配置"


class TestReloadProviderConnectionClose:
    """reload_provider 切换时关闭旧 provider 的持久连接（fire-and-forget）。"""

    @pytest.mark.asyncio
    async def test_old_provider_aclose_called(self):
        from core.config import Config, LLMConfig

        kernel = MagicMock()
        old = MagicMock()
        old.aclose = AsyncMock()
        kernel.provider = old

        config = Config(
            llm=LLMConfig(
                provider="openai", model="gpt-4o",
                base_url="http://localhost:11434/v1", api_key="k",
            ),
        )
        provider, model_name = AppBootstrap.reload_provider(config, kernel)
        assert model_name == "gpt-4o"
        assert provider is not None
        # fire-and-forget 任务在事件循环中执行完毕
        await asyncio.sleep(0)
        old.aclose.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_no_aclose_old_provider_skipped(self):
        from core.config import Config, LLMConfig

        kernel = MagicMock()
        kernel.provider = MagicMock()  # 无 aclose（如测试 mock）
        config = Config(
            llm=LLMConfig(
                provider="openai", model="gpt-4o",
                base_url="http://localhost:11434/v1", api_key="k",
            ),
        )
        provider, _ = AppBootstrap.reload_provider(config, kernel)
        assert provider is not None
