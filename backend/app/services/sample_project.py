"""Rich sample project seeder ('Checkout Flow v2') for zero-friction first-time demos."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    MockupVersion,
    PRDVersion,
    PresentationVersion,
    Project,
    TaskBatchVersion,
)

SAMPLE_PRD_V1 = """## 1. Overview
Redesign the legacy 5-step e-commerce checkout into a streamlined single-page experience to reduce mobile cart abandonment and accelerate order completion.
- Out of Scope: Subscription billing and multi-currency FX settlements.

## 2. Problem Statement
68% of mobile shoppers abandon checkout between Shipping and Payment due to 18 manual form fields, mandatory account creation, and slow inline validation.

## 3. Goals & Success Metrics
- Primary KPI: Reduce mobile checkout abandonment by 15% within 60 days of launch.
- Primary KPI: Cut median checkout completion time from 112s to under 45s.
- Guardrail: Maintain payment authorization success rate above 98.5%.

## 4. User Personas & Flows
- Guest Mobile Shopper: Cart Summary -> Email & Shipping Autocomplete -> Card Payment -> Order Confirmed.
- Returning Member: Auto-fills saved shipping address and default card.

## 5. Functional Requirements / User Stories
- US-1 (Critical): As a guest shopper, I can complete checkout without creating a password.
- US-2 (High): As a shopper, I see real-time inline validation for shipping address and card numbers.
- US-3 (Medium): As a shopper, I receive an instant order confirmation screen and email receipt.

## 6. Edge Cases & Non-Functional Requirements
- Graceful retry banner on 3DS timeout or flaky mobile networks.
- Page LCP under 1.5s on 4G mobile; PCI-DSS SAQ-A compliant tokenization.

## 7. Risks & Assumptions
- Risk: Address autocomplete API latency. Mitigation: Cache recent zip prefixes and allow manual entry.
- Assumption: Existing Stripe gateway credentials remain active.
"""

SAMPLE_PRD_V2 = """## 1. Overview
Redesign the legacy 5-step e-commerce checkout into a unified single-page experience featuring **1-Click Express Wallets (Apple Pay, Google Pay, UPI)** to dramatically reduce mobile cart abandonment.
- Out of Scope: Subscription billing and multi-currency FX settlements.

## 2. Problem Statement
68% of mobile shoppers abandon checkout between Shipping and Payment due to 5-step form fatigue, mandatory account creation, and lack of native express wallet options—costing an estimated $1.4M/quarter in recoverable mobile GMV.

## 3. Goals & Success Metrics
- Primary KPI: Reduce mobile cart abandonment by **28%** (up from 15% in v1) within 60 days.
- Primary KPI: Cut median checkout completion time from 112s to **under 25s** for Express Pay users.
- Adoption KPI: Achieve 40%+ Express Wallet share on mobile devices.
- Guardrail: Maintain payment authorization success rate above 98.5% with zero duplicate charges.

## 4. User Personas & Flows
- Express Mobile Shopper: Cart Summary -> taps 1-Click Apple Pay / UPI -> biometric confirm -> Order Confirmed with live ETA.
- Guest Card Shopper: Unified single-page form with address autocomplete, promo code engine, and inline card validation.

## 5. Functional Requirements / User Stories
- US-1 (Critical): As a shopper, I can complete purchase in 1 click using Apple Pay, Google Pay, or UPI.
- US-2 (Critical): As a guest shopper, I can check out without account registration.
- US-3 (High): As a shopper, I can apply promo codes and see instant tax and shipping recalculation.
- US-4 (Medium): As a shopper, I receive an interactive Order Confirmation screen with live delivery ETA.

## 6. Edge Cases & Non-Functional Requirements
- Fallback seamlessly to standard card form if the Express Wallet sheet is dismissed.
- Enforce Redis idempotency keys on all payment intents to prevent duplicate charges.
- Page LCP < 1.2s on 4G mobile; WCAG 2.1 AA keyboard/screen-reader accessibility; PCI-DSS SAQ-A compliant.

