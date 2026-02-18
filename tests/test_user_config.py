from pathlib import Path

import pytest

from arara.config.user_config import (
    ensure_user_dirs,
    get_allowlist,
    get_instructions,
    get_persona,
    get_user_kb_path,
    get_user_workspace_path,
)


def _kb_paths(tmp_path, user_id):
    return {user_id: str(tmp_path / "data" / str(user_id) / "knowledge")}


class TestEnsureUserDirs:
    def test_creates_directory_structure(self, tmp_path):
        data = tmp_path / "data"
        config = tmp_path / "config"
        ensure_user_dirs(str(data), str(config), 42, knowledge_paths=_kb_paths(tmp_path, 42))

        assert (data / "42" / "knowledge").is_dir()
        assert (data / "42" / "workspace").is_dir()
        assert (data / "42" / "knowledge" / "_skills").is_dir()

    def test_copies_default_templates(self, tmp_path):
        data = tmp_path / "data"
        config = tmp_path / "config"
        ensure_user_dirs(str(data), str(config), 42, knowledge_paths=_kb_paths(tmp_path, 42))

        assert (config / "42" / "PERSONA.md").exists()
        assert (config / "42" / "INSTRUCTIONS.md").exists()
        assert (config / "42" / "allowlist.txt").exists()

    def test_does_not_overwrite_existing_files(self, tmp_path):
        data = tmp_path / "data"
        config = tmp_path / "config"
        kb = _kb_paths(tmp_path, 42)
        ensure_user_dirs(str(data), str(config), 42, knowledge_paths=kb)

        custom = "Custom persona"
        (config / "42" / "PERSONA.md").write_text(custom)

        ensure_user_dirs(str(data), str(config), 42, knowledge_paths=kb)
        assert (config / "42" / "PERSONA.md").read_text() == custom

    def test_idempotent(self, tmp_path):
        data = tmp_path / "data"
        config = tmp_path / "config"
        kb = _kb_paths(tmp_path, 1)
        ensure_user_dirs(str(data), str(config), 1, knowledge_paths=kb)
        ensure_user_dirs(str(data), str(config), 1, knowledge_paths=kb)
        assert (data / "1" / "knowledge").is_dir()

    def test_custom_knowledge_path(self, tmp_path):
        data = tmp_path / "data"
        config = tmp_path / "config"
        custom_kb = tmp_path / "my-vault"
        knowledge_paths = {42: str(custom_kb)}
        ensure_user_dirs(str(data), str(config), 42, knowledge_paths=knowledge_paths)

        assert custom_kb.is_dir()
        assert (custom_kb / "_edge_types.yaml").exists()
        # Workspace still under data_base
        assert (data / "42" / "workspace").is_dir()
        # Default knowledge dir should NOT be created
        assert not (data / "42" / "knowledge").exists()

    def test_missing_knowledge_path_raises(self, tmp_path):
        data = tmp_path / "data"
        config = tmp_path / "config"
        with pytest.raises(KeyError, match="No knowledge_path configured for user 42"):
            ensure_user_dirs(str(data), str(config), 42)


class TestPathHelpers:
    def test_kb_path_configured(self):
        paths = {5: "/mnt/obsidian"}
        assert get_user_kb_path(paths, 5) == "/mnt/obsidian"

    def test_kb_path_missing_raises(self):
        paths = {5: "/mnt/obsidian"}
        with pytest.raises(KeyError, match="No knowledge_path configured for user 99"):
            get_user_kb_path(paths, 99)

    def test_workspace_path(self):
        assert get_user_workspace_path("/data", 5) == str(Path("/data/5/workspace"))


class TestFileReaders:
    def test_get_persona(self, tmp_path):
        data = tmp_path / "data"
        config = tmp_path / "config"
        ensure_user_dirs(str(data), str(config), 1, knowledge_paths=_kb_paths(tmp_path, 1))
        persona = get_persona(str(config), 1)
        assert "Arara" in persona

    def test_get_instructions(self, tmp_path):
        data = tmp_path / "data"
        config = tmp_path / "config"
        ensure_user_dirs(str(data), str(config), 1, knowledge_paths=_kb_paths(tmp_path, 1))
        instructions = get_instructions(str(config), 1)
        assert "knowledge base" in instructions

    def test_get_allowlist(self, tmp_path):
        data = tmp_path / "data"
        config = tmp_path / "config"
        ensure_user_dirs(str(data), str(config), 1, knowledge_paths=_kb_paths(tmp_path, 1))
        patterns = get_allowlist(str(config), 1)
        assert r"^ls(\s.*)?$" in patterns
        assert "^whoami$" in patterns
        assert len(patterns) == 11

    def test_get_allowlist_filters_comments_and_blanks(self, tmp_path):
        data = tmp_path / "data"
        config = tmp_path / "config"
        ensure_user_dirs(str(data), str(config), 1, knowledge_paths=_kb_paths(tmp_path, 1))
        allowlist = config / "1" / "allowlist.txt"
        allowlist.write_text("# comment\n^ls$\n\n  \n^pwd$\n")
        patterns = get_allowlist(str(config), 1)
        assert patterns == ["^ls$", "^pwd$"]
