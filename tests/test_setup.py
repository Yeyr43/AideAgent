"""测试 setup — 目录初始化、冷启动判断。"""

import json
import pytest
from pathlib import Path
from unittest.mock import MagicMock, patch

from core.setup import ensure_aide_root, is_cold_start
from core.locale import t, build_soul, set_locale


class TestEnsureAideRoot:
    """测试目录初始化（幂等）。"""

    def test_creates_directory_tree(self, tmp_path):
        """P5: 首次调用应创建完整目录树（不含 data/ 和 archives/）。"""
        with patch('core.setup.aide_dir', return_value=tmp_path):
            result = ensure_aide_root()
            assert result == tmp_path
            assert (tmp_path / "agent").is_dir()
            assert (tmp_path / "sessions").is_dir()
            assert (tmp_path / "plugins").is_dir()
            assert (tmp_path / "logs").is_dir()
            # P5: data/ 和 archives/ 已移除
            assert not (tmp_path / "agent" / "data").is_dir()
            assert not (tmp_path / "archives").is_dir()

    def test_creates_soul_template(self, tmp_path):
        """应创建 soul.md 模板文件。"""
        set_locale("zh")
        with patch('core.setup.aide_dir', return_value=tmp_path):
            ensure_aide_root()
            soul = tmp_path / "agent" / "soul.md"
            assert soul.exists()
            content = soul.read_text(encoding="utf-8")
            assert "Aide" in content
            assert "本地助手" in content

    def test_creates_prompt_files(self, tmp_path):
        """应创建三个空的 prompt 文件。"""
        with patch('core.setup.aide_dir', return_value=tmp_path):
            ensure_aide_root()
            for fname in ["preferences.md", "workflows.md", "long_term_memory.md"]:
                path = tmp_path / "agent" / fname
                assert path.exists()

    def test_creates_data_json_files(self, tmp_path):
        """P5: 条目 JSON 文件不再创建（改用 .md 文件）。"""
        with patch('core.setup.aide_dir', return_value=tmp_path):
            ensure_aide_root()
            # P5: data/ 目录不存在
            data_dir = tmp_path / "agent" / "data"
            assert not data_dir.exists()
            # P5: .md 文件存在
            agent_dir = tmp_path / "agent"
            assert (agent_dir / "preferences.md").read_text(encoding="utf-8")

    def test_idempotent(self, tmp_path):
        """重复调用不应报错，不覆盖已有文件。"""
        with patch('core.setup.aide_dir', return_value=tmp_path):
            ensure_aide_root()
            # 修改 soul.md
            soul = tmp_path / "agent" / "soul.md"
            soul.write_text("custom soul", encoding="utf-8")
            # 再次调用
            ensure_aide_root()
            assert soul.read_text(encoding="utf-8") == "custom soul"

    def test_legacy_config_migration(self, tmp_path):
        """旧 config.json 存在时自动迁移到 settings.json。"""
        agent_dir = tmp_path / "agent"
        agent_dir.mkdir(parents=True)
        (tmp_path / "config").mkdir()
        legacy = agent_dir / "config.json"
        legacy.write_text('{"llm":{"provider":"ollama"}}', encoding="utf-8")

        with patch('core.setup.aide_dir', return_value=tmp_path):
            ensure_aide_root()
            settings = tmp_path / "config" / "settings.json"
            assert settings.exists()
            data = json.loads(settings.read_text(encoding="utf-8"))
            assert data["llm"]["provider"] == "ollama"


