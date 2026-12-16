"""Presentation Worker prompts & Validation Agent (executive scannability + narrative arc)."""

from __future__ import annotations

import json
import re
from typing import Any

from app.agents.llm_client import BYOKLLMClient
from app.agents.orchestrator import ValidationOutcome

_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*\n?(.*?)\n?\s*```\s*$", re.DOTALL | re.IGNORECASE)
ALLOWED_SLIDE_TYPES = {"title", "problem", "solution", "roadmap", "risks", "custom"}


def parse_slides_json(raw: str) -> list[dict[str, Any]] | None:
    cleaned = (raw or "").strip()
    m = _FENCE_RE.match(cleaned)
    if m:
        cleaned = m.group(1).strip()
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict) and isinstance(parsed.get("slides"), list):
            return parsed["slides"]
        if isinstance(parsed, list):
            return parsed
        return None
    except Exception:
        return None


class SlidesStrategy:
    module_name = "slides"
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
        prior_slides: list[dict[str, Any]] | None = context.get("prior_slides")

        system_prompt = (
            "You are a VP of Product building an executive leadership presentation from a PRD.\n"
            "Return ONLY a single valid JSON object with a `slides` array of 5–8 crisp slides.\n\n"
            "Supported slide object shapes:\n"
            '1. `type: "title"`: `{"type":"title","tag":"EXECUTIVE BRIEF","title":"...","subtitle":"...","metrics":[{"label":"...","value":"..."}]}` (3 metrics)\n'
            '2. `type: "problem"`: `{"type":"problem","tag":"01 • PROBLEM","title":"...","bullets":["..."],"callout":{"value":"68%","label":"..."}}` (3–4 concise bullets)\n'
            '3. `type: "solution"`: `{"type":"solution","tag":"02 • SOLUTION","title":"...","cards":[{"title":"...","desc":"..."}]}` (3 cards)\n'
            '4. `type: "roadmap"`: `{"type":"roadmap","tag":"03 • ROADMAP","title":"...","phases":[{"phase":"Phase 1","title":"...","desc":"..."}]}` (3 phases)\n'
            '5. `type: "risks"`: `{"type":"risks","tag":"04 • RISKS & ASK","title":"...","risks":[{"risk":"...","mitigation":"..."}],"ask":"Leadership Ask: ..."}`\n'
            '6. `type: "custom"`: `{"type":"custom","tag":"DEEP DIVE","title":"...","bullets":["..."]}` (3–5 concise bullets)\n\n'
            "STRICT EXECUTIVE SCANNABILITY & DEPTH RULES:\n"
            "- Follow logical narrative progression: Title -> Problem -> Solution -> Roadmap/Scope -> Risks/Ask (plus optional custom ROI/Architecture/GTM slides).\n"
            "- High-signal executive content: anchor every claim in concrete PRD metrics, quantified user/business impact, explicit trade-offs, realistic phased milestones, concrete risk mitigations, and a specific Leadership Ask (headcount, budget, or go/no-go decision).\n"
            "- NEVER write generic filler or walls of text: maximum 5 bullets per slide, and every bullet MUST be <= 25 words.\n"
            "- Stay factually aligned with metrics and scope in the source PRD.\n"
        )

        parts: list[str] = [f"Project: {project_name}"]
        if prd_markdown:
            parts.append(f"Source PRD:\n---\n{prd_markdown[:24000]}\n---")
        if prior_slides:
            parts.append(
                f"Current Slide Deck JSON to revise/extend:\n---\n{json.dumps({'slides': prior_slides})[:16000]}\n---"
            )
        parts.append(
            f"Executive Framing / Edit Request:\n{user_prompt or 'Create a crisp 5-slide leadership deck covering Problem, Solution, Roadmap, and Risks/Ask.'}"
        )

        if validation_errors:
            bullet_errors = "\n".join(f"- {e}" for e in validation_errors)
            parts.append(
                "CRITICAL — Your previous slide JSON failed validation. Fix EVERY issue below:\n"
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
        slides = parse_slides_json(output)
        if slides is None or len(slides) < 3:
            return ValidationOutcome(
                passed=False,
                errors=["Output must be valid JSON containing a `slides` array with at least 3 slides."],
            )

        seen_types: set[str] = set()
        for idx, sl in enumerate(slides, start=1):
            if not isinstance(sl, dict):
                errors.append(f"Slide {idx} is not a JSON object.")
                continue
            stype = str(sl.get("type") or "")
            if stype not in ALLOWED_SLIDE_TYPES:
                errors.append(f"Slide {idx} has unsupported type '{stype}'.")
            else:
                seen_types.add(stype)

            if not str(sl.get("title") or "").strip():
                errors.append(f"Slide {idx} is missing a `title`.")

            bullets = sl.get("bullets")
            if isinstance(bullets, list):
                if len(bullets) > 5:
                    errors.append(f"Slide {idx} has {len(bullets)} bullets (max 5 for executive scannability).")
                for b_idx, b in enumerate(bullets, start=1):
                    word_count = len(str(b).split())
                    if word_count > 30:
                        errors.append(
                            f"Slide {idx} bullet {b_idx} has {word_count} words (keep <= 25 words; no wall-of-text)."
                        )

        if "title" not in seen_types:
            errors.append("Deck must include a `title` cover slide.")
        if "problem" not in seen_types and "solution" not in seen_types:
            errors.append("Deck must include narrative progression covering Problem and Solution.")

        return ValidationOutcome(passed=len(errors) == 0, errors=errors[:10])
