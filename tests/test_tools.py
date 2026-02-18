import sys
import textwrap

import pytest

from arara.tools.bash import BashTool
from arara.tools.file_ops import ReadFileTool, WriteFileTool
from arara.tools.web_search import WebSearchTool
from arara.tools.mcp import connect_mcp_servers, disconnect_mcp_servers_background, _build_server_params
from arara.config import MCPServerConfig
from arara.agent.hooks import PermissionHook
from arara.config.user_config import ensure_user_dirs


class TestBashTool:
    async def test_runs_command(self):
        tool = BashTool()
        result = await tool.execute(command="echo hello")
        assert "hello" in result

    async def test_captures_stderr(self):
        tool = BashTool()
        result = await tool.execute(command="echo err >&2")
        assert "err" in result

    async def test_timeout(self):
        tool = BashTool(timeout=1)
        result = await tool.execute(command="sleep 10")
        assert "timed out" in result

    async def test_truncates_output(self):
        tool = BashTool(max_output_length=20)
        result = await tool.execute(command="python3 -c \"print('x' * 100)\"")
        assert "truncated" in result


class TestReadFileTool:
    async def test_reads_file(self, tmp_path):
        f = tmp_path / "test.txt"
        f.write_text("line1\nline2\nline3\n")
        tool = ReadFileTool(allowed_dirs=[str(tmp_path)])
        result = await tool.execute(file_path=str(f))
        assert "line1" in result
        assert "1\t" in result

    async def test_respects_offset_and_limit(self, tmp_path):
        f = tmp_path / "test.txt"
        f.write_text("\n".join(f"line{i}" for i in range(10)))
        tool = ReadFileTool(allowed_dirs=[str(tmp_path)])
        result = await tool.execute(file_path=str(f), offset=2, limit=3)
        assert "line2" in result
        assert "line4" in result
        assert "line5" not in result

    async def test_denies_outside_allowed_dirs(self, tmp_path):
        tool = ReadFileTool(allowed_dirs=[str(tmp_path / "allowed")])
        result = await tool.execute(file_path="/etc/passwd")
        assert "Access denied" in result

    async def test_file_not_found(self, tmp_path):
        tool = ReadFileTool(allowed_dirs=[str(tmp_path)])
        result = await tool.execute(file_path=str(tmp_path / "nope.txt"))
        assert "not found" in result


class TestWriteFileTool:
    async def test_writes_file(self, tmp_path):
        tool = WriteFileTool(allowed_dirs=[str(tmp_path)])
        path = str(tmp_path / "out.txt")
        result = await tool.execute(file_path=path, content="hello")
        assert "Written" in result
        assert (tmp_path / "out.txt").read_text() == "hello"

    async def test_creates_parent_dirs(self, tmp_path):
        tool = WriteFileTool(allowed_dirs=[str(tmp_path)])
        path = str(tmp_path / "sub" / "dir" / "file.txt")
        await tool.execute(file_path=path, content="nested")
        assert (tmp_path / "sub" / "dir" / "file.txt").read_text() == "nested"

    async def test_denies_outside_allowed_dirs(self, tmp_path):
        tool = WriteFileTool(allowed_dirs=[str(tmp_path / "allowed")])
        result = await tool.execute(file_path="/tmp/evil.txt", content="bad")
        assert "Access denied" in result