class TestIsColdStart:
    """测试冷启动判断（P5: 基于 soul.md + settings.json）。"""

    def test_no_soul_is_cold_start(self, tmp_path):
        """soul.md 不存在 → 冷启动。"""
        import json
        config_dir = tmp_path / "config"
        config_dir.mkdir(parents=True)
        settings = {"llm": {"provider": "openai", "model": "gpt-4o"}}
        (config_dir / "settings.json").write_text(json.dumps(settings), encoding="utf-8")

        with patch('core.setup.aide_dir', return_value=tmp_path):
            assert is_cold_start() is True

    def test_no_settings_is_cold_start(self, tmp_path):
        """settings.json 不存在 → 冷启动。"""
        agent_dir = tmp_path / "agent"
        agent_dir.mkdir(parents=True)
        (agent_dir / "soul.md").write_text("# Test Soul", encoding="utf-8")

        with patch('core.setup.aide_dir', return_value=tmp_path):
            assert is_cold_start() is True

    def test_no_provider_is_cold_start(self, tmp_path):
        """settings.json 无 provider → 冷启动。"""
        import json
        agent_dir = tmp_path / "agent"
        agent_dir.mkdir(parents=True)
        (agent_dir / "soul.md").write_text("# Test Soul", encoding="utf-8")
        config_dir = tmp_path / "config"
        config_dir.mkdir(parents=True)
        (config_dir / "settings.json").write_text('{"app": {"locale": "zh"}}', encoding="utf-8")

        with patch('core.setup.aide_dir', return_value=tmp_path):
            assert is_cold_start() is True

    def test_fully_configured_not_cold_start(self, tmp_path):
        """soul.md + 有效 settings.json → 非冷启动。"""
        import json
        agent_dir = tmp_path / "agent"
        agent_dir.mkdir(parents=True)
        (agent_dir / "soul.md").write_text("# Test Soul", encoding="utf-8")
        config_dir = tmp_path / "config"
        config_dir.mkdir(parents=True)
        settings = {"llm": {"provider": "openai", "model": "gpt-4o"}}
        (config_dir / "settings.json").write_text(json.dumps(settings), encoding="utf-8")

        with patch('core.setup.aide_dir', return_value=tmp_path):
            assert is_cold_start() is False

    def test_missing_files_is_cold_start(self, tmp_path):
        """条目文件不存在 → 冷启动。"""
        data_dir = tmp_path / "agent" / "data"
        data_dir.mkdir(parents=True)

        with patch('core.setup.aide_dir', return_value=tmp_path):
            assert is_cold_start() is True


class TestInstallBuiltinPlugins:
    """_install_builtin_plugins 的分支容错。"""

    def test_skips_when_templates_missing(self, tmp_path):
        """模板目录不存在 → 静默跳过。"""
        with patch('core.setup.aide_dir', return_value=tmp_path), \
             patch('core.resources.get_resource_path', return_value=tmp_path / "no_templates"):
            ensure_aide_root()  # 不抛

    def test_skips_non_plugin_entries(self, tmp_path):
        """模板目录里的普通文件 / 无 manifest 目录 → 跳过。"""
        templates = tmp_path / "templates"
        templates.mkdir(parents=True)
        (templates / "readme.txt").write_text("x")
        (templates / "noplugin").mkdir()
        with patch('core.setup.aide_dir', return_value=tmp_path), \
             patch('core.resources.get_resource_path', return_value=templates):
            ensure_aide_root()
        assert not (tmp_path / "plugins" / "readme.txt").exists()
        assert not (tmp_path / "plugins" / "noplugin").exists()

    def test_copies_valid_plugin_template(self, tmp_path):
        """有效插件模板（SKILL.md）→ 复制到 plugins/。"""
        templates = tmp_path / "templates"
        plugin_src = templates / "hello"
        (plugin_src / "SKILL.md").mkdir(parents=True)
        (plugin_src / "SKILL.md" / "SKILL.md").write_text("x")
        with patch('core.setup.aide_dir', return_value=tmp_path), \
             patch('core.resources.get_resource_path', return_value=templates):
            ensure_aide_root()
        assert (tmp_path / "plugins" / "hello" / "SKILL.md" / "SKILL.md").exists()

    def test_copytree_oserror_skipped(self, tmp_path):
        """copytree 失败 → 跳过该模板，不中断。"""
        templates = tmp_path / "templates"
        (templates / "p" / "SKILL.md").mkdir(parents=True)
        (templates / "p" / "SKILL.md" / "x.md").write_text("x")
        with patch('core.setup.aide_dir', return_value=tmp_path), \
             patch('core.resources.get_resource_path', return_value=templates), \
             patch('shutil.copytree', side_effect=OSError("disk full")):
            ensure_aide_root()  # 不抛


