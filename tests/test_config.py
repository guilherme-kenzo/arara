import os
from pathlib import Path

import pytest
import yaml

from arara.config import (
    _resolve_env_vars,
    load_app_config,
    load_models_config,
    get_model_config,
    get_model_for_role,
)

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def _clean_globals():
    """Reset module-level state between tests."""
    import arara.config as cfg
    cfg._models_config = []
    cfg._app_config = None
    yield
    cfg._models_config = []
    cfg._app_config = None


@pytest.fixture
def models_yaml(tmp_path):
    data = {
        "models": [
            {
                "name": "test-model",
                "provider": "anthropic",
                "model": "claude-test",
                "api_key": "${TEST_API_KEY}",
            },
            {
                "name": "local-model",
                "provider": "ollama",
                "model": "llama3",
                "host": "http://localhost:11434",
            },
        ]
    }
    p = tmp_path / "models.yaml"
    p.write_text(yaml.dump(data))
    return p


@pytest.fixture
def config_yaml(tmp_path):
    data = {
        "roles": {
            "main": "test-model",
            "evaluator": "local-model",
            "search": "test-model",
            "linker": "local-model",
        },
        "telegram": {"allowed_user_ids": [123]},
        "paths": {
            "data_base": "./data",
            "config": "./config",
            "database": "./data/test.db",
        },
        "redis": {"url": "redis://localhost:6379/0"},
        "whisper": {"mode": "local"},
    }
    p = tmp_path / "config.yaml"
    p.write_text(yaml.dump(data))
    return p


class TestEnvVarResolution:
    def test_resolves_set_env_var(self, monkeypatch):
        monkeypatch.setenv("MY_KEY", "secret123")
        assert _resolve_env_vars("${MY_KEY}") == "secret123"

    def test_unset_env_var_returns_none(self, monkeypatch):
        monkeypatch.delenv("NONEXISTENT_VAR", raising=False)
        assert _resolve_env_vars("${NONEXISTENT_VAR}") is None

    def test_partial_env_var_in_string(self, monkeypatch):
        monkeypatch.setenv("HOST", "localhost")
        assert _resolve_env_vars("http://${HOST}:8080") == "http://localhost:8080"

    def test_no_env_var_passthrough(self):
        assert _resolve_env_vars("plain-string") == "plain-string"


class TestLoadModelsConfig:
    def test_loads_models(self, models_yaml, monkeypatch):
        monkeypatch.setenv("TEST_API_KEY", "sk-test")
        models = load_models_config(models_yaml)
        assert len(models) == 2
        assert models[0].name == "test-model"
        assert models[0].api_key == "sk-test"

    def test_unset_api_key_becomes_none(self, models_yaml, monkeypatch):
        monkeypatch.delenv("TEST_API_KEY", raising=False)
        models = load_models_config(models_yaml)
        assert models[0].api_key is None

    def test_host_preserved(self, models_yaml, monkeypatch):
        monkeypatch.delenv("TEST_API_KEY", raising=False)
        models = load_models_config(models_yaml)
        assert models[1].host == "http://localhost:11434"


class TestLoadAppConfig:
    def test_loads_config(self, config_yaml):
        cfg = load_app_config(config_yaml)
        assert cfg.roles.main == "test-model"
        assert cfg.telegram.allowed_user_ids == [123]
        assert cfg.whisper.mode == "local"

    def test_resolves_env_vars_in_app_config(self, tmp_path, monkeypatch):
        monkeypatch.setenv("MY_REDIS", "redis://custom:6379/1")
        data = {
            "roles": {
                "main": "m",
                "evaluator": "m",
                "search": "m",
                "linker": "m",
            },
            "redis": {"url": "${MY_REDIS}"},
        }
        p = tmp_path / "config.yaml"
        p.write_text(yaml.dump(data))
        cfg = load_app_config(p)
        assert cfg.redis.url == "redis://custom:6379/1"


class TestModelLookup:
    def test_get_model_config(self, models_yaml, monkeypatch):
        monkeypatch.setenv("TEST_API_KEY", "sk-test")
        load_models_config(models_yaml)
        m = get_model_config("test-model")
        assert m.provider == "anthropic"

    def test_get_model_config_not_found(self, models_yaml, monkeypatch):
        monkeypatch.setenv("TEST_API_KEY", "sk-test")
        load_models_config(models_yaml)
        with pytest.raises(KeyError, match="nope"):
            get_model_config("nope")


class TestRoleResolution:
    def test_get_model_for_role(self, models_yaml, config_yaml, monkeypatch):
        monkeypatch.setenv("TEST_API_KEY", "sk-test")
        load_models_config(models_yaml)
        load_app_config(config_yaml)
        m = get_model_for_role("main")
        assert m.name == "test-model"

    def test_get_model_for_role_evaluator(self, models_yaml, config_yaml, monkeypatch):
        monkeypatch.setenv("TEST_API_KEY", "sk-test")
        load_models_config(models_yaml)
        load_app_config(config_yaml)
        m = get_model_for_role("evaluator")
        assert m.name == "local-model"

    def test_unknown_role_raises(self, config_yaml):
        load_app_config(config_yaml)
        with pytest.raises(KeyError, match="Unknown role"):
            get_model_for_role("nonexistent")

    def test_no_app_config_raises(self):
        with pytest.raises(RuntimeError, match="App config not loaded"):
            get_model_for_role("main")
