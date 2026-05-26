# CLAUDE.md
FastAPI API Gateway (port 3001). Authenticates requests and forwards them to three downstream microservices (Cryptocurrency, Portfolio, Agent Orchestrator).
Before editing any file, read it first. Before modifying a function, grep for all callers. Research before you edit.
## Gotchas & Non-obvious Conventions

**Auth is a stub** — `/api/auth/*` accepts any credentials and returns mock data. DB pool initialized but not used. When implementing real auth, wire `get_db()` into handlers and remove mock returns.

**Proxy path conventions differ by service:**
- Cryptocurrency: `/api/...` (e.g., `/api/prices`)
- Portfolio: no `/api/` prefix (e.g., `/holdings`)
- Agent: `/api/...`

Enforced in routing table at top of `app/routers/proxy.py`. New proxy endpoints must match their service's convention.

**Test isolation:** Integration tests hit real PostgreSQL + Redis. Unit tests mock all external deps. Mark new tests with `@pytest.mark.integration` if they hit services.

**Coverage enforced at 80%** — `pytest.ini` has `--cov-fail-under=80`. Coverage failures block test runs.
