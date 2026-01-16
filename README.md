## Consuma — Local-first API Scheduler (cron-like)

This project runs scheduled HTTP requests to external targets: **“cron for API calls”** with persistence, observability, and correctness.

### Quickstart (local)

Requirements: Docker + Docker Compose.

Run everything:

```bash
docker compose up --build
```

API will be on `http://localhost:8000` with docs at `http://localhost:8000/docs`.

Postgres will be available on your host at `localhost:55432`.

Useful commands:

```bash
# follow logs
docker compose logs -f api
docker compose logs -f scheduler

# stop
docker compose down
```

### Services (Docker Compose)

- **postgres**: persistent storage (`pgdata` volume)
- **api**: FastAPI CRUD/observability layer (no scheduler logic)
- **scheduler**: separate long-running worker that claims due schedules and executes HTTP calls

### Data model (high level)

- **Target**: URL, method, headers, optional `body_template`, per-request timeout
- **Schedule**:
  - interval scheduling: every N seconds (`interval_seconds`)
  - optional window scheduling: run for M seconds then auto-stop (`window_seconds`)
  - pause/resume/status persisted in Postgres
  - correctness fields: `next_run_at`, `anchor_at`, `lease_owner`, `lease_until`
- **Run**: one execution for a schedule at a specific `scheduled_for` timestamp
- **Attempt**: one HTTP attempt for a run with latency/size/status/error classification

### Scheduler design (correctness-first)

The scheduler loop (`app/scheduler/worker.py`) runs continuously:

- **Find due schedules**: `next_run_at <= now` and either no lease or `lease_until <= now`
- **Atomically claim**:
  - Uses `SELECT ... FOR UPDATE SKIP LOCKED` to avoid concurrent schedulers claiming the same schedule.
  - Sets `lease_owner` + `lease_until` so schedules are reclaimable after crashes.
- **Create Run (idempotent)**:
  - Each due execution has a `scheduled_for` timestamp.
  - `runs` enforces `UNIQUE(schedule_id, scheduled_for)` to prevent duplicates.
  - Insert is attempted via the ORM; on unique violation we catch `IntegrityError` and select the existing row.
- **Execute HTTP (bounded + safe)**:
  - Uses `httpx.AsyncClient` with strict per-request timeouts.
  - Bounded concurrency via an asyncio `Semaphore`.
  - Records an **Attempt** with:
    - `status_code`, `latency_ms`, `response_size_bytes`
    - error classes: `timeout | dns | connection | http_4xx | http_5xx | unknown`
- **Advance next_run_at without drift**:
  - Uses an `anchor_at` + interval alignment so it does not drift due to runtime delays/downtime.
  - Window schedules auto-complete after `window_seconds`.

### How duplicate executions are prevented

- **Hard DB guarantee**: `UNIQUE(schedule_id, scheduled_for)` in `runs`.
- **Concurrency control**: schedule claiming uses `FOR UPDATE SKIP LOCKED`, preventing two scheduler instances from processing the same schedule concurrently.

Even if the scheduler restarts mid-run, re-processing the same `scheduled_for` will not create a second Run.

### How restarts/crashes are handled

- Schedule claims write `lease_owner` + `lease_until`.
- If a scheduler crashes, its leases expire and another scheduler can reclaim due schedules.
- No in-memory state is required to resume; the DB is the source of truth.

### Key design decisions / tradeoffs

- **No in-memory scheduling**: `next_run_at` is persisted and drives execution; schedules survive restarts.
- **Driftless intervals**: `next_run_at` is aligned off `anchor_at` (not “now + interval”), so long executions/downtime do not cause drift.
- **Row locks + leases**:
  - `FOR UPDATE SKIP LOCKED` enables horizontal scaling with multiple scheduler instances.
  - `lease_owner/lease_until` makes stuck/claimed schedules recoverable after crashes.
- **Idempotency vs side effects**:
  - We guarantee *no duplicate Run rows* per `(schedule_id, scheduled_for)`.
  - To reduce duplicate *external* side effects on restart, we record an `Attempt` row before the outbound call and skip re-firing if an attempt already exists.
  - This is still not “exactly-once delivery” to external systems (impossible without target-side idempotency); for true safety, targets should accept an idempotency key.
- **Retries**: current implementation is **single attempt per run** (simple + observable). Production would add retry policy with backoff and jitter.
- **Schema management**: uses `create_all` on startup for local-first simplicity; production should use migrations.

### API endpoints

- **Targets**
  - `POST /targets`
  - `GET /targets`
  - `DELETE /targets/{id}`

- **Schedules**
  - `POST /schedules`
  - `GET /schedules`
  - `POST /schedules/{id}/pause`
  - `POST /schedules/{id}/resume`
  - `DELETE /schedules/{id}`

- **Runs**
  - `GET /runs` (filters: schedule_id, status, start/end time range)
  - `GET /runs/{id}` (includes attempts)

- **Metrics**
  - `GET /metrics`
    - runs last 1h / 24h
    - success vs failure
    - avg latency (24h)
    - error breakdown (24h)

### What would be done next for production

- **Alembic migrations** instead of auto `create_all`.
- **Structured logging + tracing** (OpenTelemetry), request IDs, per-run correlation IDs.
- **Retry policy** (max attempts, exponential backoff) and DLQ-like “poisoned schedule” handling.
- **More schedule types**: cron expressions, jitter, per-schedule concurrency limits.
- **Security**: secrets management for auth headers, request signing, allowlists/denylists, SSRF protections.
- **Multi-scheduler scaling**: keep the same claim pattern, add shard keys and stronger lease refresh/heartbeats.
- **Operational hardening**: graceful shutdown, periodic lease refresh (“heartbeat”), dashboards/alerts, and load testing.

### DB connection (from your host / local tools)

- **Host**: `localhost`
- **Port**: `55432`
- **Database**: `consuma`
- **User**: `consuma`
- **Password**: `consuma`

JDBC URL for DBeaver:

`jdbc:postgresql://localhost:55432/consuma`

