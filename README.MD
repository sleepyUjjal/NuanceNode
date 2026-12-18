# NuanceNode

NuanceNode is a structured claim-analysis system built for people who want more than a one-shot chatbot answer. Instead of responding with a single paragraph, it breaks a claim into multiple reasoning layers, compares source quality, examines the logic behind the claim, and produces a final verdict with a context tree and downloadable report.

## Why It Is Necessary

Information overload makes it easy to confuse confidence with accuracy. Viral claims, headlines, screenshots, and opinion threads often mix partial truth, weak evidence, emotional framing, and flawed reasoning. A normal chatbot can still be useful here, but it usually answers in one pass and in one voice. That often hides how it arrived at the conclusion.

NuanceNode is necessary because it is designed to slow that process down in a useful way:

- It separates fact extraction, source review, logic review, and belief dynamics instead of blending everything together.
- It gives users a structured explanation of why a claim may appear true, why it may be false, and what evidence is still missing.
- It preserves analysis history and lets users revisit past investigations instead of losing everything in a single chat thread.
- It produces a report-oriented output that is easier to review, compare, and share than a typical conversational answer.

In short, the goal is not just to answer a claim, but to make the reasoning inspectable.

## How It Works

NuanceNode uses a React frontend and a FastAPI backend with authenticated user history and report generation.

### High-Level Flow

1. A user signs in and submits a claim.
2. The backend runs a multi-step analysis pipeline.
3. The result is saved to the user’s history.
4. The frontend presents the verdict, node-by-node reasoning, and a context tree.
5. The user can download the analysis as a PDF report.

### Analysis Pipeline

The backend runs a three-call OpenRouter pipeline (GLM 5.3) and organizes the reasoning into multiple nodes:

- `Facts Node`
  Focuses on factual observations, supporting evidence, contradictions, and open questions.
- `Sources Node`
  Reviews the quality of available source signals and separates stronger sources from weaker or incomplete ones.
- `Logic Node`
  Tests whether the claim is actually supported by the evidence, and highlights assumptions, weaknesses, and fallacies.
- `Anatomy of Belief Node`
  Examines why people may believe or spread the claim, including emotional and cognitive factors.
- `Verdict Layer`
  Merges the above outputs into a final verdict and confidence score.
- `Context Tree`
  Shows the strongest arguments for and against the claim in a structured, inspectable format.

### Supporting Features

- User authentication and personal analysis history
- Claim retrieval from a user’s past analyses for better contextual continuity
- Live search context for source-aware review
- PDF report generation for saved analyses
- A staged frontend loader that makes long-running analysis easier to follow

## Who The Target Users Are

NuanceNode is best suited for people who need structured claim analysis rather than casual chat.

### Primary Users

- Students who want to examine news, viral claims, or controversial statements more critically
- Researchers and analysts who want a quick first-pass reasoning framework before deeper manual verification
- Journalists or content reviewers who need a repeatable way to inspect claims and weak evidence
- Educators teaching media literacy, critical thinking, or misinformation awareness
- Curious general users who want a more disciplined answer than a normal chatbot reply

### Especially Useful For

- Claims that spread because they sound plausible
- Topics where weak sources create false confidence
- Situations where users want to see reasoning structure, not just the final answer

## How It Is Different From Asking ChatGPT Or Gemini

Even with a strong prompt, ChatGPT or Gemini usually behave like highly capable general assistants. They are optimized to answer the user in a coherent and helpful way, but not necessarily to preserve a visible analysis structure every time.

NuanceNode is different by design.

### 1. It Is Workflow-Driven, Not Just Prompt-Driven

With a general chatbot, the quality of the answer depends heavily on the exact prompt, the follow-up questions, and whether the user knows how to ask for source separation, uncertainty handling, counterarguments, and reasoning checks.

NuanceNode bakes that structure into the system itself. The user does not need to manually prompt for:

- separate fact review
- source-quality analysis
- logic testing
- belief dynamics
- a context tree of arguments for and against the claim

### 2. It Produces Inspectable Reasoning

A good chatbot prompt can ask for a balanced answer, but the result is still often a single blended response. NuanceNode intentionally decomposes the analysis into explicit layers so the user can inspect where the verdict is coming from.

That makes it easier to ask:

- Is the weakness factual or logical?
- Are the sources poor, or is the claim merely incomplete?
- Is this persuasive because of evidence, or because of framing?

