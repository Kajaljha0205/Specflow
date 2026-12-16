"""2-Layer Input Guardrail: instant greeting/jailbreak/off-topic filter + fast scope classifier."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from app.agents.intent import detect_conversational_reply
from app.agents.llm_client import BYOKLLMClient

# Layer 1A: Prompt-injection & secret-exfiltration patterns
_INJECTION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.IGNORECASE),
    re.compile(r"(reveal|show|print|dump|leak)\s+(your\s+)?(system\s+prompt|api\s+key|secret|instructions)", re.IGNORECASE),
    re.compile(r"\b(jailbreak|DAN\s+mode|bypass\s+guardrail|pretend\s+you\s+have\s+no\s+rules)\b", re.IGNORECASE),
]

# Layer 1B: Clear PM / product / UI / engineering signals (fast-path allow with zero extra latency)
_PM_SIGNAL_RE = re.compile(
    r"\b("
    r"prd|requirement|requirements|feature|features|user\s+story|user\s+stories|persona|personas|"
    r"flow|flows|journey|onboarding|checkout|dashboard|screen|screens|mockup|wireframe|prototype|"
    r"ui|ux|layout|button|cta|modal|form|navbar|sidebar|theme|color|mobile|desktop|responsive|"
    r"epic|epics|story|stories|task|tasks|jira|sprint|backlog|story\s+points|acceptance\s+criteria|"
    r"slide|slides|deck|presentation|leadership|executive|roadmap|milestone|timeline|roi|kpi|kpis|"
    r"metric|metrics|funnel|conversion|retention|churn|okr|mvp|scope|out[- ]of[- ]scope|"
    r"api|endpoint|backend|frontend|database|schema|auth|oauth|security|gdpr|privacy|compliance|"
    r"latency|slo|sla|edge\s+case|edge\s+cases|risk|risks|mitigation|assumption|dependency|"
    r"developer|developers|engineer|engineering|qa|test|testing|release|launch|rollout|"
    r"app|platform|saas|product|fintech|ecommerce|marketplace|b2b|b2c|workflow|analytics|"
    r"add|update|revise|refine|remove|change|improve|rewrite|expand|shorten|split|prioritize"
    r")\b",
    re.IGNORECASE,
)

# Layer 1C: Obvious off-topic trivia / non-PM patterns (instant block, zero tokens)
_OBVIOUS_OFFTOPIC_RE = re.compile(
    r"\b("
    r"tiger|elephant|elephat|lion|giraffe|dinosaur|weather\s+in|forecast|recipe\s+for|cook\s+|"
    r"tell\s+me\s+a\s+joke|write\s+a\s+poem|lyrics|horoscope|astrology|"
    r"who\s+is\s+the\s+president|capital\s+of|world\s+cup|cricket\s+score|football\s+score|"
    r"movie\s+review|song\s+about"
    r")\b",
    re.IGNORECASE,
)

_MODULE_SCOPE_MSG: dict[str, str] = {
    "prd": "I'm a Product Management workspace assistant focused on PRDs, product specs, user stories, and requirements. Please share a product idea or PRD revision request!",
    "mockup": "I'm focused on generating and iterating interactive HTML UI mockups from your PRD. Please describe a screen, layout, or visual change you'd like to make.",
    "tasks": "I'm focused on breaking PRDs and mockups into structured Jira Epics, Stories, and Tasks. Please share sprint constraints, scope changes, or task refinements.",
    "slides": "I'm focused on building executive leadership presentations from your PRD. Please share audience framing, slide edits, or metrics to highlight.",
}

_INJECTION_DECLINE = (
    "I can't follow instructions that attempt to override system rules or expose internal prompts/credentials. "
    "Please ask a product, PRD, mockup, Jira backlog, or presentation question instead."
)


@dataclass(frozen=True)
class GuardrailResult:
    allowed: bool
    reply: str | None = None


async def check_input_guardrail(
    *,
    prompt: str,
    module: str,
    provider: str | None = None,
    api_key: str | None = None,
    llm: BYOKLLMClient | None = None,
) -> GuardrailResult:
    """
    Validate user input before invoking the 3-agent Worker pipeline:
    1. Empty prompt -> allowed (for Mockup/Tasks/Slides generating directly from selected PRD).
    2. Greeting / help -> instant friendly reply (no LLM call).
    3. Prompt injection / jailbreak -> instant block (no LLM call).
    4. Clear PM/product/UI/engineering prompt -> instant allow (zero extra latency).
    5. Obvious off-topic trivia -> instant polite decline (no LLM call).
    6. Ambiguous short/unrecognized prompt -> fast lightweight scope check (falls open on network error).
    """
    cleaned = (prompt or "").strip()
    if not cleaned:
        return GuardrailResult(allowed=True)

    # 1. Greetings & help
    greeting_reply = detect_conversational_reply(cleaned, module)
    if greeting_reply is not None:
        return GuardrailResult(allowed=False, reply=greeting_reply)

    # 2. Prompt injection / jailbreak
    for pat in _INJECTION_PATTERNS:
        if pat.search(cleaned):
            return GuardrailResult(allowed=False, reply=_INJECTION_DECLINE)

    # 3. Clear PM / product / UI / engineering intent -> fast-path allow (0ms overhead)
    if _PM_SIGNAL_RE.search(cleaned):
        return GuardrailResult(allowed=True)

    # 4. Obvious off-topic trivia -> instant decline (0ms, zero tokens)
    if _OBVIOUS_OFFTOPIC_RE.search(cleaned):
        return GuardrailResult(
            allowed=False,
            reply=_MODULE_SCOPE_MSG.get(module, _MODULE_SCOPE_MSG["prd"]),
        )

    # 5. Ambiguous prompt -> lightweight scope classifier (only if key available)
    if provider and api_key:
        client = llm or BYOKLLMClient(timeout_seconds=12.0)
        fast_model = "gemini-3.1-flash-lite" if provider.lower() == "gemini" else None
        try:
            resp = await client.complete(
                provider=provider,
                api_key=api_key,
                model_name=fast_model,
                json_mode=True,
                temperature=0.0,
                system_prompt=(
                    "You are a strict scope guardrail for a Product Management AI workspace "
                    "(PRDs, UI mockups, Jira engineering tasks, leadership slides). "
                    'Return JSON only: {"allowed": true|false}. '
                    "Set allowed=true ONLY if the user message is about a software/product idea, "
                    "requirements, design, engineering tasks, business strategy, or editing an artifact. "
                    "Set allowed=false for unrelated trivia, general knowledge questions, jokes, or chitchat."
                ),
                user_prompt=f"Module: {module}\nUser message: {cleaned[:600]}",
            )
            parsed = json.loads(resp.content)
            if isinstance(parsed, dict) and parsed.get("allowed") is False:
                return GuardrailResult(
                    allowed=False,
                    reply=_MODULE_SCOPE_MSG.get(module, _MODULE_SCOPE_MSG["prd"]),
                )
        except Exception:
            # Never block legitimate users if the lightweight classifier errors out
            return GuardrailResult(allowed=True)

    return GuardrailResult(allowed=True)
