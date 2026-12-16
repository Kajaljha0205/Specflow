"""PRD Worker prompts and Validation Agent rules supporting 4 real-world PM templates."""

from __future__ import annotations

import re
from typing import Any

from app.agents.llm_client import BYOKLLMClient
from app.agents.orchestrator import ValidationOutcome

PRD_TEMPLATES: dict[str, dict[str, Any]] = {
    "standard": {
        "label": "Standard Feature PRD",
        "sections": [
            ("Overview", r"overview"),
            ("Problem Statement", r"problem\s+statement"),
            ("Goals & Success Metrics", r"goals\s*(?:&|and)\s*success\s+metrics"),
            ("User Personas & Flows", r"user\s+personas\s*(?:&|and)\s*flows"),
            ("Functional Requirements / User Stories", r"functional\s+requirements|user\s+stories"),
            ("Edge Cases & Non-Functional Requirements", r"edge\s+cases|non-functional\s+requirements"),
            ("Risks & Assumptions", r"risks\s*(?:&|and)\s*assumptions"),
        ],
        "outline": (
            "## 1. Overview (product goal, scope, and explicit Out-of-Scope boundaries)\n"
            "## 2. Problem Statement (root cause, user pain, and business impact)\n"
            "## 3. Goals & Success Metrics (primary KPIs, guardrail metrics, concrete targets & measurement)\n"
            "## 4. User Personas & Flows (specific personas + step-by-step happy path and recovery flows)\n"
            "## 5. Functional Requirements / User Stories (numbered US-1, US-2... with priority & testable AC)\n"
            "## 6. Edge Cases & Non-Functional Requirements (error states, latency/SLOs, permissions, security, a11y)\n"
            "## 7. Risks & Assumptions (specific risks paired with concrete mitigations and dependencies)"
        ),
    },
    "lean": {
        "label": "Lean 1-Pager Brief",
        "sections": [
            ("Problem & Opportunity", r"problem|opportunity"),
            ("Hypothesis & Success Metrics", r"hypothesis|success\s+metrics|goals"),
            ("Proposed Solution & Scope", r"solution|scope"),
            ("Key Risks & Next Steps", r"risks|next\s+steps"),
        ],
        "outline": (
            "## 1. Problem & Opportunity (concise user pain, evidence, and why now)\n"
            "## 2. Hypothesis & Success Metrics (clear bet statement, primary KPI, and guardrail metric)\n"
            "## 3. Proposed Solution & Scope (core MVP capabilities and explicit Out-of-Scope items)\n"
            "## 4. Key Risks & Next Steps (top assumptions, mitigations, and immediate validation plan)"
        ),
    },
    "prfaq": {
        "label": "Amazon PR/FAQ",
        "sections": [
            ("Press Release", r"press\s+release"),
            ("Customer Problem & Solution", r"problem|solution|how\s+it\s+works"),
            ("Customer FAQs", r"customer\s+faq"),
            ("Internal FAQs", r"internal\s+faq|stakeholder\s+faq"),
        ],
        "outline": (
            "## 1. Press Release (future launch headline, subheadline, summary, customer quote, and leadership quote)\n"
            "## 2. Customer Problem & Solution (clear narrative of the customer pain and how the product solves it)\n"
            "## 3. Customer FAQs (5–7 realistic questions customers will ask about pricing, onboarding, and value)\n"
            "## 4. Internal FAQs (5–7 tough leadership questions on feasibility, ROI, risks, dependencies, and launch)"
        ),
    },
    "ai_ml": {
        "label": "AI / ML Product PRD",
        "sections": [
            ("Overview & AI Use Case", r"overview|use\s+case"),
            ("Problem Statement & Baseline", r"problem|baseline"),
            ("Model / Agent Architecture & Context", r"model|agent|architecture|context"),
            ("Evaluation Metrics & Guardrails", r"evaluation|metrics|guardrails"),
            ("User Experience & Fallback Flows", r"user\s+experience|fallback|ux"),
            ("Privacy, Security & Launch Risks", r"privacy|security|risks"),
        ],
        "outline": (
            "## 1. Overview & AI Use Case (why AI is needed over deterministic rules, target users, Out-of-Scope)\n"
            "## 2. Problem Statement & Baseline (current workflow pain and baseline metrics)\n"
            "## 3. Model / Agent Architecture & Context (inputs, retrieval/tools, prompt/orchestration flow, latency & cost budget)\n"
            "## 4. Evaluation Metrics & Guardrails (offline/online evals, hallucination & off-topic guardrails, acceptance thresholds)\n"
            "## 5. User Experience & Fallback Flows (human-in-the-loop controls, low-confidence states, graceful degradation)\n"
            "## 6. Privacy, Security & Launch Risks (PII handling, prompt injection mitigation, compliance, staged rollout)"
        ),
    },
}

REQUIRED_PRD_SECTIONS = PRD_TEMPLATES["standard"]["sections"]