class TestMigrateLegacyPluginTemplates:
    """内置模板更名迁移：hello-plugin → plugin-example。"""

    def _template_src(self, tmp_path):
        """构造模板目录（含 plugin-example）。"""
        templates = tmp_path / "templates"
        src = templates / "plugin-example"
        src.mkdir(parents=True)
        (src / "aide.plugin.json").write_text('{"id": "plugin-example"}', encoding="utf-8")
        (src / "__init__.py").write_text("x", encoding="utf-8")
        return templates

    def test_removes_legacy_builtin_and_backfills(self, tmp_path):
        """未改动的旧内置 hello-plugin 被移除，新模板可用。"""
        templates = self._template_src(tmp_path)
        legacy = tmp_path / "plugins" / "hello-plugin"
        legacy.mkdir(parents=True)
        (legacy / "aide.plugin.json").write_text('{"id": "hello-plugin"}', encoding="utf-8")

        with patch('core.setup.aide_dir', return_value=tmp_path), \
             patch('core.resources.get_resource_path', return_value=templates):
            ensure_aide_root()

        assert not (tmp_path / "plugins" / "hello-plugin").exists()
        assert (tmp_path / "plugins" / "plugin-example").exists()

    def test_keeps_customized_hello_plugin(self, tmp_path):
        """用户改过 id 的旧目录不删（防误删自建插件）。"""
        templates = self._template_src(tmp_path)
        legacy = tmp_path / "plugins" / "hello-plugin"
        legacy.mkdir(parents=True)
        (legacy / "aide.plugin.json").write_text('{"id": "my-custom"}', encoding="utf-8")

        with patch('core.setup.aide_dir', return_value=tmp_path), \
             patch('core.resources.get_resource_path', return_value=templates):
            ensure_aide_root()

        assert (tmp_path / "plugins" / "hello-plugin").exists()
        assert (tmp_path / "plugins" / "plugin-example").exists()

    def test_idempotent_when_new_template_present(self, tmp_path):
        """plugin-example 已存在 → 迁移不重复安装、不抛错。"""
        templates = self._template_src(tmp_path)
        (tmp_path / "plugins" / "plugin-example").mkdir(parents=True)

        with patch('core.setup.aide_dir', return_value=tmp_path), \
             patch('core.resources.get_resource_path', return_value=templates):
            ensure_aide_root()  # 不抛

        assert (tmp_path / "plugins" / "plugin-example").exists()


class TestPluginExampleTemplate:
    """内置示例模板 plugin-example 可加载并注册三类能力（工具+命令+上下文）。"""

    def test_registers_tool_command_provider(self):
        import importlib.util
        from core.resources import get_resource_path
        from core.plugins.contract import PluginAPI

        path = get_resource_path("core/plugins/templates/plugin-example/__init__.py")
        assert path.exists(), f"模板缺失: {path}"

        api = MagicMock(spec=PluginAPI)
        spec = importlib.util.spec_from_file_location("plugin_example", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        # define_plugin 打上插件 id
        assert getattr(mod.register, "__aide_plugin_id__", "") == "plugin-example"
        mod.register(api)

        tools = [c.args[0] for c in api.register_tool.call_args_list]
        assert any(t.name == "example_hello" for t in tools)
        cmds = [c.args[0] for c in api.register_command.call_args_list]
        assert any(c.name == "example" for c in cmds)
        assert api.register_context_provider.called


class TestSeedMcpConfig:
    """_seed_mcp_config 容错。"""

    def test_copy2_oserror_skipped(self, tmp_path):
        """bundle MCP 配置复制失败 → 静默跳过。"""
        (tmp_path / "mcp").mkdir(exist_ok=True)
        bundled = tmp_path / "bundle"
        (bundled / "mcp").mkdir(parents=True)
        (bundled / "mcp" / "servers.json").write_text("{}", encoding="utf-8")
        with patch('core.setup.aide_dir', return_value=tmp_path), \
             patch('core.resources.get_bundle_dir', return_value=bundled), \
             patch('shutil.copy2', side_effect=OSError):
            ensure_aide_root()  # 不抛

    def test_copies_bundled_config(self, tmp_path):
        """bundle 有默认配置且目标不存在 → 复制。"""
        (tmp_path / "mcp").mkdir(exist_ok=True)
        bundled = tmp_path / "bundle"
        (bundled / "mcp").mkdir(parents=True)
        (bundled / "mcp" / "servers.json").write_text('{"s": []}', encoding="utf-8")
        with patch('core.setup.aide_dir', return_value=tmp_path), \
             patch('core.resources.get_bundle_dir', return_value=bundled):
            ensure_aide_root()
        assert (tmp_path / "mcp" / "servers.json").exists()
