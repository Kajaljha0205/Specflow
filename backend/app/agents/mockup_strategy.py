"""Mockup Worker prompts, HTML sanitization, screen extraction & Validation Agent."""

from __future__ import annotations

import re
from typing import Any

from app.agents.llm_client import BYOKLLMClient
from app.agents.orchestrator import ValidationOutcome

_FENCE_RE = re.compile(r"^\s*```(?:html)?\s*\n?(.*?)\n?\s*```\s*$", re.DOTALL | re.IGNORECASE)

# Ban external script/stylesheet/image/font URLs to enforce self-contained XSS-safe mockups
_EXTERNAL_ASSET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("external <script src>", re.compile(r"<script[^>]+src\s*=\s*['\"]https?://", re.IGNORECASE)),
    ("external <link href>", re.compile(r"<link[^>]+href\s*=\s*['\"]https?://", re.IGNORECASE)),
    ("external <img src>", re.compile(r"<img[^>]+src\s*=\s*['\"]https?://", re.IGNORECASE)),
    ("external CSS url()", re.compile(r"url\(\s*['\"]?https?://", re.IGNORECASE)),
]

_SCREEN_TAG_RE = re.compile(
    r"<[^>]*data-screen-id\s*=\s*['\"]([^'\"]+)['\"][^>]*>", re.IGNORECASE
)
_SCREEN_TITLE_RE = re.compile(r"data-screen-title\s*=\s*['\"]([^'\"]+)['\"]", re.IGNORECASE)


def strip_html_fences(raw: str) -> str:
    cleaned = (raw or "").strip()
    m = _FENCE_RE.match(cleaned)
    return m.group(1).strip() if m else cleaned


def extract_screen_list(html: str) -> list[dict[str, str]]:
    """Extract ordered `[{"id": ..., "title": ...}]` from `data-screen-id` attributes."""
    seen: set[str] = set()
    screens: list[dict[str, str]] = []
    for match in _SCREEN_TAG_RE.finditer(html):
        sid = match.group(1).strip()
        if not sid or sid in seen:
            continue
        seen.add(sid)
        tag = match.group(0)
        tm = _SCREEN_TITLE_RE.search(tag)
        title = tm.group(1).strip() if tm else sid.replace("-", " ").replace("_", " ").title()
        screens.append({"id": sid, "title": title})
    return screens


class MockupStrategy:
    module_name = "mockup"
    json_mode = False

    def build_prompts(
        self,
        *,
        user_prompt: str,
        context: dict[str, Any],
        validation_errors: list[str],
    ) -> tuple[str, str]:
        project_name = context.get("project_name", "Product")
        prd_markdown: str = context.get("prd_markdown", "")
        prior_html: str | None = context.get("prior_html")

        system_prompt = (
            "You are a Staff UI/UX Engineer generating a polished, interactive, 100% self-contained "
            "multi-screen HTML5/CSS/JS UI mockup inside a single `.html` document.\n\n"
            "STRICT TECHNICAL CONTRACT (must follow every rule):\n"
            "1. Output ONLY raw valid HTML starting with `<!DOCTYPE html>` (no markdown code fences).\n"
            "2. ZERO external dependencies: NO `<script src='http...'>`, NO `<link href='http...'>`, "
            "NO `<img src='http...'>`, NO Google Fonts CDN, NO Tailwind CDN. Put all CSS in `<style>` "
            "and all JS in `<script>`. Use clean system fonts (`-apple-system, BlinkMacSystemFont, 'Inter', sans-serif`) "
            "and inline SVGs for icons.\n"
            "3. Multi-screen architecture: Generate 3–4 realistic, deeply functional screens covering the core PRD user flows.\n"
            "   - Every screen container MUST have `data-screen-id=\"<slug>\"` and `data-screen-title=\"<Human Title>\"`.\n"
            "   - Include a top navigation bar with clickable screen-switcher tabs.\n"
            "   - Define a global function `window.__switchScreen = function(id) { ... };` that hides all "
            "`[data-screen-id]` elements, shows the matching one, and highlights its tab. Wire tab clicks to `window.__switchScreen(...)`.\n"
            "4. Real-world UX craft: Use realistic domain-specific copy and numbers (never 'Lorem ipsum' or 'Item 1'), "
            "working interactive states (live filters/calculators, inline form validation, confirmation/feedback states, modals or expandable rows), "
            "refined visual hierarchy, generous whitespace, and responsive layouts on both desktop and 390px mobile.\n"
        )

        parts: list[str] = [f"Project: {project_name}"]
        if prd_markdown:
            parts.append(f"Source PRD:\n---\n{prd_markdown[:28000]}\n---")
        if prior_html:
            parts.append(
                "Current Mockup HTML to iterate on (keep working screen switcher and apply the requested changes):\n"
                f"---\n{prior_html[:32000]}\n---"
            )
        parts.append(
            f"User Direction / Request:\n{user_prompt or 'Generate a clean multi-screen interactive UI mockup covering the core user flows in the PRD.'}"
        )

        if validation_errors:
            bullet_errors = "\n".join(f"- {e}" for e in validation_errors)
            parts.append(
                "CRITICAL — Previous HTML failed validation. Fix EVERY issue below:\n"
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
        html = strip_html_fences(output)

        if len(html) < 200 or "<html" not in html.lower() or "<body" not in html.lower():
            errors.append("Output must be a complete HTML document containing <html> and <body>.")

        for label, pat in _EXTERNAL_ASSET_PATTERNS:
            if pat.search(html):
                errors.append(f"Forbidden {label} detected; mockup must be 100% self-contained with zero external URLs.")

        screens = extract_screen_list(html)
        if not screens:
            errors.append(
                "No screens declared. Every screen container must include `data-screen-id` and `data-screen-title`."
            )
        elif len(screens) > 1 and "__switchScreen" not in html:
            errors.append(
                "Multi-screen mockup must define `window.__switchScreen(id)` to switch between screens."
            )

        return ValidationOutcome(passed=len(errors) == 0, errors=errors)
