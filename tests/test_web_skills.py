"""Tests for web skills CRUD routes."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient

from arara.web import create_app


@pytest.fixture
def skills_kb(tmp_path):
    """Create a kb directory with _skills/ and a sample skill."""
    kb = tmp_path / "kb"
    skills = kb / "_skills"
    skills.mkdir(parents=True)

    skill_dir = skills / "docker-helper"
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_text(
        "---\nname: Docker Helper\ndescription: Helps with Docker\n---\n"
        "Check running containers first.\n"
    )
    return kb


@pytest.fixture
def app(skills_kb):
    """Create a FastAPI app with mocked auth and config."""
    application = create_app()

    # Override auth dependency to always return user_id=1
    from arara.web.deps import get_current_user

    async def fake_user():
        return 1

    application.dependency_overrides[get_current_user] = fake_user
    return application


@pytest.fixture
async def client(app, skills_kb):
    """Async HTTP client with mocked config."""
    import arara.config as config_module
    from unittest.mock import MagicMock

    mock_config = MagicMock()
    mock_config.knowledge_paths = {1: str(skills_kb)}

    with patch.object(config_module, "_app_config", mock_config):
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as c:
            yield c


class TestSkillsPage:
    async def test_list_skills(self, client):
        resp = await client.get("/skills")
        assert resp.status_code == 200
        assert "Docker Helper" in resp.text

    async def test_create_skill(self, client, skills_kb):
        resp = await client.post(
            "/skills",
            data={"name": "New Skill", "description": "A new one", "body": "Do stuff."},
        )
        assert resp.status_code == 200
        assert "New Skill" in resp.text

        # Verify file was created
        skill_file = skills_kb / "_skills" / "new-skill" / "SKILL.md"
        assert skill_file.exists()
        content = skill_file.read_text()
        assert "New Skill" in content
        assert "Do stuff." in content

    async def test_update_skill(self, client, skills_kb):
        resp = await client.put(
            "/skills/Docker Helper",
            data={"description": "Updated desc", "body": "Updated instructions."},
        )
        assert resp.status_code == 200

        # Verify file was updated
        skill_file = skills_kb / "_skills" / "docker-helper" / "SKILL.md"
        content = skill_file.read_text()
        assert "Updated desc" in content
        assert "Updated instructions." in content

    async def test_delete_skill(self, client, skills_kb):
        resp = await client.request("DELETE", "/skills/Docker Helper")
        assert resp.status_code == 200

        # Verify directory was removed
        assert not (skills_kb / "_skills" / "docker-helper").exists()

    async def test_empty_skills_page(self, client, skills_kb):
        """Page renders when no skills exist."""
        import shutil
        # Remove all skills
        for child in (skills_kb / "_skills").iterdir():
            if child.is_dir():
                shutil.rmtree(child)

        resp = await client.get("/skills")
        assert resp.status_code == 200
        assert "No skills configured" in resp.text


class TestSkillsAuth:
    async def test_unauthenticated_redirects(self, skills_kb):
        """Without auth override, requests redirect to /login."""
        app = create_app()
        # Do NOT override auth dependency
        import arara.config as config_module
        from unittest.mock import MagicMock

        mock_config = MagicMock()
        mock_config.knowledge_paths = {1: str(skills_kb)}

        with patch.object(config_module, "_app_config", mock_config):
            async with AsyncClient(
                transport=ASGITransport(app=app),
                base_url="http://test",
                follow_redirects=False,
            ) as c:
                resp = await c.get("/skills")
                assert resp.status_code == 303
                assert resp.headers["location"] == "/login"
