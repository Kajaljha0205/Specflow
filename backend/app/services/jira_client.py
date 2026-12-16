"""Jira Cloud REST API v3 client: auth verification, project discovery, ADF & ordered batch sync."""

from __future__ import annotations

import asyncio
import re
from typing import Any

import httpx


class JiraClientError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def normalize_site_url(site_url: str) -> str:
    cleaned = site_url.strip().rstrip("/")
    if not cleaned.startswith(("http://", "https://")):
        cleaned = f"https://{cleaned}"
    return cleaned


def markdown_to_adf(description: str, acceptance_criteria: str) -> dict[str, Any]:
    """Build valid Jira Cloud Atlassian Document Format (ADF) combining description + AC."""
    content: list[dict[str, Any]] = []

    for line in (description or "").splitlines():
        text = line.strip()
        if text:
            content.append(
                {"type": "paragraph", "content": [{"type": "text", "text": text}]}
            )

    if acceptance_criteria and acceptance_criteria.strip():
        content.append(
            {
                "type": "heading",
                "attrs": {"level": 3},
                "content": [{"type": "text", "text": "Acceptance Criteria"}],
            }
        )
        for line in acceptance_criteria.splitlines():
            text = line.strip()
            if text:
                content.append(
                    {"type": "paragraph", "content": [{"type": "text", "text": text}]}
                )

    if not content:
        content.append({"type": "paragraph", "content": [{"type": "text", "text": "—"}]})

    return {"type": "doc", "version": 1, "content": content}


async def verify_jira_credentials(*, site_url: str, email: str, api_token: str) -> dict[str, Any]:
    base = normalize_site_url(site_url)
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                f"{base}/rest/api/3/myself",
                auth=(email.strip(), api_token.strip()),
                headers={"Accept": "application/json"},
            )
    except httpx.HTTPError as exc:
        raise JiraClientError(400, f"Unable to reach Jira site '{base}': {exc.__class__.__name__}") from exc

    if resp.status_code in (401, 403):
        raise JiraClientError(401, "Jira Cloud rejected the email or API token.")
    if resp.status_code >= 400:
        raise JiraClientError(400, f"Jira verification failed (HTTP {resp.status_code}).")
    return resp.json()


async def fetch_jira_projects(*, site_url: str, email: str, api_token: str) -> list[dict[str, str]]:
    base = normalize_site_url(site_url)
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                f"{base}/rest/api/3/project/search",
                params={"maxResults": 50},
                auth=(email.strip(), api_token.strip()),
                headers={"Accept": "application/json"},
            )
    except httpx.HTTPError as exc:
        raise JiraClientError(400, f"Failed to fetch Jira projects: {exc.__class__.__name__}") from exc

    if resp.status_code in (401, 403):
        raise JiraClientError(401, "Cached Jira credentials are no longer valid. Update them in Settings.")
    if resp.status_code >= 400:
        raise JiraClientError(400, f"Jira project search failed (HTTP {resp.status_code}).")

    values = resp.json().get("values") or []
    return [{"key": str(p["key"]), "name": str(p["name"])} for p in values if "key" in p]


async def _find_story_points_field_id(
    client: httpx.AsyncClient, base: str, auth: tuple[str, str]
) -> str | None:
    try:
        resp = await client.get(f"{base}/rest/api/3/field", auth=auth)
        if resp.status_code != 200:
            return None
        for f in resp.json():
            name = str(f.get("name") or "").lower()
            if name in ("story points", "story point estimate"):
                return str(f["id"])
    except Exception:
        return None
    return None


async def _post_jira_issue_with_retry(
    client: httpx.AsyncClient,
    base: str,
    auth: tuple[str, str],
    payload: dict[str, Any],
) -> httpx.Response:
    for attempt in range(3):
        resp = await client.post(
            f"{base}/rest/api/3/issue",
            auth=auth,
            headers={"Accept": "application/json", "Content-Type": "application/json"},
            json=payload,
        )
        if resp.status_code != 429:
            return resp
        retry_after = float(resp.headers.get("Retry-After", str(1 + attempt)))
        await asyncio.sleep(min(retry_after, 5.0))
    return resp


