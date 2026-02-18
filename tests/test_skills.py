"""Tests for skill discovery, loading, tool, and system prompt integration."""

from __future__ import annotations

import pytest
from pathlib import Path

from arara.config.skills import discover_skills, load_skill
from arara.tools.skills import UseSkillTool


@pytest.fixture
def skills_dir(tmp_path):
    """Create a skills directory with sample skills."""
    skills = tmp_path / "skills"
    skills.mkdir()

    # Skill with frontmatter
    skill_a = skills / "docker-helper"
    skill_a.mkdir()
    (skill_a / "SKILL.md").write_text(
        "---\nname: Docker Helper\ndescription: Helps manage Docker containers\n---\n"
        "## Instructions\n\nWhen asked about Docker, check running containers first.\n"
    )

    # Skill with minimal frontmatter
    skill_b = skills / "git-workflow"
    skill_b.mkdir()
    (skill_b / "SKILL.md").write_text(
        "---\nname: Git Workflow\ndescription: Follows conventional commits\n---\n"
        "Use conventional commit format.\n"
    )

    return str(skills)


@pytest.fixture
def empty_skills_dir(tmp_path):
    skills = tmp_path / "skills"
    skills.mkdir()
    return str(skills)


@pytest.fixture
def kb_with_skills(tmp_path):
    """Create a kb directory with _skills/ subdirectory containing sample skills."""
    kb = tmp_path / "kb"
    kb.mkdir()
    skills = kb / "_skills"
    skills.mkdir()

    skill_a = skills / "docker-helper"
    skill_a.mkdir()
    (skill_a / "SKILL.md").write_text(
        "---\nname: Docker Helper\ndescription: Helps manage Docker containers\n---\n"
        "## Instructions\n\nWhen asked about Docker, check running containers first.\n"
    )

    skill_b = skills / "git-workflow"
    skill_b.mkdir()
    (skill_b / "SKILL.md").write_text(
        "---\nname: Git Workflow\ndescription: Follows conventional commits\n---\n"
        "Use conventional commit format.\n"
    )

    return str(kb)


# ---------------------------------------------------------------------------
# Skill discovery
# ---------------------------------------------------------------------------


class TestDiscoverSkills:
    def test_discovers_skills(self, skills_dir):
        skills = discover_skills(skills_dir)
        assert len(skills) == 2
        names = {s["name"] for s in skills}
        assert "Docker Helper" in names
        assert "Git Workflow" in names

    def test_includes_descriptions(self, skills_dir):
        skills = discover_skills(skills_dir)
        docker = next(s for s in skills if s["name"] == "Docker Helper")
        assert docker["description"] == "Helps manage Docker containers"

    def test_includes_path(self, skills_dir):
        skills = discover_skills(skills_dir)
        for s in skills:
            assert s["path"].endswith("SKILL.md")
            assert Path(s["path"]).exists()

    def test_empty_directory(self, empty_skills_dir):
        assert discover_skills(empty_skills_dir) == []

    def test_nonexistent_directory(self):
        assert discover_skills("/nonexistent/path") == []

    def test_skips_dirs_without_skill_md(self, tmp_path):
        skills = tmp_path / "skills"
        skills.mkdir()
        (skills / "not-a-skill").mkdir()
        (skills / "not-a-skill" / "README.md").write_text("Not a skill")
        assert discover_skills(str(skills)) == []

    def test_skips_files_not_dirs(self, tmp_path):
        skills = tmp_path / "skills"
        skills.mkdir()
        (skills / "loose-file.md").write_text("Not a skill dir")
        assert discover_skills(str(skills)) == []

    def test_skill_without_frontmatter(self, tmp_path):
        skills = tmp_path / "skills"
        skills.mkdir()
        skill = skills / "bare"
        skill.mkdir()
        (skill / "SKILL.md").write_text("Just plain text, no frontmatter.\n")
        result = discover_skills(str(skills))
        assert len(result) == 1
        assert result[0]["name"] == "bare"  # Falls back to dir name


# ---------------------------------------------------------------------------
# Load skill
# ---------------------------------------------------------------------------


class TestLoadSkill:
    def test_loads_body(self, skills_dir):
        skills = discover_skills(skills_dir)
        docker = next(s for s in skills if s["name"] == "Docker Helper")
        body = load_skill(docker["path"])
        assert "check running containers" in body
        assert "---" not in body  # Frontmatter stripped

    def test_loads_skill_without_frontmatter(self, tmp_path):
        skill_file = tmp_path / "SKILL.md"
        skill_file.write_text("Plain text content.")
        body = load_skill(str(skill_file))
        assert body == "Plain text content."

    def test_not_found(self):
        with pytest.raises(FileNotFoundError):
            load_skill("/nonexistent/SKILL.md")


