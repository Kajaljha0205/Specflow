"""Fast Orchestrator intent check for casual greetings / help messages (zero wasted LLM calls)."""

from __future__ import annotations

import re

_GREETING_RE = re.compile(
    r"^\s*(hi+|hello+|hey+|hii+|hola|yo|good\s+(morning|afternoon|evening)|thanks?|thank\s+you|ok|okay|help|what\s+can\s+you\s+do\??)\s*[!.?]*\s*$",
    re.IGNORECASE,
)

_MODULE_HELP: dict[str, str] = {
    "prd": (
        "Hi! I'm your Specflow PRD assistant. Tell me what product or feature to draft "
        "(e.g., \"Draft a PRD for a 1-click checkout flow\"), or ask for a specific revision "
        "to your current PRD (e.g., \"Add GDPR requirements and tighten mobile KPIs\")."
    ),
    "mockup": (
        "Hi! I'm ready to generate or iterate on your HTML UI Mockup. Select a PRD above and "
        "click Generate, or tell me what visual/layout change you want (e.g., \"Make the primary "
        "CTA emerald green and add a promo code box\")."
    ),
    "tasks": (
        "Hi! I'm ready to break down your PRD (and optional Mockup) into Epics, Stories, and Tasks. "
        "Add sprint or team constraints (e.g., \"Split frontend and backend into Sprint 1 and Sprint 2\") "
        "or click Generate Tasks directly."
    ),
    "slides": (
        "Hi! I'm ready to build or refine your Leadership Presentation. Share your target audience "
        "or framing (e.g., \"Add an ROI projection slide for VP review\") or click Generate Deck."
    ),
}


def detect_conversational_reply(prompt: str, module: str) -> str | None:
    """Return an instant friendly reply if the user sent a casual greeting/help message."""
    if not prompt or not prompt.strip():
        return None
    if _GREETING_RE.match(prompt):
        return _MODULE_HELP.get(module, _MODULE_HELP["prd"])
    return None
