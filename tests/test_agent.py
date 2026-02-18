import pytest
import yaml

from arara.config import load_models_config, load_app_config, ModelConfig
from arara.agent.factory import create_model_adaptor, create_agent, _builtin_tools
from arara.agent.system_prompt import build_system_prompt
from arara.config.user_config import ensure_user_dirs


@pytest.fixture(autouse=True)
def _clean_globals():
    import arara.config as cfg
    import arara.agent.factory as factory
    cfg._models_config = []
    cfg._app_config = None
    factory._builtin_tools = []
    yield
    cfg._models_config = []
    cfg._app_config = None
    factory._builtin_tools = []


@pytest.fixture
def setup_config(tmp_path, monkeypatch):
    """Set up models.yaml and config.yaml pointing to tmp dirs."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-key")

    models_data = {
        "models": [
            {
                "name": "test-sonnet",
                "provider": "anthropic",
                "model": "claude-sonnet-4-5-20250929",
                "api_key": "${ANTHROPIC_API_KEY}",
            },
            {
                "name": "test-ollama",
                "provider": "ollama",
                "model": "llama3",
                "host": "http://localhost:11434",
            },
        ]
    }
    models_path = tmp_path / "models.yaml"
    models_path.write_text(yaml.dump(models_data))

    data_dir = tmp_path / "data"
    config_dir = tmp_path / "config"
    data_dir.mkdir()
    config_dir.mkdir()

    kb_dir = tmp_path / "kb"
    config_data = {
        "roles": {
            "main": "test-sonnet",
            "evaluator": "test-ollama",
            "search": "test-sonnet",
            "linker": "test-ollama",
        },
        "paths": {
            "data_base": str(data_dir),
            "config": str(config_dir),
            "database": str(data_dir / "test.db"),
        },
        "knowledge_paths": {
            1: str(kb_dir / "1"),
            42: str(kb_dir / "42"),
        },
    }
    config_path = tmp_path / "config.yaml"
    config_path.write_text(yaml.dump(config_data))

    load_models_config(models_path)
    load_app_config(config_path)
    return tmp_path


class TestCreateModelAdaptor:
    def test_anthropic_adaptor(self, monkeypatch):
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
        cfg = ModelConfig(name="x", provider="anthropic", model="claude-test", api_key="sk-test")
        adaptor = create_model_adaptor(cfg)
        assert adaptor.__class__.__name__ == "AnthropicAdaptor"

    def test_ollama_adaptor(self):
        pytest.importorskip("ollama")
        cfg = ModelConfig(name="x", provider="ollama", model="llama3", host="http://localhost:11434")
        adaptor = create_model_adaptor(cfg)
        assert adaptor.__class__.__name__ == "OllamaAdaptor"

    def test_unknown_provider_raises(self):
        cfg = ModelConfig(name="x", provider="unknown", model="m")
        with pytest.raises(ValueError, match="Unknown provider"):
            create_model_adaptor(cfg)


class TestCreateAgent:
    def test_creates_agent_for_main_role(self, setup_config):
        agent, messages = create_agent(user_id=1, role="main")
        assert agent.name == "arara-main"
        assert len(messages) == 1
        assert "[System]" in messages[0].content

    def test_creates_agent_with_custom_prompt(self, setup_config):
        agent, messages = create_agent(user_id=1, role="main", system_prompt="Custom prompt")
        assert "Custom prompt" in messages[0].content

    def test_creates_agent_with_custom_tools(self, setup_config):
        from agent_loop import Tool
        from pydantic import BaseModel

        class DummyInput(BaseModel):
            x: str

        class DummyTool(Tool):
            name = "dummy"
            description = "test"
            input_model = DummyInput

            async def execute(self, x: str) -> str:
                return x

        agent, _ = create_agent(user_id=1, role="main", tools=[DummyTool()])
        assert len(agent.tools) == 1
        assert agent.tools[0].name == "dummy"

    def test_ensures_user_dirs(self, setup_config, tmp_path):
        import arara.config as cfg
        create_agent(user_id=42, role="main")
        from pathlib import Path
        kb = cfg._app_config.knowledge_paths[42]
        assert Path(kb).is_dir()

    def test_raises_without_config(self):
        with pytest.raises(RuntimeError, match="App config not loaded"):
            create_agent(user_id=1)


class TestBuildSystemPrompt:
    def test_includes_persona_and_instructions(self, setup_config):
        import arara.config as cfg
        ensure_user_dirs(cfg._app_config.paths.data_base, cfg._app_config.paths.config, 1, knowledge_paths=cfg._app_config.knowledge_paths)
        prompt = build_system_prompt(1, cfg._app_config.paths.config)
        assert "Arara" in prompt
        assert "Context" in prompt