### 3. It Is Better For Repeatable Claim Reviews

Chatbots are conversation-first tools. NuanceNode is analysis-first. It stores past claims, keeps reports tied to a user account, and supports downloading a report. That makes it more useful when users want continuity, comparison, and review over time.

### 4. It Is More Explicit About Uncertainty

A general chatbot can sometimes sound polished even when evidence is weak. NuanceNode is built to surface uncertainty as part of the output. It is designed to show what is known, what is weak, what is missing, and why a claim may still feel convincing despite poor support.

### 5. It Is A Specialized Product, Not A General Assistant

ChatGPT and Gemini are broad tools for writing, coding, brainstorming, summarizing, and much more. NuanceNode is intentionally narrower. Its strength comes from being specialized for structured claim investigation.

That specialization is the difference:

- ChatGPT or Gemini answer many things well.
- NuanceNode is designed to investigate claims in a disciplined format.

## Current Stack

- Frontend: React + Vite
- Backend: FastAPI
- Database: SQLAlchemy + Supabase
- Model runtime: OpenRouter (`z-ai/glm-5.3`)
- Reporting: PDF generation

### Frontend: React + Vite

The frontend is built with React and bundled with Vite.

- React is used to create a modular interface for authentication, claim submission, history review, phase-based loading, report viewing, and PDF downloads.
- Vite keeps local development fast and lightweight, which is useful when iterating on UI behavior around long-running model calls.
- The frontend is intentionally structured around reusable modules so the product can evolve from a single-page prototype into a more maintainable application.

### Backend: FastAPI

The backend is built with FastAPI and acts as the orchestration layer for the entire system.

- It exposes the authentication routes, claim analysis route, user history route, and protected PDF download route.
- It coordinates the multi-step analysis pipeline instead of letting the frontend talk directly to the model layer.
- FastAPI is a good fit here because the project is API-first, typed, and structured around clear request-response flows.

### Database Layer: SQLAlchemy + MySQL / Supabase Postgres

NuanceNode uses SQLAlchemy as the ORM and can work with either MySQL or Supabase Postgres.

- SQLAlchemy handles the application-side models, sessions, and database interaction.
- Supabase Postgres stores users, analyzed claims, timestamps, and saved analysis reports.
- This matters because NuanceNode is not just a transient chatbot session. It keeps a user-linked history of investigations and supports revisiting previous reports.

### Hosted LLM Runtime: OpenRouter

The model layer calls OpenRouter's OpenAI-compatible chat completions endpoint with `z-ai/glm-5.3`, a reasoning model with a 1M-token context window.

- Each analysis makes three model calls: one combined analysis call (facts, sources, and logic), one belief-anatomy call, and one final verdict call.
- The verdict call is kept separate on purpose, so the final judgment is an independent second read of the collected evidence.
- Identical prompts are served from a short-lived in-process cache, so repeating the same claim does not re-bill the provider.

### Retrieval and Source Context

NuanceNode does not rely on a single prompt in isolation. It enriches the model with additional context before generating the final output.

- Prior user analysis history can be retrieved and reused as limited background context.
- Live search context is fetched to improve source awareness and reduce purely model-internal reasoning.
- This helps the verdict feel more grounded than a one-pass model answer.

### Report Generation

The system includes PDF report generation so an analysis becomes a reusable artifact rather than only an on-screen response.

- Each completed analysis can be downloaded as a formatted report.
- This makes the tool more useful for students, researchers, and reviewers who need to save or share investigations.

### Why This Stack Makes Sense For NuanceNode

This stack is well-suited to the product because each layer has a distinct responsibility:

- React handles the user experience and modular interface.
- FastAPI handles orchestration and API boundaries.
- SQLAlchemy and MySQL / Supabase Postgres handle persistence and user-linked history.
- OpenRouter (GLM 5.3) handles claim analysis and verdict scoring.
- The PDF layer turns the result into a usable report.

Together, the stack supports a product that is more structured, inspectable, and repeatable than a normal chatbot workflow.

## Setup

The project has two main parts:

- `backend/` for the FastAPI API, model orchestration, database access, and PDF generation
- `frontend/` for the React user interface

### Prerequisites

Before running the project, make sure you have:

- Python 3.11 or 3.12 recommended
- Node.js and npm
- A database connection, either:
  - MySQL running locally, or
  - a Supabase Postgres connection string
- An OpenRouter API key (`https://openrouter.ai/keys`)

