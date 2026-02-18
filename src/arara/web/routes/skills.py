"""Skills page routes — CRUD for per-user skills."""

from __future__ import annotations

import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse

import arara.config as config_module
from arara.config.skills import discover_skills, load_skill
from arara.config.user_config import get_user_kb_path
from arara.web import templates
from arara.web.deps import get_current_user

router = APIRouter(prefix="/skills")


def _get_skills_dir(user_id: int) -> Path | None:
    """Resolve the _skills directory for a user."""
    cfg = config_module._app_config
    if cfg is None or not cfg.knowledge_paths:
        return None
    try:
        kb_path = get_user_kb_path(cfg.knowledge_paths, user_id)
    except KeyError:
        return None
    return Path(kb_path) / "_skills"


@router.get("", response_class=HTMLResponse)
async def skills_page(request: Request, user_id: int = Depends(get_current_user)):
    skills_dir = _get_skills_dir(user_id)
    skills = []
    if skills_dir and skills_dir.is_dir():
        for s in discover_skills(str(skills_dir)):
            s["body"] = load_skill(s["path"])
            skills.append(s)

    return templates.TemplateResponse("skills.html", {
        "request": request,
        "skills": skills,
        "page": "skills",
    })


@router.post("")
async def create_skill(
    request: Request,
    name: str = Form(...),
    description: str = Form(""),
    body: str = Form(""),
    user_id: int = Depends(get_current_user),
):
    skills_dir = _get_skills_dir(user_id)
    if skills_dir is None:
        return templates.TemplateResponse("skills.html", {
            "request": request,
            "skills": [],
            "page": "skills",
            "error": "No knowledge base configured.",
        })

    # Create skill directory and SKILL.md
    slug = name.lower().replace(" ", "-")
    skill_dir = skills_dir / slug
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n{body}\n"
    )

    # Reload and return
    skills = []
    for s in discover_skills(str(skills_dir)):
        s["body"] = load_skill(s["path"])
        skills.append(s)

    return templates.TemplateResponse("skills.html", {
        "request": request,
        "skills": skills,
        "page": "skills",
        "saved": True,
    })


@router.put("/{name}")
async def update_skill(
    name: str,
    request: Request,
    user_id: int = Depends(get_current_user),
):
    skills_dir = _get_skills_dir(user_id)
    if skills_dir is None:
        return HTMLResponse("No knowledge base configured.", status_code=400)

    form = await request.form()
    description = form.get("description", "")
    body = form.get("body", "")

    # Find existing skill directory by matching name
    skill_path = _find_skill_dir(skills_dir, name)
    if skill_path is None:
        return HTMLResponse("Skill not found.", status_code=404)

    (skill_path / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n{body}\n"
    )

    skills = []
    for s in discover_skills(str(skills_dir)):
        s["body"] = load_skill(s["path"])
        skills.append(s)

    return templates.TemplateResponse("skills.html", {
        "request": request,
        "skills": skills,
        "page": "skills",
        "saved": True,
    })


@router.delete("/{name}")
async def delete_skill(
    name: str,
    request: Request,
    user_id: int = Depends(get_current_user),
):
    skills_dir = _get_skills_dir(user_id)
    if skills_dir is None:
        return HTMLResponse("No knowledge base configured.", status_code=400)

    skill_path = _find_skill_dir(skills_dir, name)
    if skill_path is not None:
        shutil.rmtree(skill_path)

    skills = []
    if skills_dir.is_dir():
        for s in discover_skills(str(skills_dir)):
            s["body"] = load_skill(s["path"])
            skills.append(s)

    return templates.TemplateResponse("skills.html", {
        "request": request,
        "skills": skills,
        "page": "skills",
    })


def _find_skill_dir(skills_dir: Path, skill_name: str) -> Path | None:
    """Find a skill's directory by its frontmatter name."""
    for s in discover_skills(str(skills_dir)):
        if s["name"] == skill_name:
            return Path(s["path"]).parent
    return None
