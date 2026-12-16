"""Mockup security hardening (strict CSP) and network-isolated Playwright PNG/ZIP exporter."""

from __future__ import annotations

import io
import re
import zipfile
from typing import Any

STRICT_MOCKUP_CSP = (
    "default-src 'none'; "
    "script-src 'unsafe-inline'; "
    "style-src 'unsafe-inline'; "
    "img-src data:; "
    "font-src data:;"
)

_CSP_META_TAG = f'<meta http-equiv="Content-Security-Policy" content="{STRICT_MOCKUP_CSP}" />'


def inject_strict_csp(html: str) -> str:
    """Inject strict Content-Security-Policy meta tag into `<head>` for sandboxed preview."""
    if 'http-equiv="Content-Security-Policy"' in html:
        return html
    head_match = re.search(r"<head[^>]*>", html, re.IGNORECASE)
    if head_match:
        idx = head_match.end()
        return html[:idx] + "\n  " + _CSP_META_TAG + html[idx:]
    return _CSP_META_TAG + "\n" + html


def is_allowed_capture_url(url: str) -> bool:
    """Only allow inline/data/about URLs during headless Playwright capture (blocks all SSRF egress)."""
    lowered = url.strip().lower()
    return lowered.startswith(("about:", "data:", "blob:"))


def bundle_png_exports(
    *, slug: str, version_number: int, captures: list[tuple[str, bytes]]
) -> tuple[bytes, str, str]:
    """Return `(payload_bytes, media_type, filename)` — single `.png` for 1 screen, `.zip` for multi-screen."""
    if len(captures) == 1:
        _name, png_bytes = captures[0]
        return png_bytes, "image/png", f"{slug}-mockup-v{version_number}.png"

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for idx, (screen_id, png_bytes) in enumerate(captures, start=1):
            safe_id = re.sub(r"[^a-zA-Z0-9_-]+", "-", screen_id).strip("-") or f"screen-{idx}"
            zf.writestr(f"{idx:02d}-{safe_id}.png", png_bytes)
    return buf.getvalue(), "application/zip", f"{slug}-mockup-v{version_number}-screens.zip"


class PlaywrightExportUnavailableError(RuntimeError):
    """Raised when Playwright or Chromium binaries are not installed in the current environment."""


async def capture_mockup_pngs_isolated(
    *,
    html_content: str,
    screen_list: list[dict[str, Any]],
    slug: str,
    version_number: int,
    viewport_width: int = 1280,
    viewport_height: int = 800,
    timeout_ms: int = 15_000,
) -> tuple[bytes, str, str]:
    """
    Capture PNG screenshot(s) of a self-contained HTML mockup in headless Chromium with
    ALL outbound network requests aborted (SSRF protection) and strict per-screen timeouts.
    """
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise PlaywrightExportUnavailableError(
            "Playwright is not installed on this server. Install `playwright` and Chromium (`playwright install chromium`) to enable PNG export."
        ) from exc

    hardened_html = inject_strict_csp(html_content)
    screens = screen_list or [{"id": "screen-1", "title": "Main Screen"}]
    captures: list[tuple[str, bytes]] = []

    try:
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage"],
            )
            try:
                context = await browser.new_context(
                    viewport={"width": viewport_width, "height": viewport_height},
                    device_scale_factor=2,
                    offline=True,
                )
                page = await context.new_page()

                async def _block_network(route) -> None:
                    if is_allowed_capture_url(route.request.url):
                        await route.continue_()
                    else:
                        await route.abort("blockedbyclient")

                await page.route("**/*", _block_network)
                await page.set_content(hardened_html, wait_until="load", timeout=timeout_ms)

                for sc in screens:
                    sid = str(sc.get("id") or "screen")
                    await page.evaluate(
                        """(screenId) => {
                            if (typeof window.__switchScreen === 'function') {
                                window.__switchScreen(screenId);
                            }
                        }""",
                        sid,
                    )
                    png_bytes = await page.screenshot(full_page=True, timeout=timeout_ms)
                    captures.append((sid, png_bytes))
            finally:
                await browser.close()
    except PlaywrightExportUnavailableError:
        raise
    except Exception as exc:
        if "Executable doesn't exist" in str(exc):
            raise PlaywrightExportUnavailableError(
                "Playwright Chromium browser is not installed. Run `playwright install chromium` on the server."
            ) from exc
        raise RuntimeError(f"Headless PNG capture failed: {exc}") from exc

    return bundle_png_exports(slug=slug, version_number=version_number, captures=captures)