# ---------------------------------------------------------------------------
# UseSkillTool
# ---------------------------------------------------------------------------


class TestUseSkillTool:
    async def test_returns_skill_body(self, kb_with_skills):
        tool = UseSkillTool(kb_path=kb_with_skills)
        result = await tool.execute(skill_name="Docker Helper")
        assert "## Skill: Docker Helper" in result
        assert "check running containers" in result

    async def test_case_insensitive_match(self, kb_with_skills):
        tool = UseSkillTool(kb_path=kb_with_skills)
        result = await tool.execute(skill_name="docker helper")
        assert "## Skill: Docker Helper" in result

    async def test_skill_not_found(self, kb_with_skills):
        tool = UseSkillTool(kb_path=kb_with_skills)
        result = await tool.execute(skill_name="Nonexistent Skill")
        assert "not found" in result
        assert "Docker Helper" in result  # Lists available skills

    async def test_no_skills_configured(self, tmp_path):
        kb = tmp_path / "empty_kb"
        kb.mkdir()
        tool = UseSkillTool(kb_path=str(kb))
        result = await tool.execute(skill_name="anything")
        assert "not found" in result
        assert "No skills are configured" in result


# ---------------------------------------------------------------------------
# System prompt integration
# ---------------------------------------------------------------------------


class TestSystemPromptSkills:
    def test_prompt_includes_skills_from_kb_path(self, tmp_path):
        import arara.agent.system_prompt as sp

        sp._core_prompt_cache = None

        config = tmp_path / "config"
        data = tmp_path / "data"
        kb = tmp_path / "kb"

        from arara.config.user_config import ensure_user_dirs

        ensure_user_dirs(str(data), str(config), 1, knowledge_paths={1: str(kb)})

        # Add a skill to kb/_skills
        skill_dir = kb / "_skills" / "test-skill"
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(
            "---\nname: Test Skill\ndescription: A test skill\n---\nDo the thing.\n"
        )

        prompt = sp.build_system_prompt(1, str(config), kb_path=str(kb))
        assert "Available Skills" in prompt
        assert "Test Skill" in prompt
        assert "A test skill" in prompt
        assert "use_skill" in prompt

    def test_prompt_without_skills(self, tmp_path):
        import arara.agent.system_prompt as sp

        sp._core_prompt_cache = None

        config = tmp_path / "config"
        data = tmp_path / "data"
        kb = tmp_path / "kb"

        from arara.config.user_config import ensure_user_dirs

        ensure_user_dirs(str(data), str(config), 1, knowledge_paths={1: str(kb)})

        prompt = sp.build_system_prompt(1, str(config), kb_path=str(kb))
        # Default skills (task-manager) are seeded, so Available Skills appears
        assert "Available Skills" in prompt
        assert "task-manager" in prompt

    def test_prompt_without_kb_path_falls_back(self, tmp_path):
        """When kb_path is None, falls back to config_path/user_id/skills."""
        import arara.agent.system_prompt as sp

        sp._core_prompt_cache = None

        config = tmp_path / "config"
        data = tmp_path / "data"
        kb = tmp_path / "kb"

        from arara.config.user_config import ensure_user_dirs

        ensure_user_dirs(str(data), str(config), 1, knowledge_paths={1: str(kb)})

        # Add skill in old location for fallback test
        skill_dir = config / "1" / "skills"
        skill_dir.mkdir(parents=True, exist_ok=True)
        old_skill = skill_dir / "old-skill"
        old_skill.mkdir()
        (old_skill / "SKILL.md").write_text(
            "---\nname: Old Skill\ndescription: Legacy location\n---\nOld instructions.\n"
        )

        prompt = sp.build_system_prompt(1, str(config))
        assert "Old Skill" in prompt


class TestCorePromptContent:
    def test_prompt_covers_all_tools(self, tmp_path):
        import arara.agent.system_prompt as sp

        sp._core_prompt_cache = None

        config = tmp_path / "config"
        data = tmp_path / "data"

        from arara.config.user_config import ensure_user_dirs

        ensure_user_dirs(str(data), str(config), 1, knowledge_paths={1: str(tmp_path / "kb")})

        prompt = sp.build_system_prompt(1, str(config))

        # Core identity
        assert "Arara" in prompt

        # Tools
        assert "bash" in prompt
        assert "read_file" in prompt
        assert "write_file" in prompt
        assert "web_search" in prompt
        assert "create_note" in prompt
        assert "search_knowledge" in prompt
        assert "link_notes" in prompt
        assert "google_calendar" in prompt
        assert "create_routine" in prompt
        assert "use_skill" in prompt

        # Tasks
        assert "type: task" in prompt
        assert "backlog" in prompt

        # Events
        assert "type: event" in prompt

        # Routines
        assert "cron" in prompt
        assert "relative" in prompt

        # Context
        assert "Current date/time" in prompt
