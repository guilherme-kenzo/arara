---
name: task-manager
description: >-
  Manage tasks as markdown files in the knowledge base. Use whenever the user wants to
  create, list, update, complete, or otherwise manage tasks. Triggers include "add a task",
  "what's on my plate", "mark X as done", "show my tasks", "I need to do X", "block task",
  "cancel task", or any reference to task status, due dates, or prioritization.
---

# Task Manager

Manage tasks stored as markdown notes in the `Tasks/` directory of the knowledge base.
Each task is a markdown file with structured frontmatter and a freeform body.

## Task Format

Every task file follows this structure:

```markdown
---
type: task
title: "Title of the task"
status: backlog
due: 2026-03-15
---

Description, context, links to related notes, acceptance criteria, etc.
```

### Frontmatter Fields

| Field    | Required | Description                                                                 |
|----------|----------|-----------------------------------------------------------------------------|
| `type`   | Yes      | Always `task`                                                               |
| `title`  | Yes      | Short, descriptive title                                                    |
| `status` | Yes      | One of: `backlog`, `todo`, `in_progress`, `blocked`, `done`, `cancelled`    |
| `due`    | No       | ISO 8601 date (e.g. `2026-03-15`). Omit if no deadline.                    |

### Status Lifecycle

```
backlog → todo → in_progress → done
                      ↓          ↑
                   blocked ──────┘

Any status → cancelled
```

- **backlog** — Captured but not yet planned. Default for new tasks.
- **todo** — Planned and ready to start.
- **in_progress** — Actively being worked on.
- **blocked** — Work is stalled; the body should explain why.
- **done** — Completed.
- **cancelled** — No longer needed.

### Body Content

The body is freeform markdown. Use it for:

- Description and context
- Acceptance criteria or subtask checklists (`- [ ] subtask`)
- Links to related notes (`[[Related Note]]` or `[link](path)`)
- Blockers, dependencies, or relevant references
- Any other information useful to the task

---

## Operations

### Creating a Task

Use `create_note` with `extra_frontmatter` to set task-specific fields:

- **category**: `"Tasks"`
- **tags**: relevant tags for the task
- **extra_frontmatter**: `{"type": "task", "status": "backlog"}` plus `due` if applicable

Always start tasks in `backlog` unless the user explicitly requests otherwise.

Example — user says *"Add a task to refactor the auth module, due next Friday"*:

```
create_note(
  title="Refactor the auth module",
  content="Refactor the authentication module to support OAuth2 flows.",
  tags=["backend"],
  category="Tasks",
  extra_frontmatter={
    "type": "task",
    "status": "backlog",
    "due": "2026-02-27"
  }
)
```

### Listing Tasks

Use `list_notes` with filters to answer queries about tasks:

| User intent                        | Filter                                                  |
|------------------------------------|---------------------------------------------------------|
| "What am I working on?"           | `note_type="task"`, `status="in_progress"`              |
| "What's blocked?"                 | `note_type="task"`, `status="blocked"`                  |
| "Show my backlog"                 | `note_type="task"`, `status="backlog"`                  |
| "Show all active tasks"           | `note_type="task"` (exclude done/cancelled manually)    |
| "What's done?"                    | `note_type="task"`, `status="done"`                     |

Note: there is no date-range filter — "due this week" requires listing all tasks and
checking `due` dates from the results.

When presenting tasks, include: title, status, and due date (if set). For brief overviews,
omit the body. Offer to show details if relevant.

### Updating a Task

Use `edit_note` with `note_name` and `frontmatter_updates` to modify any frontmatter field,
or `content` to replace the body.

**Status transitions:**

```
edit_note(
  note_name="refactor-the-auth-module",
  frontmatter_updates={"status": "in_progress"}
)
```

**Common updates:**

| Action              | Change                                            |
|---------------------|---------------------------------------------------|
| Start working       | `status: "todo"` → `"in_progress"`                |
| Mark blocked        | `status: "in_progress"` → `"blocked"`, explain why in body |
| Unblock             | `status: "blocked"` → `"in_progress"`, update body |
| Complete            | `status` → `"done"`                               |
| Cancel              | `status` → `"cancelled"`                          |
| Change due date     | Update `due` field                                |
| Add context         | Append to body                                    |

When marking a task **blocked**, always add a note in the body explaining the blocker.
When marking a task **done** or **cancelled**, you may append a brief summary of outcome or reason.

### Completing a Task

Use `edit_note` to set `status: done`:

```
edit_note(
  note_name="refactor-the-auth-module",
  frontmatter_updates={"status": "done"}
)
```

If the user provides a completion note, also update the body:

```
edit_note(
  note_name="refactor-the-auth-module",
  content="...existing content...\n\n## Outcome\nCompleted — switched to OAuth2 with PKCE.",
  frontmatter_updates={"status": "done"}
)
```

---

## Behavior Guidelines

1. **Always start tasks in `backlog`** unless the user explicitly asks for a different status.
2. **Respect the lifecycle** — don't skip statuses without reason, but allow it if the user asks (e.g., "add this and start working on it now" → create with `in_progress`).
3. **Be proactive about due dates** — if the user mentions a timeframe ("by Friday", "end of month"), convert it to an ISO date.
4. **Confirm destructive actions** — before cancelling a task or overwriting significant body content, confirm with the user.
5. **Keep titles concise** — aim for clear, actionable titles under ~60 characters.
6. **Link related tasks** — when the user mentions a task depends on or relates to another, add markdown links in the body.
7. **Summarize when listing** — when showing multiple tasks, present a clean summary; offer details on request.