## 7. Risks & Assumptions
- Risk: Regional UPI / Apple Pay merchant verification lead times. Mitigation: Submit compliance in Week 1 and launch behind a feature flag.
- Assumption: Stripe Payment Element v3 supports all target express methods.
"""

SAMPLE_MOCKUP_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<style>
  * { box-sizing: border-box; font-family: -apple-system, BlinkMacSystemFont, 'Inter', sans-serif; }
  body { margin: 0; background: #f4f4f5; color: #18181b; padding: 18px; }
  .shell { max-width: 760px; margin: 0 auto; background: #fff; border-radius: 16px; border: 1px solid #e4e4e7; overflow: hidden; box-shadow: 0 6px 24px rgba(0,0,0,0.05); }
  .top-tabs { display: flex; gap: 6px; padding: 12px 16px; background: #fafafa; border-bottom: 1px solid #e4e4e7; flex-wrap: wrap; align-items: center; justify-content: space-between; }
  .tab-group { display: flex; gap: 6px; flex-wrap: wrap; }
  .tab-btn { border: 1px solid #e4e4e7; background: #fff; color: #52525b; padding: 6px 12px; border-radius: 8px; font-size: 12px; font-weight: 600; cursor: pointer; }
  .tab-btn.active { background: #4f46e5; color: #fff; border-color: #4f46e5; }
  .screen { display: none; padding: 22px; }
  .screen.active { display: block; }
  h2 { margin: 0 0 4px; font-size: 18px; }
  .sub { margin: 0 0 16px; font-size: 13px; color: #71717a; }
  .item { display: flex; justify-content: space-between; align-items: center; padding: 12px 14px; border: 1px solid #e4e4e7; border-radius: 12px; margin-bottom: 10px; }
  .qty-wrap { display: inline-flex; align-items: center; gap: 10px; border: 1px solid #e4e4e7; border-radius: 8px; padding: 4px 10px; font-size: 13px; }
  .qty-btn { border: none; background: transparent; cursor: pointer; font-weight: 700; color: #3f3f46; font-size: 15px; }
  .summary { background: #fafafa; border: 1px solid #e4e4e7; border-radius: 12px; padding: 14px; margin-top: 14px; }
  .row { display: flex; justify-content: space-between; font-size: 13px; margin-bottom: 6px; color: #52525b; }
  .row.total { font-weight: 700; font-size: 15px; color: #18181b; border-top: 1px solid #e4e4e7; padding-top: 8px; margin-top: 8px; margin-bottom: 0; }
  .btn-primary { width: 100%; margin-top: 14px; padding: 12px; border: none; border-radius: 10px; background: #4f46e5; color: #fff; font-weight: 600; font-size: 14px; cursor: pointer; }
  .express-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-bottom: 16px; }
  .express-btn { padding: 12px; border-radius: 10px; border: 1px solid #18181b; background: #18181b; color: #fff; font-weight: 600; font-size: 13px; cursor: pointer; }
  .express-btn.upi { background: #fff; color: #18181b; border-color: #d4d4d8; }
  .field { width: 100%; padding: 10px 12px; border: 1px solid #d4d4d8; border-radius: 8px; font-size: 13px; margin-bottom: 10px; }
  .success-box { text-align: center; padding: 24px 12px; }
  .check { width: 52px; height: 52px; border-radius: 999px; background: #dcfce7; color: #16a34a; display: inline-flex; align-items: center; justify-content: center; font-size: 24px; font-weight: 700; margin-bottom: 12px; }
</style>
</head>
<body>
  <div class="shell">
    <div class="top-tabs">
      <div class="tab-group">
        <button class="tab-btn active" data-tab="cart" onclick="window.__switchScreen('cart')">1. Cart Summary</button>
        <button class="tab-btn" data-tab="payment" onclick="window.__switchScreen('payment')">2. 1-Click Payment</button>
        <button class="tab-btn" data-tab="confirmed" onclick="window.__switchScreen('confirmed')">3. Order Confirmed</button>
      </div>
      <span style="font-size:11px;color:#71717a;font-weight:500;">Specflow Sample Prototype</span>
    </div>

    <section class="screen active" data-screen-id="cart" data-screen-title="Cart Summary">
      <h2>Your Cart</h2>
      <p class="sub">Single-page checkout with instant subtotal calculation.</p>
      <div class="item">
        <div><strong>AeroRun Trail Shoes</strong><div style="font-size:12px;color:#71717a;">Size 10 • Obsidian</div></div>
        <div class="qty-wrap">
          <button class="qty-btn" onclick="updateQty(-1)">−</button>
          <span id="qty">1</span>
          <button class="qty-btn" onclick="updateQty(1)">+</button>
        </div>
        <strong id="line-price">$128.00</strong>
      </div>
      <div class="summary">
        <div class="row"><span>Subtotal</span><span id="subtotal">$128.00</span></div>
        <div class="row"><span>Express Shipping</span><span style="color:#059669;font-weight:600;">FREE</span></div>
        <div class="row"><span>Estimated Tax (8%)</span><span id="tax">$10.24</span></div>
        <div class="row total"><span>Total</span><span id="total">$138.24</span></div>
      </div>
      <button class="btn-primary" onclick="window.__switchScreen('payment')">Proceed to 1-Click Payment →</button>
    </section>

    <section class="screen" data-screen-id="payment" data-screen-title="1-Click Payment">
      <h2>Express Checkout</h2>
      <p class="sub">Pay in 1 click or continue as a guest—no account required.</p>
      <div class="express-grid">
        <button class="express-btn" onclick="window.__switchScreen('confirmed')"> Apple Pay (1-Click)</button>
        <button class="express-btn upi" onclick="window.__switchScreen('confirmed')">⚡ UPI Instant Pay</button>
      </div>
      <input class="field" type="email" placeholder="Guest Email (for receipt)" value="alex.morgan@example.com" />
      <input class="field" type="text" placeholder="Shipping Address (Autocomplete)" value="742 Evergreen Terrace, San Francisco, CA" />
      <button class="btn-primary" onclick="window.__switchScreen('confirmed')">Complete Order • <span id="pay-total">$138.24</span></button>
    </section>

    <section class="screen" data-screen-id="confirmed" data-screen-title="Order Confirmed">
      <div class="success-box">
        <div class="check">✓</div>
        <h2>Order #SF-84920 Confirmed</h2>
        <p class="sub">Estimated Delivery: <strong>Tomorrow by 6:00 PM</strong></p>
        <div class="summary" style="text-align:left;max-width:420px;margin:16px auto;">
          <div class="row"><span>Payment Method</span><strong>Apple Pay (1-Click)</strong></div>
          <div class="row"><span>Checkout Time</span><strong style="color:#059669;">18 seconds</strong></div>
        </div>
        <button class="btn-primary" style="max-width:240px;" onclick="window.__switchScreen('cart')">Back to Cart</button>
      </div>
    </section>
  </div>
  <script>
    let qty = 1;
    function updateQty(delta) {
      qty = Math.max(1, qty + delta);
      const sub = qty * 128;
      const tax = +(sub * 0.08).toFixed(2);
      const tot = (sub + tax).toFixed(2);
      document.getElementById('qty').textContent = qty;
      document.getElementById('line-price').textContent = '$' + sub.toFixed(2);
      document.getElementById('subtotal').textContent = '$' + sub.toFixed(2);
      document.getElementById('tax').textContent = '$' + tax.toFixed(2);
      document.getElementById('total').textContent = '$' + tot;
      document.getElementById('pay-total').textContent = '$' + tot;
    }
    window.__switchScreen = function(id) {
      document.querySelectorAll('[data-screen-id]').forEach(el => {
        el.classList.toggle('active', el.getAttribute('data-screen-id') === id);
      });
      document.querySelectorAll('[data-tab]').forEach(btn => {
        btn.classList.toggle('active', btn.getAttribute('data-tab') === id);
      });
    };
  </script>
</body>
</html>"""

