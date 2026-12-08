FastAPI backend for the Autonomous GitHub Developer Agent.

Run with Docker Compose from the repository root. Apply migrations with `docker compose exec api alembic upgrade head`, then visit `/docs` on port 8000. The root README documents GitHub App permissions, Groq configuration, webhook setup, sandbox behavior, and security limits.

Run backend tests with `docker compose exec api python -m pytest -q`.