_STUB_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\bTBD\b", re.IGNORECASE),
    re.compile(r"\blorem\s+ipsum\b", re.IGNORECASE),
    re.compile(r"\[insert\s+[^\]]+\]", re.IGNORECASE),
    re.compile(r"\bTODO\b"),
]


def _extract_sections(markdown: str) -> list[tuple[str, str]]:
    """Split Markdown by top-level `## ` headings so nested `###` subsections stay inside their parent body."""
    matches = list(re.finditer(r"(?m)^##\s+(.+?)\s*$", markdown))
    if not matches:
        matches = list(re.finditer(r"(?m)^#\s+(.+?)\s*$", markdown))
    sections: list[tuple[str, str]] = []
    for i, m in enumerate(matches):
        title = m.group(1).strip()
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(markdown)
        body = markdown[start:end].strip()
        sections.append((title, body))
    return sections


def _user_overrode_sections(user_prompt: str) -> bool:
    return bool(
        re.search(
            r"(following\s+sections|custom\s+sections|cover(?:ing)?\s+these\s+sections|sections\s*:)",
            user_prompt,
            re.IGNORECASE,
        )
    )


class PRDStrategy:
    module_name = "prd"
    json_mode = False

    def build_prompts(
        self,
        *,
        user_prompt: str,
        context: dict[str, Any],
        validation_errors: list[str],
    ) -> tuple[str, str]:
        project_name = context.get("project_name", "Product")
        template_key = str(context.get("template") or "standard")
        tpl = PRD_TEMPLATES.get(template_key, PRD_TEMPLATES["standard"])
        prior_markdown: str | None = context.get("prior_markdown")
        reference_text: str | None = context.get("reference_text")
        reference_filename: str | None = context.get("reference_filename")

        system_prompt = (
            f"You are a Principal Product Manager writing a deeply practical, engineering-ready "
            f"{tpl['label']} in clean Markdown that a real product & engineering team can act on immediately.\n"
            f"Unless the user explicitly requests a different structure, you MUST include these "
            f"numbered `##` sections with thorough, concrete, non-generic content:\n"
            f"{tpl['outline']}\n\n"
            "Quality Standards:\n"
            "- Write with real-world PM depth: concrete numbers, edge cases, data/state rules, and clear trade-offs.\n"
            "- Never write vague fluff or placeholder stubs (TBD, TODO, Lorem ipsum, [insert ...]).\n"
            "- On revisions, preserve unaffected sections while thoroughly updating all impacted sections.\n"
            "- Output clean Markdown only (no wrapping code fences)."
        )

        parts: list[str] = [f"Project: {project_name}", f"Selected Template: {tpl['label']}"]
        if prior_markdown:
            parts.append(
                "Current PRD version to revise (preserve unaffected sections and clearly apply the requested changes):\n"
                f"---\n{prior_markdown}\n---"
            )
        if reference_text:
            parts.append(
                f"Attached Reference Context ({reference_filename or 'uploaded file'}):\n"
                f"---\n{reference_text[:30000]}\n---"
            )

        parts.append(f"User Request:\n{user_prompt}")

        if validation_errors:
            bullet_errors = "\n".join(f"- {err}" for err in validation_errors)
            parts.append(
                "CRITICAL — Your previous draft failed validation. Fix EVERY issue below:\n"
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
        cleaned = (output or "").strip()
        if len(cleaned) < 200:
            errors.append("PRD output is too short to be a complete specification.")

        # 1. Stub detection (TBD, Lorem ipsum, TODO, [insert ...])
        for pat in _STUB_PATTERNS:
            m = pat.search(cleaned)
            if m:
                errors.append(f"Contains forbidden placeholder stub: '{m.group(0)}'.")

        # 2. Required sections present and non-empty (respecting selected template & explicit overrides)
        template_key = str(context.get("template") or "standard")
        tpl = PRD_TEMPLATES.get(template_key, PRD_TEMPLATES["standard"])
        sections = _extract_sections(cleaned)

        if _user_overrode_sections(user_prompt):
            non_empty = [s for s in sections if len(s[1].strip()) >= 20]
            if len(non_empty) < 3:
                errors.append(
                    "PRD must contain at least 3 well-structured, non-empty `##` sections matching the requested structure."
                )
        else:
            for label, regex in tpl["sections"]:
                matched_body: str | None = None
                for heading, body in sections:
                    if re.search(regex, heading, re.IGNORECASE):
                        matched_body = body
                        break
                if matched_body is None:
                    errors.append(f"Missing required {tpl['label']} section: '{label}'.")
                elif len(matched_body.strip()) < 20:
                    errors.append(f"Section '{label}' is empty or insufficiently detailed.")

        # 3. Revision diff check on v2+
        prior_markdown: str | None = context.get("prior_markdown")
        if prior_markdown and cleaned == prior_markdown.strip():
            errors.append(
                "Revision output is identical to the prior PRD version — targeted edits were not applied."
            )

        return ValidationOutcome(passed=len(errors) == 0, errors=errors)
