# Specflow — AI Workspace for Product Managers

**Specflow** turns a raw product idea into a complete, versioned Product Requirements Document (PRD), interactive multi-screen UI mockups, a structured Jira Cloud backlog, and an executive presentation deck — all inside one unified workspace powered by your own Gemini, Claude, or GPT API keys.

---

## Core Modules

1. **Structured PRDs (`01 • PRD`)**
   - 4 PM-standard templates: **Standard Feature PRD**, **Lean One-Pager**, **Amazon PR/FAQ**, and **AI / ML Feature PRD**.
   - Chat-driven revisions with automatic immutable version history (`v1`, `v2`, ...) and side-by-side diff comparison.
   - One-click export to **Markdown (`.md`)**, **Word (`.docx`)**, **PDF (`.pdf`)**, or **Google Docs**.

2. **Interactive UI Mockups (`02 • Mockup`)**
   - Generates clickable multi-screen prototypes directly from your PRD.
   - Live Desktop / Mobile preview, Fullscreen mode, and download as `.html` or `.png`.

3. **Task Manager & Jira Cloud (`03 • Tasks`)**
   - Automatically ingests your PRD + UI Mockup to generate a zero-orphan **Epic → Story → Task** engineering backlog with story points and acceptance criteria.
   - Export to **Excel (`.xlsx`)** or push directly to **Jira Cloud** (REST API v3).

4. **Leadership Decks (`04 • Slides`)**
   - Generates stakeholder-ready 16:9 slide decks with 6 executive layouts and chat-based slide editing.
   - Export directly to **PowerPoint (`.pptx`)** or **Google Slides**.

---

## Architecture & Security

- **Multi-Agent Pipeline (LangGraph):** `Orchestrator → Worker → Validation` with automated quality checks, 2-retry self-correction, and 2-layer scope guardrails.
- **Encrypted BYOK:** User API keys (Gemini, Claude, GPT, Jira) are encrypted at rest with **AES-256-GCM** using per-record random nonces and never logged or returned in plaintext.
- **Google OAuth 2.0 + PKCE:** Basic profile sign-in with incremental Docs & Slides permissions requested only when exporting.
- **Tech Stack:**
  - **Frontend:** Next.js 15 (App Router, TypeScript, Tailwind CSS, shadcn/ui) — deployed on **Vercel**.
  - **Backend:** Python 3.12+, FastAPI, SQLAlchemy 2.0 (async), Alembic, LangGraph — deployed on **Render**.
  - **Database:** PostgreSQL (**Supabase** in production; SQLite for zero-config local dev).

---

## Local Development

### 1. Backend
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # Add your GOOGLE_CLIENT_ID & GOOGLE_CLIENT_SECRET
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

### 2. Frontend
```bash
cd frontend
npm install
npm run dev
```

Open [http://localhost:3000](http://localhost:3000).

---

## Production Deployment (Zero-Docker)

| Layer | Service | Notes |
|---|---|---|
| **Database** | [Supabase](https://supabase.com) | Free PostgreSQL — paste the Transaction Pooler URI into `DATABASE_URL` |
| **Backend API** | [Render](https://render.com) | Uses [`render.yaml`](./render.yaml) — auto-runs `alembic upgrade head` on boot |
| **Frontend** | [Vercel](https://vercel.com) | Set Root Directory to `frontend` and `NEXT_PUBLIC_API_URL` to your Render URL |
| **Auth** | Google Cloud OAuth 2.0 | Add your Vercel origin and Render callback URL to Authorized URIs |
