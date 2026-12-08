# Autonomous GitHub Developer Agent

An approval-first agent that discovers GitHub issues, analyzes them with Groq, inspects repository code, proposes a patch, runs detected tests in a restricted Docker container, and can open a pull request after a human approves the change.

The application uses React + Vite, FastAPI, PostgreSQL, LangGraph checkpoints, the GitHub App API, and the Groq OpenAI-compatible API. No OpenAI API key is used.

## Workflow

1. Install the GitHub App and select repositories.
2. Discover open issues through signed GitHub issue webhooks (optional) and scheduled polling.
3. Start analysis from the Issues page. Groq returns a structured issue analysis and preliminary plan.
4. Approve or reject that plan. Approval allows the agent to inspect source files and generate a patch; it does not publish code.
5. Review the evidence, full diff, and actual isolated test output in **Approvals** or **Agent activity**.
6. Approve the diff to create a branch, commit, and pull request, or reject it. The agent never merges a PR.

If tests fail or no supported test suite is found, the dashboard asks for explicit acknowledgement before it will accept change approval. The PR body reports test status. GitHub write permissions are required for the final stage.

## Start locally

Requirements: Docker Desktop with Compose v2. From the project root:

```powershell
# Only if you do not already have a configured .env:
Copy-Item .env.example .env
# Set the values described below in .env
docker compose up --build -d
docker compose exec api alembic upgrade head
```

Open the dashboard at `http://localhost:3000`, API docs at `http://localhost:8000/docs`, or health at `http://localhost:8000/api/v1/health`. The frontend development server is available with `npm install` and `npm run dev` from `frontend` at `http://localhost:5173`.

## Configuration

Set these local values in `.env`:

| Variable | Purpose |
| --- | --- |
| `POSTGRES_PASSWORD` | A unique local database password. |
| `GITHUB_APP_ID`, `GITHUB_APP_SLUG` | GitHub App identity. |
| `GITHUB_APP_PRIVATE_KEY_PATH` | Private key path inside the API container; Compose mounts `./secrets/github-app.pem` read-only. |
| `GITHUB_STATE_SECRET` | Long random value that signs the GitHub installation state cookie. |
| `GROQ_API_KEY` | Required for issue analysis and patch generation. Keep it private. |
| `GROQ_MODEL` | Groq model supporting strict structured output; default is `openai/gpt-oss-20b`. |
| `GITHUB_WEBHOOK_SECRET` | Optional webhook signature secret. Polling works without it. |
| `ISSUE_POLL_INTERVAL_SECONDS` | Scheduled polling interval; minimum 30 seconds. |

Never commit `.env`, private keys, or credentials. `.gitignore` excludes them.

## GitHub App permissions

Request only:

- Repository metadata: read
- Issues: read
- Contents: read and write
- Pull requests: read and write

The read permissions support repository selection and issue discovery. Contents and Pull requests write permissions are used only after you approve the generated change. After changing App permissions in GitHub, save the settings and update/reinstall the App for the selected repository. The connection screen explains these requirements.

The App installation callback is `http://localhost:8000/api/v1/github/callback`. Configure the App's webhook URL as `https://<your-secure-tunnel>/api/v1/github/webhook`, subscribe to **Issues**, **Issue comments**, and **Pull requests** events, and set the same webhook secret in `.env`. A public HTTPS tunnel is needed for webhooks during local development. Without one, scheduled polling remains active for issue discovery; PR status updates remain available through the webhook when enabled.

## Tests and sandbox

Run backend tests:

```powershell
docker compose exec api python -m pytest -q
```

Before any repository test runs, source is copied into a separate disposable container with network disabled, no host filesystem mounts, a non-root user, dropped Linux capabilities, process/memory/CPU limits, bounded workspace/tmpfs space, and a hard time limit. Its writable container layer is discarded when the test ends. The test process receives no GitHub token, Groq key, database URL, or Docker socket. The API requires Docker Desktop's local Docker socket to launch these containers.

Python pytest runs in the project API image. Node, Go, and Rust test images may be selected with `SANDBOX_NODE_IMAGE`, `SANDBOX_GO_IMAGE`, and `SANDBOX_RUST_IMAGE`; pull the selected image before starting a workflow. The agent does not run arbitrary setup/install scripts or download dependencies into the sandbox. Missing dependencies are reported as test failures for review, not as passes.

Default sandbox limits are 1 GB memory, 1 CPU, 128 processes, and 180 seconds. Adjust `SANDBOX_MEMORY_LIMIT`, `SANDBOX_CPU_LIMIT`, and `SANDBOX_PROCESS_LIMIT` only for a trusted local installation.

## Dashboard and API

The dashboard displays live service status, repository selection, issues, workflow logs, repository evidence, generated diffs, test output, approval checkpoints, and created PR links. It uses real backend data and explicit empty states.

Key routes:

- `POST /api/v1/issues/discover`
- `POST /api/v1/executions`
- `POST /api/v1/executions/{id}/plan-review`
- `POST /api/v1/executions/{id}/changes-review`
- `GET /api/v1/executions/{id}`
- `POST /api/v1/executions/{id}/retry`
- `POST /api/v1/executions/{id}/pull-request/retry`
- `GET /api/v1/pull-requests`
- `POST /api/v1/github/webhook`

## Security and deployment limits

This repository is a local-development application, not a hardened multi-user production service. The API currently has no user login or per-user authorization. Compose binds the dashboard, API, and database to localhost. Do not publish these ports or expose the app to the internet. Mounting the Docker socket gives the API container control over the local Docker daemon; run this only on a machine you trust. Use a dedicated host and add authentication, audit/retention controls, and managed secret storage before any shared or public deployment.

Issue descriptions, comments, and repository files are untrusted model input. The agent caps repository/archive/context/patch size, rejects protected paths, only changes inspected source files (or creates files in existing directories), and never merges pull requests. A human plan approval gates repository analysis and patch generation; a separate human diff approval gates branch and PR creation.