async def _find_project_subtask_type(
    client: httpx.AsyncClient, base: str, auth: tuple[str, str], project_key: str
) -> str | None:
    """Discover the exact subtask issue type name ('Sub-task' vs 'Subtask') for a Jira project."""
    try:
        resp = await client.get(
            f"{base}/rest/api/3/project/{project_key}",
            auth=auth,
            headers={"Accept": "application/json"},
        )
        if resp.status_code != 200:
            return None
        for it in resp.json().get("issueTypes") or []:
            if it.get("subtask") is True or it.get("hierarchyLevel") == -1:
                name = str(it.get("name") or "").strip()
                if name:
                    return name
    except Exception:
        return None
    return None


def _extract_jira_error(resp: httpx.Response) -> str:
    try:
        data = resp.json()
        parts: list[str] = []
        for msg in data.get("errorMessages") or []:
            parts.append(str(msg))
        for k, v in (data.get("errors") or {}).items():
            parts.append(f"{k}: {v}")
        if parts:
            return "; ".join(parts)[:200]
    except Exception:
        pass
    return f"HTTP {resp.status_code}"


async def sync_task_batch_to_jira(
    *,
    site_url: str,
    email: str,
    api_token: str,
    jira_project_key: str,
    tasks_payload: dict[str, Any],
) -> dict[str, Any]:
    """Create Epics -> Stories -> Sub-tasks/Tasks in order preserving parent-child links in Jira Cloud v3."""
    base = normalize_site_url(site_url)
    auth = (email.strip(), api_token.strip())
    issues = tasks_payload.get("issues") or []

    epics = [i for i in issues if i.get("issue_type") == "Epic"]
    stories = [i for i in issues if i.get("issue_type") == "Story"]
    tasks = [i for i in issues if i.get("issue_type") == "Task"]

    local_to_jira_key: dict[str, str] = {}
    local_type_by_id: dict[str, str] = {
        str(i.get("id") or ""): str(i.get("issue_type") or "") for i in issues
    }
    errors: list[str] = []

    async with httpx.AsyncClient(timeout=20.0) as client:
        sp_field_id = await _find_story_points_field_id(client, base, auth)
        subtask_type_name = await _find_project_subtask_type(client, base, auth, jira_project_key)

        for group in (epics, stories, tasks):
            for item in group:
                local_id = str(item.get("id") or "")
                itype = str(item.get("issue_type") or "Task")
                parent_local = str(item.get("parent_id") or "")
                parent_local_type = local_type_by_id.get(parent_local, "")
                labels = [
                    cleaned
                    for lbl in (item.get("labels") or [])
                    if (cleaned := re.sub(r"[^A-Za-z0-9_-]+", "-", str(lbl)).strip("-"))
                ]

                # In Jira Cloud, Story & Task are both hierarchy level 0, so a Task
                # nested under a Story must be created as the project's Sub-task type.
                effective_itype = itype
                use_parent_key: str | None = None
                if parent_local and parent_local in local_to_jira_key:
                    if itype == "Task" and parent_local_type == "Story":
                        if subtask_type_name:
                            effective_itype = subtask_type_name
                            use_parent_key = local_to_jira_key[parent_local]
                    else:
                        use_parent_key = local_to_jira_key[parent_local]

                fields: dict[str, Any] = {
                    "project": {"key": jira_project_key},
                    "issuetype": {"name": effective_itype},
                    "summary": str(item.get("summary") or "")[:250],
                    "description": markdown_to_adf(
                        str(item.get("description") or ""),
                        str(item.get("acceptance_criteria") or ""),
                    ),
                }
                if labels:
                    fields["labels"] = labels
                if use_parent_key:
                    fields["parent"] = {"key": use_parent_key}
                if sp_field_id and item.get("story_points") is not None and effective_itype == "Story":
                    fields[sp_field_id] = item["story_points"]

                resp = await _post_jira_issue_with_retry(client, base, auth, {"fields": fields})
                # Fallback: if Story Points custom field isn't on this project's Create screen, retry without it
                if resp.status_code == 400 and sp_field_id and sp_field_id in fields:
                    fields.pop(sp_field_id, None)
                    resp = await _post_jira_issue_with_retry(client, base, auth, {"fields": fields})

                if resp.status_code in (200, 201):
                    jira_key = str(resp.json().get("key") or "")
                    if jira_key:
                        local_to_jira_key[local_id] = jira_key
                else:
                    errors.append(f"{local_id} ({effective_itype}): {_extract_jira_error(resp)}")

    return {
        "project_key": jira_project_key,
        "created_count": len(local_to_jira_key),
        "failed_count": len(errors),
        "issue_keys": local_to_jira_key,
        "errors": errors[:10],
    }
