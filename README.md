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
