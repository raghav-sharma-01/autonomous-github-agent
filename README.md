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
# Set the values described below in .env. This localhost-only profile retains
# the legacy database fallback for an existing local volume.
docker compose up --build -d
docker compose exec api alembic upgrade head
```

For a deployment behind a local HTTPS reverse proxy, use the production override after filling the required secrets and public HTTPS URL in `.env`:

```powershell
docker compose -f docker-compose.yml -f docker-compose.production.yml up --build -d
docker compose exec api alembic upgrade head
```

Open the dashboard at `http://localhost:3000`. Sign in with GitHub before using the workspace. API docs and health are available at `http://localhost:8000/docs` and `http://localhost:8000/api/v1/health` for local administration.

## Configuration

Set these local values in `.env`:

| Variable | Purpose |
| --- | --- |
| `POSTGRES_PASSWORD` | A unique local database password. |
| `GITHUB_APP_ID`, `GITHUB_APP_SLUG` | GitHub App identity. |
| `GITHUB_APP_PRIVATE_KEY_PATH` | Private key path inside the API container; Compose mounts `./secrets/github-app.pem` read-only. |
| `GITHUB_STATE_SECRET` | Long random value that signs the GitHub installation state cookie. |
| `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET` | GitHub App OAuth credentials used for user sign-in. |
| `SESSION_SECRET` | Long random secret used to validate OAuth state. Browser sessions are stored hashed in PostgreSQL and expire after 12 hours. |
| `APP_BASE_URL` | Browser-visible app origin; use `http://localhost:3000` locally and your HTTPS origin when deployed. |
| `SECURE_COOKIES` | Set `true` behind HTTPS; keep `false` only for localhost HTTP. |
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

Set the GitHub App's **User authorization callback URL** to `http://localhost:3000/api/v1/auth/callback`, and enable the `read:user` and `user:email` sign-in scopes. Set its **Setup URL** to `http://localhost:8000/api/v1/github/callback`. Each signed-in user must install the App separately; the installation is linked to that account and repository queries are scoped to it. Configure a webhook URL only after the app has a public HTTPS endpoint. Without a webhook, scheduled polling remains active for issue discovery.

## Tests and sandbox

Run backend tests:

```powershell
docker compose exec api python -m pytest -q
```

Before any repository test runs, source is copied into a separate disposable container with network disabled, no host filesystem mounts, a non-root user, dropped Linux capabilities, process/memory/CPU limits, bounded workspace/tmpfs space, and a hard time limit. Its writable container layer is discarded when the test ends. The test process receives no GitHub token, Groq key, database URL, or Docker socket. The Compose API service intentionally does not mount the host Docker socket. Consequently, the sandbox runner is unavailable in this local profile until a separate isolated runner service is configured; this keeps daemon control out of the API container.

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

The repository now includes GitHub OAuth sign-in, revocable database sessions, CSRF validation on state-changing browser requests, installation ownership, and per-user filtering for repositories, issues, executions, and pull requests. Compose binds the dashboard and API to localhost; the database has no host port. The local profile uses HTTP and therefore `SECURE_COOKIES=false` only for localhost. It is not an internet deployment template: before serving other people, deploy behind a maintained HTTPS reverse proxy, set `APP_BASE_URL` to that HTTPS origin, turn `SECURE_COOKIES=true`, configure exact GitHub OAuth/setup/webhook URLs, replace all secrets with managed secret storage, add backup/restore and operational monitoring, and provide a separate isolated sandbox runner. GitHub App private keys and Groq keys must not be committed or passed into repository test containers. Docker's daemon API is highly privileged; the API service in this Compose file has no Docker socket mount.

For local use, generate unique values for `POSTGRES_PASSWORD`, `GITHUB_STATE_SECRET`, and `SESSION_SECRET` and store them only in `.env`. The localhost-only base Compose file retains `change-me` as a compatibility fallback for an existing local database volume; never use that fallback for any shared deployment. The production override refuses to start without explicit credentials and sets secure cookies.

Issue descriptions, comments, and repository files are untrusted model input. The agent caps repository/archive/context/patch size, rejects protected paths, only changes inspected source files (or creates files in existing directories), and never merges pull requests. A human plan approval gates repository analysis and patch generation; a separate human diff approval gates branch and PR creation.