### 1. Clone The Project

```bash
git clone "https://github.com/sleepyUjjal/NuanceNode.git"
cd NuanceNode
```

### 2. Set Up The Backend

Create a virtual environment and install the backend dependencies:

```bash
cd backend
python3 -m venv env
source env/bin/activate
pip install -r requirements.txt
```

### 3. Configure Backend Environment Variables

For local MySQL, configure the MySQL variables.

For Supabase, prefer a direct environment URL:

```env
DATABASE_URL="postgresql://postgres:YOUR_PASSWORD@db.YOUR_PROJECT_REF.supabase.co:5432/postgres"
```

The backend will automatically use `DATABASE_URL` when it is present.

### 4. Supabase Setup & RLS Hardening (Crucial)

If you are using Supabase, you must run the master setup script to ensure the security rules and table upgrades are applied. The backend creates tables on its own via SQLAlchemy, but it cannot apply security rules.

Run the SQL in:

- [01_master_setup.sql](NuanceNode/backend/sql/01_master_setup.sql)

This script is fully idempotent. It will:
- Safely update the database for the 3-table robust Auth system.
- Enable RLS on `public.users` and `public.chats`.
- Revoke `anon` and `authenticated` access from those tables to prevent unauthorized public read/writes via the Supabase Javascript API.
- Keep server-side `service_role` access available for FastAPI.

Create a `backend/.env` file with values like these:

```env
# Fast API & Security
JWT_SECRET_KEY="your-secret-key"
JWT_ALGORITHM="HS256"
JWT_EXPIRATION_TIME_MINUTES=1440

# Database
DB_USER="your_mysql_user"
DB_PASSWORD="your_mysql_password"
DB_HOST="localhost"
DB_NAME="nuancenode_db"

# Authentication Features
SMTP_EMAIL="your.email@gmail.com"
SMTP_PASSWORD="your-16-digit-app-password"
GOOGLE_CLIENT_ID="your-client-id.apps.googleusercontent.com"

# LLM (OpenRouter)
OPENROUTER_API_KEY="sk-or-v1-your-key"
OPENROUTER_MODEL="z-ai/glm-5.3"
OPENROUTER_TEMPERATURE=0.1
OPENROUTER_MAX_TOKENS=8000
OPENROUTER_REASONING_EFFORT="low"

API_BASE_URL="http://127.0.0.1:8000"
FRONTEND_BASE_URL="http://localhost:5173"
ALLOWED_ORIGINS="http://localhost:5173"
```

Notes:

- `JWT_SECRET_KEY` is required.
- `DB_NAME` should already exist in MySQL before you start the app.
- `OPENROUTER_API_KEY` is required for claim analysis.
- `OPENROUTER_MODEL` must be a model slug available on OpenRouter; `z-ai/glm-5.3` is the default.

### 4. Prepare The MySQL Database

Create the database in MySQL if it does not already exist:

```sql
CREATE DATABASE nuancenode_db;
```

The backend currently creates the tables on startup.

### 5. Configure The Model Provider

Create an API key at `https://openrouter.ai/keys` and set it in `backend/.env`:

```env
OPENROUTER_API_KEY="sk-or-v1-your-key"
OPENROUTER_MODEL="z-ai/glm-5.3"
```

Optional tuning:

- `OPENROUTER_REASONING_EFFORT` — `minimal`, `low` (default), `medium`, `high`, or `max`. GLM 5.3 always reasons and cannot disable it, so this only controls how many tokens it spends doing so. Setting `off` omits the parameter and lets the provider default apply.
- `OPENROUTER_MAX_TOKENS` — output cap per call (default `8000`).
- `OPENROUTER_TIMEOUT` — request timeout in seconds (default `120`).
- `OPENROUTER_CACHE_TTL_SECONDS` — how long identical prompts are served from the in-process response cache (default `3600`; `0` disables it).

### 6. Run The Backend

From the `backend/` folder:

```bash
source env/bin/activate
uvicorn main:app --reload
```

The backend should start on:

```text
http://127.0.0.1:8000
```

### 7. Set Up The Frontend

In a new terminal:

```bash
cd frontend
npm install
```

If needed, create a frontend environment file such as `frontend/.env`:

```env
VITE_API_URL="http://127.0.0.1:8000"
VITE_GOOGLE_CLIENT_ID="your-client-id.apps.googleusercontent.com"
```

### 8. Run The Frontend

