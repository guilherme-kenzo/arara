"""Agent-loop tool for loading skill instructions."""

from __future__ import annotations

from pydantic import BaseModel

from agent_loop import Tool

from arara.config.skills import discover_skills, load_skill


class UseSkillInput(BaseModel):
    skill_name: str


class UseSkillTool(Tool):
    name = "use_skill"
    description = "Load the full instructions for a skill by name. Use this when you need to follow a skill's detailed instructions."
    input_model = UseSkillInput

    def __init__(self, kb_path: str):
        self._skills_dir = str(__import__("pathlib").Path(kb_path) / "_skills")

    async def execute(self, skill_name: str) -> str:
        skills = discover_skills(self._skills_dir)
        for skill in skills:
            if skill["name"].lower() == skill_name.lower():
                body = load_skill(skill["path"])
                return f"## Skill: {skill['name']}\n\n{body}"

        available = [s["name"] for s in skills]
        if available:
            return f"Skill '{skill_name}' not found. Available skills: {', '.join(available)}"
        return f"Skill '{skill_name}' not found. No skills are configured."
