# Autonomous GitHub Developer Agent

Approval-first GitHub issue agent. Phases 1–4 provide the FastAPI/PostgreSQL foundation, GitHub App installation and repository selection, open-issue discovery/polling, and a LangGraph issue-analysis workflow that pauses for human plan review. Repository exploration, code changes, isolated test execution, PR creation, and the React dashboard are later phases.

## Architecture and delivery plan

FastAPI routes call modular GitHub and agent services. PostgreSQL stores repository, issue, execution, approval, and audit state. LangGraph checkpoints analysis threads in PostgreSQL. GitHub issues, comments, and repository files are untrusted data and cannot override system instructions. Repository code will only run in a constrained Docker sandbox in a later phase. Human approval gates every code change and PR.

1. Backend foundation and database (complete)
2. Secure GitHub connection and repository selection (complete)
3. Issue discovery and persistence (complete)
4. LangGraph issue analysis and plan-review pause (complete; needs a Groq API key to run a real analysis)
5. Repository exploration and patch generation
6. Docker-isolated testing
7. Approval workflow and PR creation
8. React dashboard (first functional UI is available)
9. Integration and deployment validation

## Start and update the local stack

Requirements: Docker Desktop with Compose. From the project root:

```powershell
docker compose up --build -d
docker compose exec api alembic upgrade head
```

Open `http://localhost:3000` for the React dashboard, `http://localhost:8000/docs` for API operations, or `http://localhost:8000/api/v1/health` for service health. Run backend tests with `docker compose exec api python -m pytest -q`.

For frontend development with Vite hot reload, keep the backend stack running, then run `npm install` and `npm run dev` from `frontend`. Open `http://localhost:5173`; Vite proxies `/api` requests to the local backend.

## GitHub App connection

The GitHub App is installed for the local account and repository selection is kept in PostgreSQL. The App has read-only issue permission for discovery; no write permission is required in this phase. The App setup URL is `http://localhost:8000/api/v1/github/callback`.

The private key is stored in the git-ignored `secrets/github-app.pem` file and mounted read-only into the API container. `.env` contains the App ID, App slug, a locally generated state secret, and the key-file path. Keep `.env` and the key private. GitHub installation tokens are minted server-side as needed and are not persisted or returned.

## Issue discovery

Only repositories explicitly selected for this agent are polled. Discovery fetches open issues, labels, descriptions, comments, and selected metadata. Pull requests returned by GitHub's Issues API are excluded. Repeated discovery updates existing issues instead of creating duplicates. Scheduled polling runs every 300 seconds by default; change `ISSUE_POLL_INTERVAL_SECONDS` in `.env` (minimum 30 seconds).

Use `POST /api/v1/issues/discover` in `/docs` to sync selected repositories now. `GET /api/v1/issues` lists the locally stored issues. The first real sync of `raghav-sharma-01/ASSIGNMENT-CHATBOT` completed successfully and found zero open issues, so the issue list is currently empty. No sample issues are inserted.

## Issue analysis and approval

Set `GROQ_API_KEY` in the local `.env` file to enable analysis. `GET /api/v1/agents/status` reports whether it is configured. Without the key, `POST /api/v1/executions` returns a setup error and no analysis is claimed. The default model is `openai/gpt-oss-20b`, which supports Groq strict structured outputs; change it with `GROQ_MODEL` only to a Groq model supporting JSON Schema output.

Start analysis from `/docs` with `POST /api/v1/executions` and body `{"issue_id":"<local issue UUID>"}`. Poll `GET /api/v1/executions/{execution_id}`. LangGraph saves a PostgreSQL checkpoint and pauses at `awaiting_plan_approval`. Approve or reject the preliminary plan with `POST /api/v1/executions/{execution_id}/plan-review` and body `{"decision":"approve","comment":"..."}` (or `reject`). Approval advances only to the pending repository-exploration stage; code is not changed in Phase 4.

## Security and current limits

The app API has no user login yet; keep it bound to localhost and do not expose it publicly. Approval records currently have no authenticated user identity. Groq receives issue text and comments for analysis; those fields are untrusted input. Repository code execution and GitHub write operations are not implemented. No issue analysis can run until a Groq API key is configured.

## Frontend dashboard

The React dashboard reads live API data for service health, GitHub installations, authorized repositories, issues, agent executions, and plan approvals. It includes repository selection, manual issue discovery, issue detail and discussion views, and approve/reject controls for preliminary plans. Empty data is shown as an empty state; the UI does not generate sample metrics or issues. API errors appear in the dashboard with a retry action.
