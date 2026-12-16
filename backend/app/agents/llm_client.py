"""Unified BYOK LLM adapter for Gemini, Claude, and GPT using per-request decrypted keys."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import CryptoVault
from app.db.models import CredentialProvider, EncryptedCredentials

DEFAULT_MODELS: dict[str, str] = {
    "gemini": "gemini-3.5-flash",
    "claude": "claude-3-7-sonnet-20250219",
    "gpt": "gpt-4o",
}

PROVIDER_DISPLAY_LABELS: dict[str, str] = {
    "gemini": "Gemini (3.5 Flash • Deep)",
    "claude": "Claude (3.7 Sonnet)",
    "gpt": "GPT (4o)",
}


class LLMClientError(Exception):
    """Normalized BYOK LLM provider error (401 invalid key, 429 rate limit, 504 timeout)."""

    def __init__(self, status_code: int, title: str, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.title = title
        self.detail = detail


@dataclass(frozen=True)
class LLMResponse:
    content: str
    provider: str
    model_name: str
    input_tokens: int
    output_tokens: int


async def resolve_user_api_key(
    *, db: AsyncSession, user_id: str, provider: str
) -> str:
    """Decrypt a user's saved BYOK LLM key strictly in memory for the active request."""
    try:
        prov_enum = CredentialProvider(provider.lower())
    except ValueError as exc:
        raise LLMClientError(422, "Invalid Provider", f"Unsupported LLM provider '{provider}'.") from exc

    result = await db.execute(
        select(EncryptedCredentials).where(
            EncryptedCredentials.user_id == user_id,
            EncryptedCredentials.provider == prov_enum,
        )
    )
    row = result.scalar_one_or_none()
    if row is None:
        raise LLMClientError(
            400,
            "Missing API Key",
            f"No API key configured for {provider}. Please add your key in Settings or the Model Selector.",
        )

    vault = CryptoVault()
    return vault.decrypt(row.encrypted_secret, aad=f"{user_id}:{prov_enum.value}")