class TestPermissionHook:
    @pytest.fixture
    def hook_setup(self, tmp_path):
        data = tmp_path / "data"
        config = tmp_path / "config"
        ensure_user_dirs(str(data), str(config), 1, knowledge_paths={1: str(tmp_path / "kb")})
        return PermissionHook(
            user_id=1,
            chat_id=100,
            config_path=str(config),
        )

    async def test_allows_allowlisted_command(self, hook_setup):
        from types import SimpleNamespace
        event = SimpleNamespace(tool_name="bash", arguments={"command": "ls -la"})
        result = await hook_setup(event)
        assert result is None  # allowed

    async def test_denies_non_allowlisted_without_callback(self, hook_setup):
        from types import SimpleNamespace
        event = SimpleNamespace(tool_name="bash", arguments={"command": "rm -rf /"})
        result = await hook_setup(event)
        assert result["action"] == "skip"
        assert "denied" in result["cached_result"].lower()

    async def test_ignores_non_bash_tools(self, hook_setup):
        from types import SimpleNamespace
        event = SimpleNamespace(tool_name="read_file", arguments={"file_path": "/etc/passwd"})
        result = await hook_setup(event)
        assert result is None

    async def test_approval_callback_allows(self, tmp_path):
        data = tmp_path / "data"
        config = tmp_path / "config"
        ensure_user_dirs(str(data), str(config), 1, knowledge_paths={1: str(tmp_path / "kb")})

        async def approve(chat_id, command):
            return True

        hook = PermissionHook(
            user_id=1,
            chat_id=100,
            config_path=str(config),
            approval_callback=approve,
        )
        from types import SimpleNamespace
        event = SimpleNamespace(tool_name="bash", arguments={"command": "dangerous_cmd"})
        result = await hook(event)
        assert result is None  # approved

    async def test_approval_callback_denies(self, tmp_path):
        data = tmp_path / "data"
        config = tmp_path / "config"
        ensure_user_dirs(str(data), str(config), 1, knowledge_paths={1: str(tmp_path / "kb")})

        async def deny(chat_id, command):
            return False

        hook = PermissionHook(
            user_id=1,
            chat_id=100,
            config_path=str(config),
            approval_callback=deny,
        )
        from types import SimpleNamespace
        event = SimpleNamespace(tool_name="bash", arguments={"command": "dangerous_cmd"})
        result = await hook(event)
        assert result["action"] == "skip"


class TestMCPTools:
    @pytest.fixture
    def mcp_server_script(self, tmp_path):
        """Create a minimal MCP server script for testing."""
        script = tmp_path / "test_mcp_server.py"
        script.write_text(textwrap.dedent("""\
            from mcp.server.fastmcp import FastMCP
            server = FastMCP("test-server")

            @server.tool()
            def greet(name: str) -> str:
                return f"Hello, {name}!"

            if __name__ == "__main__":
                server.run(transport="stdio")
        """))
        return str(script)

    def test_build_server_params(self):
        cfg = MCPServerConfig(name="test", command="python", args=["server.py"])
        params = _build_server_params(cfg)
        assert params.command == "python"
        assert params.args == ["server.py"]

    def test_build_server_params_with_env(self):
        cfg = MCPServerConfig(name="test", command="node", args=[], env={"FOO": "bar"})
        params = _build_server_params(cfg)
        assert params.env == {"FOO": "bar"}

    def test_build_server_params_no_env(self):
        cfg = MCPServerConfig(name="test", command="python", args=[])
        params = _build_server_params(cfg)
        assert params.env is None

    async def test_connect_empty_servers(self):
        tools, connections = await connect_mcp_servers([])
        assert tools == []
        assert connections == []

    async def test_connect_mcp_server(self, mcp_server_script):
        cfg = MCPServerConfig(
            name="test",
            command=sys.executable,
            args=[mcp_server_script],
        )
        tools, connections = await connect_mcp_servers([cfg])
        try:
            assert len(tools) == 1
            assert tools[0].name == "greet"
        finally:
            disconnect_mcp_servers_background(connections)

    async def test_mcp_tool_execution(self, mcp_server_script):
        cfg = MCPServerConfig(
            name="test",
            command=sys.executable,
            args=[mcp_server_script],
        )
        tools, connections = await connect_mcp_servers([cfg])
        try:
            result = await tools[0].execute(name="World")
            assert "Hello, World!" in result
        finally:
            disconnect_mcp_servers_background(connections)

    async def test_connect_skips_bad_server(self, tmp_path):
        bad_script = tmp_path / "bad.py"
        bad_script.write_text("import sys; sys.exit(1)")
        cfg = MCPServerConfig(
            name="bad",
            command=sys.executable,
            args=[str(bad_script)],
            timeout=5.0,
        )
        tools, connections = await connect_mcp_servers([cfg])
        assert tools == []
        assert connections == []