SAMPLE_TASKS_JSON = {
    "issues": [
        {
            "id": "EP-1", "issue_type": "Epic", "parent_id": "",
            "summary": "Unified Guest Checkout Core",
            "description": "Single-page checkout cart, address autocomplete, and idempotent session backend.",
            "acceptance_criteria": "Guest shoppers complete checkout in <45s with zero mandatory account creation.",
            "priority": "Critical", "story_points": None, "labels": ["Core"],
        },
        {
            "id": "ST-101", "issue_type": "Story", "parent_id": "EP-1",
            "summary": "Single-page Cart & Order Summary UI",
            "description": "Implement responsive Cart Summary screen from Mockup v1 with live quantity & tax totals.",
            "acceptance_criteria": "Quantity stepper recalculates subtotal and tax in real time across desktop and 390px mobile.",
            "priority": "High", "story_points": 5, "labels": ["UI • Mockup"],
        },
        {
            "id": "TK-1001", "issue_type": "Task", "parent_id": "ST-101",
            "summary": "Build accessible quantity stepper & subtotal calculator",
            "description": "Create React state & keyboard-accessible +/- controls with min=1 clamping.",
            "acceptance_criteria": "Unit tests cover quantity increment/decrement and tax rounding.",
            "priority": "High", "story_points": None, "labels": ["Frontend"],
        },
        {
            "id": "TK-1002", "issue_type": "Task", "parent_id": "ST-101",
            "summary": "Implement responsive Cart Summary card layout",
            "description": "Style cart line items and sticky mobile summary bar matching Mockup v1.",
            "acceptance_criteria": "Passes visual QA on 390px, 768px, and 1440px viewports.",
            "priority": "Medium", "story_points": None, "labels": ["UI • Mockup"],
        },
        {
            "id": "ST-102", "issue_type": "Story", "parent_id": "EP-1",
            "summary": "Idempotent Checkout Session API",
            "description": "Backend checkout session endpoint with Redis idempotency keys preventing duplicate charges.",
            "acceptance_criteria": "Duplicate POST requests with identical idempotency key return cached PaymentIntent.",
            "priority": "Critical", "story_points": 5, "labels": ["Backend"],
        },
        {
            "id": "TK-1003", "issue_type": "Task", "parent_id": "ST-102",
            "summary": "Implement Redis idempotency middleware & session schema",
            "description": "Store idempotency key TTL 24h in Redis and link to CheckoutSession table.",
            "acceptance_criteria": "Concurrency test confirms zero duplicate PaymentIntents under race conditions.",
            "priority": "Critical", "story_points": None, "labels": ["Backend"],
        },
        {
            "id": "EP-2", "issue_type": "Epic", "parent_id": "",
            "summary": "1-Click Express Wallets (Apple Pay / UPI)",
            "description": "Native Express Wallet bar, Stripe Payment Element v3, and graceful fallback.",
            "acceptance_criteria": "40%+ mobile shoppers can complete biometric 1-click checkout in <25s.",
            "priority": "Critical", "story_points": None, "labels": ["Payments"],
        },
        {
            "id": "ST-201", "issue_type": "Story", "parent_id": "EP-2",
            "summary": "Express Pay Action Bar & Device Capability Detection",
            "description": "Render Apple Pay / Google Pay / UPI buttons conditionally based on device support.",
            "acceptance_criteria": "Unsupported devices fall back cleanly to guest card form without errors.",
            "priority": "Critical", "story_points": 5, "labels": ["UI • Mockup"],
        },
        {
            "id": "TK-2001", "issue_type": "Task", "parent_id": "ST-201",
            "summary": "Integrate Stripe Payment Element v3 Express Checkout buttons",
            "description": "Wire Apple Pay & UPI wallet sheets with dismissal fallback handler.",
            "acceptance_criteria": "Dismissing biometric sheet preserves form state and highlights card fallback.",
            "priority": "Critical", "story_points": None, "labels": ["Frontend"],
        },
        {
            "id": "TK-2002", "issue_type": "Task", "parent_id": "ST-201",
            "summary": "Add checkout funnel drop-off telemetry events",
            "description": "Emit cart_viewed, express_clicked, payment_succeeded, and fallback_used events.",
            "acceptance_criteria": "Events verified in staging analytics dashboard with zero PII leakage.",
            "priority": "Medium", "story_points": None, "labels": ["Analytics"],
        },
    ]
}

