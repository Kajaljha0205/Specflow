"""Tests for Mockup Module: multi-screen HTML validation, CSP/XSS hardening, SSRF guard & API."""

from __future__ import annotations

import io
import zipfile
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import orchestrator as orch_mod
from app.agents.llm_client import BYOKLLMClient, LLMResponse
from app.agents.mockup_strategy import MockupStrategy, extract_screen_list
from app.core.auth import sign_payload
from app.core.config import get_settings
from app.db.models import User
from app.services.mockup_export import (
    STRICT_MOCKUP_CSP,
    bundle_png_exports,
    inject_strict_csp,
    is_allowed_capture_url,
)

VALID_MOCKUP_HTML = """<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><style>body{font-family:sans-serif;}</style></head>
<body>
  <nav>
    <button onclick="window.__switchScreen('cart')">Cart</button>
    <button onclick="window.__switchScreen('pay')">Pay</button>
  </nav>
  <section data-screen-id="cart" data-screen-title="Cart Summary">Cart items here</section>
  <section data-screen-id="pay" data-screen-title="1-Click Payment" style="display:none">Express Pay</section>
  <script>
    window.__switchScreen = function(id) {
      document.querySelectorAll('[data-screen-id]').forEach(el => {
        el.style.display = el.getAttribute('data-screen-id') === id ? 'block' : 'none';
      });
    };
  </script>
</body>
</html>"""


class _MockHtmlLLM(BYOKLLMClient):
    def __init__(self, html: str) -> None:
        super().__init__()
        self._html = html

    async def complete(self, *, provider, api_key, system_prompt, user_prompt, **kwargs):
        return LLMResponse(
            content=self._html,
            provider=provider,
            model_name="gemini-3.5-flash",
            input_tokens=1800,
            output_tokens=2200,
        )


async def test_mockup_validator_enforces_self_contained_html_and_screen_contract() -> None:
    strategy = MockupStrategy()
    llm = _MockHtmlLLM("")

    ok = await strategy.validate(
        output=VALID_MOCKUP_HTML, user_prompt="", context={}, llm=llm, provider="gemini", api_key="k"
    )
    assert ok.passed is True
    assert extract_screen_list(VALID_MOCKUP_HTML) == [
        {"id": "cart", "title": "Cart Summary"},
        {"id": "pay", "title": "1-Click Payment"},
    ]

    # Rejects external CDN script (XSS / exfiltration)
    bad_cdn = VALID_MOCKUP_HTML.replace(
        "</head>", '<script src="https://cdn.evil.com/x.js"></script></head>'
    )
    res_cdn = await strategy.validate(
        output=bad_cdn, user_prompt="", context={}, llm=llm, provider="gemini", api_key="k"
    )
    assert res_cdn.passed is False
    assert any("external <script src>" in e for e in res_cdn.errors)

    # Rejects multi-screen HTML missing __switchScreen
    no_switch = VALID_MOCKUP_HTML.replace("__switchScreen", "brokenFn")
    res_sw = await strategy.validate(
        output=no_switch, user_prompt="", context={}, llm=llm, provider="gemini", api_key="k"
    )
    assert res_sw.passed is False
    assert any("__switchScreen" in e for e in res_sw.errors)


def test_csp_injection_ssrf_url_blocker_and_png_zip_bundling() -> None:
    hardened = inject_strict_csp(VALID_MOCKUP_HTML)
    assert STRICT_MOCKUP_CSP in hardened

    # SSRF guard blocks metadata, localhost, and external internet
    assert is_allowed_capture_url("http://169.254.169.254/latest/meta-data/") is False
    assert is_allowed_capture_url("http://127.0.0.1:8000/api/health") is False
    assert is_allowed_capture_url("https://attacker.example/exfil") is False
    assert is_allowed_capture_url("about:blank") is True
    assert is_allowed_capture_url("data:image/png;base64,abc") is True

    # Single screen -> .png
    data1, mime1, fname1 = bundle_png_exports(
        slug="checkout", version_number=1, captures=[("cart", b"\x89PNGfake1")]
    )
    assert mime1 == "image/png"
    assert fname1 == "checkout-mockup-v1.png"
    assert data1 == b"\x89PNGfake1"

    # Multi-screen -> .zip
    data2, mime2, fname2 = bundle_png_exports(
        slug="checkout",
        version_number=2,
        captures=[("cart", b"\x89PNG1"), ("pay", b"\x89PNG2")],
    )
    assert mime2 == "application/zip"
    assert fname2.endswith(".zip")
    with zipfile.ZipFile(io.BytesIO(data2)) as zf:
        assert zf.namelist() == ["01-cart.png", "02-pay.png"]


async def test_mockup_sse_generation_and_html_export(
    async_session: AsyncSession,
    api_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = User(
        user_id="u-mock-1",
        email="mock@example.com",
        display_name="Mockup PM",
        theme_preference="light",
        granted_oauth_scopes=["openid", "email", "profile"],
    )
    async_session.add(user)
    await async_session.commit()

    settings = get_settings()
    token = sign_payload(
        {"sub": user.user_id},
        secret=settings.session_secret_key.get_secret_value(),
        ttl_seconds=3600,
    )
    api_client.cookies.set(settings.session_cookie_name, token)

    await api_client.put("/api/credentials/llm/gemini", json={"api_key": "AQ.ATestMockupKey1234"})
    proj_id = (await api_client.post("/api/projects", json={"name": "FinWise AI"})).json()[
        "project_id"
    ]

    monkeypatch.setattr(orch_mod, "BYOKLLMClient", lambda: _MockHtmlLLM(VALID_MOCKUP_HTML))
    gen = await api_client.post(
        f"/api/projects/{proj_id}/mockups/generate",
        json={"prompt": "Build 2-screen checkout flow", "provider": "gemini"},
    )
    assert gen.status_code == 200
    assert "event: complete" in gen.text

    items = (await api_client.get(f"/api/projects/{proj_id}/mockups")).json()
    assert len(items) == 1
    assert items[0]["version_number"] == 1
    assert len(items[0]["screen_list_json"]) == 2
    assert "Content-Security-Policy" in items[0]["sandboxed_html"]

    html_dl = await api_client.get(f"/api/projects/{proj_id}/mockups/1/export/html")
    assert html_dl.status_code == 200
    assert b"data-screen-id=\"cart\"" in html_dl.content