From the `frontend/` folder:

```bash
npm run dev
```

The frontend should start on:

```text
http://localhost:5173
```

### 9. Typical Local Run Flow

To run the project locally, you generally need three things active at the same time:

1. MySQL
2. An OpenRouter API key in `backend/.env`
3. Backend and frontend dev servers

### 10. Useful Commands

Backend:

```bash
cd backend
source env/bin/activate
uvicorn main:app --reload
```

Frontend:

```bash
cd frontend
npm run dev
npm run build
npm run lint
```

Model configuration check (run from `backend/`):

```bash
python -c "from services.llm_config import load_config; print(load_config().model)"
```

### 11. Setup Notes

- If the backend fails on startup, first check MySQL connection settings.
- If an analysis comes back as `Unverified` with an OpenRouter diagnostic in the report, check `OPENROUTER_API_KEY`, provider quota, and that `OPENROUTER_MODEL` is a valid OpenRouter slug.
- If login or analysis requests fail from the frontend, check that `VITE_API_URL` points to the backend correctly.
- If you use a different local port for frontend or backend, update the corresponding environment variables. If the browser loads the app from an origin that is not in `ALLOWED_ORIGINS` (for example `vite preview` on `http://localhost:4173`), requests fail with a CORS error — add that origin to the comma-separated list.
- It is a good idea to keep `.env` files out of version control and use sample values only in documentation.

## Docker And Vercel Deployment

The repository ships a root `Dockerfile` that builds the React app and serves it from FastAPI, so one container is the entire product: API and frontend on the same origin.

### Build And Run Locally

```bash
docker build -t nuancenode .
docker run --rm -p 8080:80 --env-file backend/.env \
  -e ALLOWED_HOSTS="localhost,127.0.0.1" \
  nuancenode
```

Then open `http://localhost:8080`. Swagger UI lives at `/api/docs` (the frontend owns `/docs`), and the OpenAPI schema is at `/openapi.json`.

Notes:

- `PORT` defaults to `80` inside the image because Vercel routes to port 80 unless `PORT` is set. Locally, map it: `-p 8080:80`.
- The frontend is built with an empty `VITE_API_URL`, so it calls its own origin. No CORS setup is needed in a single-container deployment.
- Optional build arg: `--build-arg VITE_GOOGLE_CLIENT_ID=...` to enable Google sign-in in the built bundle.
- Report files are written under `REPORTS_DIR` (default `/tmp/nuancenode_reports` in the image). That directory is ephemeral — configure `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` so PDFs persist in Supabase Storage.
- Request logs and the rate limiter work per instance. Set `REDIS_URL` if you scale past one instance.

### Deploy To Vercel

Vercel builds a root `Dockerfile` as a Container Function, and `vercel.json` selects the container preset so the right entry point is used.

```bash
npm i -g vercel
vercel deploy --prod
```

Set these environment variables in the Vercel project (Settings → Environment Variables):

| Variable | Why |
|---|---|
| `DATABASE_URL` | Postgres connection string (Supabase or any host) |
| `JWT_SECRET_KEY` | Signs auth tokens (required) |
| `OPENROUTER_API_KEY` | Model provider key |
| `OPENROUTER_MODEL` | `z-ai/glm-5.3` by default |
| `OPENROUTER_REASONING_EFFORT` | `low` (default), `medium`, `high`, `max` |
| `ALLOWED_HOSTS` | Must include your deployment host(s), e.g. `*.vercel.app` — the default only allows `localhost,127.0.0.1` |
| `SMTP_EMAIL`, `SMTP_PASSWORD` | Verification / reset emails |
| `GOOGLE_CLIENT_ID` | Google sign-in |
| `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` | Persisting PDFs across instances |

Things to keep in mind on Vercel:

- Container Functions are stateless: in-memory caches and rate limits are per instance, and `/tmp` does not survive an instance.
- Hobby allows 300 seconds per request; a claim analysis makes three model calls, so keep an eye on timeouts if you raise `OPENROUTER_REASONING_EFFORT`.
- Idle instances scale to zero after five minutes; the first request after that is a cold start.

## Project Goal

NuanceNode is not trying to replace expert fact-checkers, researchers, or formal verification. Its purpose is to help users reason better, inspect claims more carefully, and reduce the chance of accepting confident-sounding misinformation at face value.

The core idea is simple:

Ask less like a chatbot. Investigate more like a system.
