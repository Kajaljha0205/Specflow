"""Task Manager Worker prompts, zero-orphan Validation Agent & Summary-Only UI transformer."""

from __future__ import annotations

import json
import re
from typing import Any

from app.agents.llm_client import BYOKLLMClient
from app.agents.orchestrator import ValidationOutcome

_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*\n?(.*?)\n?\s*```\s*$", re.DOTALL | re.IGNORECASE)
VALID_PRIORITIES = {"Critical", "High", "Medium", "Low"}


def parse_tasks_json(raw: str) -> dict[str, Any] | None:
    cleaned = (raw or "").strip()
    m = _FENCE_RE.match(cleaned)
    if m:
        cleaned = m.group(1).strip()
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def build_summary_view(tasks_payload: dict[str, Any]) -> dict[str, Any]:
    """
    Transform full Epic -> Story -> Task JSON into the Spec's Summary-Only UI view:
    KPI counts + Epics + Stories + rolled-up task count & short summary (NO granular tasks inline).
    """
    issues = tasks_payload.get("issues") or []
    epics_by_id: dict[str, dict[str, Any]] = {}
    stories_by_id: dict[str, dict[str, Any]] = {}
    tasks_by_story: dict[str, list[dict[str, Any]]] = {}

    for item in issues:
        itype = str(item.get("issue_type") or "")
        iid = str(item.get("id") or "")
        if itype == "Epic":
            epics_by_id[iid] = {
                "id": iid,
                "title": str(item.get("summary") or ""),
                "priority": str(item.get("priority") or "High"),
                "stories": [],
                "stories_count": 0,
                "tasks_count": 0,
            }
        elif itype == "Story":
            stories_by_id[iid] = {
                "id": iid,
                "parent_id": str(item.get("parent_id") or ""),
                "title": str(item.get("summary") or ""),
                "priority": str(item.get("priority") or "Medium"),
                "points": item.get("story_points") or 0,
                "labels": list(item.get("labels") or []),
                "tasks_count": 0,
                "task_summary": "",
            }
        elif itype == "Task":
            pid = str(item.get("parent_id") or "")
            tasks_by_story.setdefault(pid, []).append(item)

    total_points = 0
    total_tasks = 0

    for sid, st in stories_by_id.items():
        child_tasks = tasks_by_story.get(sid, [])
        st["tasks_count"] = len(child_tasks)
        total_tasks += len(child_tasks)
        total_points += int(st["points"] or 0)
        preview = ", ".join(str(t.get("summary") or "") for t in child_tasks[:3])
        if len(child_tasks) > 3:
            preview += f" (+{len(child_tasks) - 3} more)"
        st["task_summary"] = (
            f"{len(child_tasks)} tasks: {preview}" if child_tasks else "0 tasks"
        )

        epic = epics_by_id.get(st["parent_id"])
        if epic is not None:
            epic["stories"].append(
                {
                    "id": st["id"],
                    "title": st["title"],
                    "priority": st["priority"],
                    "points": st["points"],
                    "tag": st["labels"][0] if st["labels"] else "Core",
                    "tasks_count": st["tasks_count"],
                    "task_summary": st["task_summary"],
                }
            )
            epic["stories_count"] += 1
            epic["tasks_count"] += st["tasks_count"]

    epic_list = list(epics_by_id.values())
    return {
        "total_epics": len(epic_list),
        "total_stories": len(stories_by_id),
        "total_tasks": total_tasks,
        "total_points": total_points,
        "epics": epic_list,
    }


class TasksStrategy:
    module_name = "tasks"
    json_mode = True

    def build_prompts(
        self,
        *,
        user_prompt: str,
        context: dict[str, Any],
        validation_errors: list[str],
    ) -> tuple[str, str]:
        project_name = context.get("project_name", "Product")
        prd_markdown: str = context.get("prd_markdown", "")
        mockup_screens: list[dict[str, Any]] = context.get("mockup_screens") or []
        mockup_html: str | None = context.get("mockup_html")
        prior_tasks: dict[str, Any] | None = context.get("prior_tasks")

        system_prompt = (
            "You are a Principal Technical Program Manager converting a PRD (and optional HTML Mockup) "
            "into a Jira-ready engineering backlog in STRICT JSON.\n\n"
            "Return ONLY a single valid JSON object with this exact top-level shape:\n"
            "{\n"
            '  "issues": [\n'
            "    {\n"
            '      "id": "EP-1",\n'
            '      "issue_type": "Epic",\n'
            '      "parent_id": "",\n'
            '      "summary": "Concise actionable epic title",\n'
            '      "description": "Concrete scope and engineering details",\n'
            '      "acceptance_criteria": "Measurable done criteria",\n'
            '      "priority": "Critical|High|Medium|Low",\n'
            '      "story_points": null,\n'
            '      "labels": ["Core"]\n'
            "    },\n"
            "    {\n"
            '      "id": "ST-101",\n'
            '      "issue_type": "Story",\n'
            '      "parent_id": "EP-1",\n'
            '      "summary": "Concrete user story",\n'
            '      "description": "Implementation details",\n'
            '      "acceptance_criteria": "Testable acceptance criteria",\n'
            '      "priority": "High",\n'
            '      "story_points": 5,\n'
            '      "labels": ["Frontend"]\n'
            "    },\n"
            "    {\n"
            '      "id": "TK-1001",\n'
            '      "issue_type": "Task",\n'
            '      "parent_id": "ST-101",\n'
            '      "summary": "Granular engineering task",\n'
            '      "description": "Exact component/API/test work",\n'
            '      "acceptance_criteria": "Concrete verification step",\n'
            '      "priority": "High",\n'
            '      "story_points": null,\n'
            '      "labels": ["Frontend"]\n'
            "    }\n"
            "  ]\n"
            "}\n\n"
            "STRICT RULES:\n"
            "1. Create a thorough, real-world sprint-ready backlog: 3–5 Epics, 2–4 Stories per Epic, and 3–4 concrete granular Tasks per Story covering Frontend, Backend, Database/API, Security/Permissions, Analytics/Telemetry, and QA.\n"
            "2. ZERO ORPHANS: Every Story's `parent_id` MUST match an Epic's `id`. Every Task's `parent_id` MUST match a Story's `id`.\n"
            "3. Every issue MUST have specific, actionable `summary`, detailed `description` (naming exact components, endpoints, states, or edge cases), and testable `acceptance_criteria`.\n"
            "4. Assign realistic Fibonacci `story_points` (2, 3, 5, 8) on Stories.\n"
            "5. If HTML Mockup screens are attached, include UI-specific Stories/Tasks labeled `UI • Mockup` explicitly mapping to those screens and interactive controls.\n"
        )

        parts: list[str] = [f"Project: {project_name}"]
        if prd_markdown:
            parts.append(f"Source PRD:\n---\n{prd_markdown[:24000]}\n---")
        if mockup_screens:
            screen_lines = ", ".join(
                f"{s.get('title', s.get('id'))} ({s.get('id')})" for s in mockup_screens
            )
            parts.append(f"Attached HTML Mockup Screens: {screen_lines}")
        if mockup_html:
            parts.append(f"HTML Mockup Reference Snippet:\n---\n{mockup_html[:8000]}\n---")
        if prior_tasks:
            parts.append(
                f"Prior Task Batch JSON to refine:\n---\n{json.dumps(prior_tasks)[:16000]}\n---"
            )
        parts.append(
            f"User Scope / Sprint Instructions:\n{user_prompt or 'Generate a complete Epic -> Story -> Task backlog covering all PRD and UI requirements.'}"
        )

        if validation_errors:
            bullet_errors = "\n".join(f"- {e}" for e in validation_errors)
            parts.append(
                "CRITICAL — Your previous JSON failed validation. Fix EVERY issue below:\n"
                f"{bullet_errors}"
            )

        return system_prompt, "\n\n".join(parts)

    async def validate(
        self,
        *,
        output: str,
        user_prompt: str,
        context: dict[str, Any],
        llm: BYOKLLMClient,
        provider: str,
        api_key: str,
    ) -> ValidationOutcome:
        errors: list[str] = []
        parsed = parse_tasks_json(output)
        if parsed is None:
            return ValidationOutcome(passed=False, errors=["Output is not valid JSON."])

        issues = parsed.get("issues")
        if not isinstance(issues, list) or len(issues) == 0:
            return ValidationOutcome(
                passed=False, errors=["JSON must contain a non-empty `issues` array."]
            )

        epic_ids: set[str] = set()
        story_ids: set[str] = set()
        task_count = 0

        # Pass 1: collect IDs and validate required fields
        for idx, item in enumerate(issues):
            if not isinstance(item, dict):
                errors.append(f"Issue at index {idx} is not an object.")
                continue
            iid = str(item.get("id") or "").strip()
            itype = str(item.get("issue_type") or "").strip()
            if not iid:
                errors.append(f"Issue at index {idx} is missing `id`.")
            if itype not in ("Epic", "Story", "Task"):
                errors.append(f"Issue '{iid or idx}' has invalid `issue_type`: '{itype}'.")
            elif itype == "Epic":
                epic_ids.add(iid)
            elif itype == "Story":
                story_ids.add(iid)
            elif itype == "Task":
                task_count += 1

            for req_field in ("summary", "description", "acceptance_criteria"):
                if not str(item.get(req_field) or "").strip():
                    errors.append(f"Issue '{iid or idx}' has empty `{req_field}`.")

            prio = str(item.get("priority") or "").strip()
            if prio not in VALID_PRIORITIES:
                errors.append(f"Issue '{iid or idx}' has invalid `priority`: '{prio}'.")

        if not epic_ids:
            errors.append("Backlog must include at least one Epic.")
        if not story_ids:
            errors.append("Backlog must include at least one Story.")
        if task_count == 0:
            errors.append("Backlog must include granular Tasks linked to Stories.")

        # Pass 2: verify intact parent-child hierarchy (zero orphans)
        for item in issues:
            if not isinstance(item, dict):
                continue
            iid = str(item.get("id") or "")
            itype = str(item.get("issue_type") or "")
            pid = str(item.get("parent_id") or "").strip()
            if itype == "Story" and pid not in epic_ids:
                errors.append(f"Orphan Story '{iid}': parent_id '{pid}' does not match any Epic.")
            elif itype == "Task" and pid not in story_ids:
                errors.append(f"Orphan Task '{iid}': parent_id '{pid}' does not match any Story.")

        return ValidationOutcome(passed=len(errors) == 0, errors=errors[:12])