SAMPLE_SLIDES = [
    {
        "type": "title",
        "tag": "EXECUTIVE BRIEF • Q1",
        "title": "Checkout Flow v2",
        "subtitle": "Reducing Mobile Cart Abandonment by 28% with 1-Click Express Pay",
        "metrics": [
            {"label": "Target Conversion Lift", "value": "+28%"},
            {"label": "Median Checkout Time", "value": "< 25s"},
            {"label": "Delivery Horizon", "value": "6 Weeks"},
        ],
    },
    {
        "type": "problem",
        "tag": "01 • PROBLEM STATEMENT",
        "title": "Why Mobile Shoppers Drop Off Today",
        "bullets": [
            "68% mobile cart abandonment occurs between Shipping and Payment.",
            "Legacy 5-step flow demands 18 manual fields and forces account creation.",
            "Zero support for native 1-click wallets (Apple Pay, Google Pay, UPI).",
            "Estimated $1.4M/quarter in recoverable mobile GMV lost to friction.",
        ],
        "callout": {"value": "68%", "label": "Current Mobile Drop-off Rate"},
    },
    {
        "type": "solution",
        "tag": "02 • PROPOSED SOLUTION",
        "title": "Unified Single-Page + 1-Click Express Pay",
        "cards": [
            {"title": "1-Click Express Wallets", "desc": "Native Apple Pay, Google Pay & UPI biometric checkout in under 25 seconds."},
            {"title": "Frictionless Guest Flow", "desc": "Zero mandatory sign-up with address autocomplete and inline validation."},
            {"title": "Real-Time Transparency", "desc": "Live tax, shipping, and promo totals with an interactive Order Confirmed ETA."},
        ],
    },
    {
        "type": "roadmap",
        "tag": "03 • DELIVERY ROADMAP",
        "title": "6-Week Phased Execution Plan",
        "phases": [
            {"phase": "Weeks 1–2", "title": "Core Guest Flow", "desc": "Single-page cart, address autocomplete & idempotent session API."},
            {"phase": "Weeks 3–4", "title": "Express Wallets", "desc": "Apple Pay, UPI integration, Stripe webhooks & 3DS fallback."},
            {"phase": "Weeks 5–6", "title": "Rollout & Telemetry", "desc": "10% -> 100% A/B ramp, funnel telemetry & conversion readout."},
        ],
    },
    {
        "type": "risks",
        "tag": "04 • RISKS & LEADERSHIP ASK",
        "title": "Mitigations & Go / No-Go Decision",
        "risks": [
            {"risk": "Regional UPI / Apple Pay merchant verification delays", "mitigation": "Submit compliance in Week 1; launch behind a feature flag."},
            {"risk": "Duplicate charges on flaky mobile networks", "mitigation": "Enforce strict Redis idempotency keys on all PaymentIntents."},
        ],
        "ask": "Leadership Ask: Approve 2 FE + 2 BE engineers for Sprint 1 kickoff on Monday.",
    },
]


