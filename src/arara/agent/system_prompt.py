from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from arara.config.user_config import get_instructions, get_persona
from arara.config.skills import discover_skills

_CORE_PROMPT_PATH = Path(__file__).parent / "prompts" / "core.md"
_core_prompt_cache: str | None = None


def _get_core_prompt() -> str:
    global _core_prompt_cache
    if _core_prompt_cache is None:
        _core_prompt_cache = _CORE_PROMPT_PATH.read_text().strip()
    return _core_prompt_cache


def build_system_prompt(user_id: int, config_path: str, kb_path: str | None = None) -> str:
    """Assemble the full system prompt from core template + user config."""
    parts = [_get_core_prompt()]

    persona = get_persona(config_path, user_id)
    if persona.strip():
        parts.append(f"## Persona\n{persona.strip()}")

    instructions = get_instructions(config_path, user_id)
    if instructions.strip():
        parts.append(f"## Instructions\n{instructions.strip()}")

    # Discover and list skills from kb_path/_skills
    if kb_path:
        skills_dir = str(Path(kb_path) / "_skills")
    else:
        skills_dir = str(Path(config_path) / str(user_id) / "skills")
    skills = discover_skills(skills_dir)
    if skills:
        skill_lines = [f"- **{s['name']}**: {s['description']}" for s in skills]
        parts.append("## Available Skills\n"
                     "Use the `use_skill` tool to load full instructions for any skill.\n\n"
                     + "\n".join(skill_lines))

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    parts.append(f"## Context\nCurrent date/time: {now}")

    return "\n\n".join(parts)