class BYOKLLMClient:
    """Stateless async client calling Gemini, Claude, or GPT with a caller-supplied key."""

    def __init__(self, timeout_seconds: float = 120.0) -> None:
        self.timeout_seconds = timeout_seconds

    async def complete(
        self,
        *,
        provider: str,
        api_key: str,
        system_prompt: str,
        user_prompt: str,
        model_name: str | None = None,
        json_mode: bool = False,
        temperature: float = 0.2,
    ) -> LLMResponse:
        prov = provider.lower()
        model = model_name or DEFAULT_MODELS.get(prov)
        if not model:
            raise LLMClientError(422, "Invalid Provider", f"Unsupported provider '{provider}'.")

        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                if prov == "gemini":
                    return await self._call_gemini(
                        client, api_key, model, system_prompt, user_prompt, json_mode, temperature
                    )
                if prov == "claude":
                    return await self._call_claude(
                        client, api_key, model, system_prompt, user_prompt, temperature
                    )
                if prov == "gpt":
                    return await self._call_openai(
                        client, api_key, model, system_prompt, user_prompt, json_mode, temperature
                    )
                raise LLMClientError(422, "Invalid Provider", f"Unsupported provider '{provider}'.")
        except LLMClientError:
            raise
        except httpx.TimeoutException as exc:
            raise LLMClientError(
                504,
                "LLM Timeout",
                f"{prov.capitalize()} request timed out after {int(self.timeout_seconds)}s.",
            ) from exc
        except httpx.HTTPError as exc:
            raise LLMClientError(
                502,
                "LLM Connection Error",
                f"Unable to reach {prov.capitalize()} API: {exc.__class__.__name__}",
            ) from exc

    def _extract_provider_error(self, resp: httpx.Response) -> str:
        try:
            body = resp.json()
            if isinstance(body, dict):
                err = body.get("error")
                if isinstance(err, dict) and err.get("message"):
                    return str(err["message"])[:240]
                if isinstance(err, str):
                    return err[:240]
        except Exception:
            pass
        return f"HTTP {resp.status_code}"

    def _check_http_status(self, provider: str, resp: httpx.Response) -> None:
        if resp.status_code in (401, 403):
            msg = self._extract_provider_error(resp)
            raise LLMClientError(
                401,
                "Invalid BYOK API Key",
                f"{provider.capitalize()} rejected your API key ({msg}). Update it in Workspace Settings.",
            )
        if resp.status_code == 429:
            msg = self._extract_provider_error(resp)
            raise LLMClientError(
                429,
                "LLM Rate Limit / Quota Exceeded",
                f"{provider.capitalize()} rate limit or quota exceeded ({msg}). Retry shortly or switch models.",
            )
        if resp.status_code >= 400:
            msg = self._extract_provider_error(resp)
            raise LLMClientError(
                502,
                "LLM Provider Error",
                f"{provider.capitalize()} returned HTTP {resp.status_code}: {msg}",
            )

    async def _call_gemini(
        self,
        client: httpx.AsyncClient,
        api_key: str,
        model: str,
        system_prompt: str,
        user_prompt: str,
        json_mode: bool,
        temperature: float,
    ) -> LLMResponse:
        candidate_models = [model]
        for fallback in ("gemini-3.5-flash", "gemini-3.1-pro-preview", "gemini-flash-latest", "gemini-3.1-flash-lite"):
            if fallback not in candidate_models:
                candidate_models.append(fallback)

        gen_cfg: dict[str, Any] = {
            "temperature": temperature,
            "maxOutputTokens": 8192,
            "thinkingConfig": {"thinkingBudget": 1024},
        }
        if json_mode:
            gen_cfg["responseMimeType"] = "application/json"

        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": gen_cfg,
        }

        last_resp: httpx.Response | None = None
        used_model = model
        for idx, cand_model in enumerate(candidate_models):
            used_model = cand_model
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{cand_model}:generateContent"
            resp = await client.post(url, headers={"x-goog-api-key": api_key}, json=payload)
            last_resp = resp
            if resp.status_code == 200:
                break
            # Fallback to next supported Gemini model on deprecated (404), quota (429), or temporary high demand (500/502/503)
            if resp.status_code in (404, 429, 500, 502, 503) and idx + 1 < len(candidate_models):
                continue
            self._check_http_status("gemini", resp)

        assert last_resp is not None
        self._check_http_status("gemini", last_resp)
        data = last_resp.json()

        candidates = data.get("candidates") or []
        parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
        text = "".join(str(p.get("text", "")) for p in parts).strip()
        usage = data.get("usageMetadata") or {}
        return LLMResponse(
            content=text,
            provider="gemini",
            model_name=used_model,
            input_tokens=int(usage.get("promptTokenCount") or 0),
            output_tokens=int(usage.get("candidatesTokenCount") or 0),
        )

    async def _call_claude(
        self,
        client: httpx.AsyncClient,
        api_key: str,
        model: str,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
    ) -> LLMResponse:
        resp = await client.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": model,
                "max_tokens": 8192,
                "temperature": temperature,
                "system": system_prompt,
                "messages": [{"role": "user", "content": user_prompt}],
            },
        )
        self._check_http_status("claude", resp)
        data = resp.json()
        blocks = data.get("content") or []
        text = "".join(
            str(b.get("text", "")) for b in blocks if b.get("type") == "text"
        ).strip()
        usage = data.get("usage") or {}
        return LLMResponse(
            content=text,
            provider="claude",
            model_name=model,
            input_tokens=int(usage.get("input_tokens") or 0),
            output_tokens=int(usage.get("output_tokens") or 0),
        )

    async def _call_openai(
        self,
        client: httpx.AsyncClient,
        api_key: str,
        model: str,
        system_prompt: str,
        user_prompt: str,
        json_mode: bool,
        temperature: float,
    ) -> LLMResponse:
        body: dict[str, Any] = {
            "model": model,
            "temperature": temperature,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}

        resp = await client.post(
            "https://api.openai.com/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json=body,
        )
        self._check_http_status("gpt", resp)
        data = resp.json()
        choices = data.get("choices") or []
        text = str(((choices[0].get("message") or {}).get("content") or "")).strip() if choices else ""
        usage = data.get("usage") or {}
        return LLMResponse(
            content=text,
            provider="gpt",
            model_name=model,
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
        )