async def create_sample_project_for_user(db: AsyncSession, user_id: str) -> Project:
    """Seed a complete 4-module sample project so new visitors can explore Specflow immediately."""
    project = Project(user_id=user_id, name="Checkout Flow v2 (Sample)")
    db.add(project)
    await db.flush()

    prd_v1 = PRDVersion(
        project_id=project.project_id,
        version_number=1,
        chat_history=[
            {
                "role": "user",
                "prompt": "Draft a Standard Feature PRD to redesign our 5-step checkout into a single-page guest flow.",
                "template": "standard",
                "version": 1,
                "model": "Sample Showcase",
                "validation_passed": True,
                "validation_errors": [],
            }
        ],
        content_markdown=SAMPLE_PRD_V1,
        model_used="Sample Showcase",
    )
    prd_v2 = PRDVersion(
        project_id=project.project_id,
        version_number=2,
        chat_history=[
            prd_v1.chat_history[0],
            {
                "role": "user",
                "prompt": "Add 1-Click Express Wallets (Apple Pay, Google Pay, UPI), promo codes, and raise conversion target to 28%.",
                "template": "standard",
                "version": 2,
                "model": "Sample Showcase",
                "validation_passed": True,
                "validation_errors": [],
            },
        ],
        content_markdown=SAMPLE_PRD_V2,
        model_used="Sample Showcase",
    )
    db.add_all([prd_v1, prd_v2])
    await db.flush()

    mockup_v1 = MockupVersion(
        project_id=project.project_id,
        prd_version_id=prd_v2.version_id,
        version_number=1,
        chat_history=[
            {
                "role": "user",
                "prompt": "Generate a 3-screen interactive checkout prototype (Cart Summary, 1-Click Payment, Order Confirmed).",
                "version": 1,
                "model": "Sample Showcase",
                "validation_passed": True,
                "validation_errors": [],
            }
        ],
        html_content=SAMPLE_MOCKUP_HTML,
        screen_list_json=[
            {"id": "cart", "title": "Cart Summary"},
            {"id": "payment", "title": "1-Click Payment"},
            {"id": "confirmed", "title": "Order Confirmed"},
        ],
        model_used="Sample Showcase",
    )
    db.add(mockup_v1)
    await db.flush()

    tasks_v1 = TaskBatchVersion(
        project_id=project.project_id,
        prd_version_id=prd_v2.version_id,
        mockup_id=mockup_v1.mockup_id,
        version_number=1,
        chat_history=[
            {
                "role": "user",
                "prompt": "Break down PRD v2 + Mockup v1 into Epics, Stories, and granular engineering Tasks.",
                "version": 1,
                "model": "Sample Showcase",
                "validation_passed": True,
                "validation_errors": [],
            }
        ],
        tasks_json=SAMPLE_TASKS_JSON,
        jira_sync_metadata=None,
        model_used="Sample Showcase",
    )
    deck_v1 = PresentationVersion(
        project_id=project.project_id,
        prd_version_id=prd_v2.version_id,
        version_number=1,
        chat_history=[
            {
                "role": "user",
                "prompt": "Build a 5-slide executive leadership deck for Q1 sprint approval.",
                "version": 1,
                "model": "Sample Showcase",
                "validation_passed": True,
                "validation_errors": [],
            }
        ],
        slides_json=SAMPLE_SLIDES,
        export_status=None,
        model_used="Sample Showcase",
    )
    db.add_all([tasks_v1, deck_v1])
    await db.commit()
    await db.refresh(project)
    return project
