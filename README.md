## API Scheduler

This project runs scheduled HTTP requests to external targets: **“cron for API calls”**

### Architecture

![Consuma architecture](architecture.png)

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

### Test the full flow (copy/paste)

1) **Start everything**

```bash
cd /Users/kartikkumar/Documents/kartik/consuma
docker compose up --build -d
```

2) **Confirm services are up**

```bash
curl -sS http://localhost:8000/healthz
docker compose ps
```

3) **Create a Target (success)**

Target example: `https://httpbin.org/status/200`

```bash
curl -sS -X POST http://localhost:8000/targets \
  -H 'content-type: application/json' \
  -d '{"name":"httpbin-200","url":"https://httpbin.org/status/200","method":"GET","headers":{},"timeout_seconds":5}'
```

4) **Create a Schedule** (every 5s, window 12s → ~2–3 runs)

Use the `target_id` you got from step (3).

```bash
curl -sS -X POST http://localhost:8000/schedules \
  -H 'content-type: application/json' \
  -d '{"target_id":1,"interval_seconds":5,"window_seconds":12}'
```

5) **Wait a bit, then list Runs**

```bash
sleep 7
curl -sS "http://localhost:8000/runs?schedule_id=1&limit=20"
```

6) **Inspect a Run** (includes Attempts + `response_json` / `response_text`)

Pick a run id from step (5):

```bash
curl -sS http://localhost:8000/runs/<RUN_ID>
```

7) **Test error flow** (stores error classification + `response_text`)

Create a 418 target:

```bash
curl -sS -X POST http://localhost:8000/targets \
  -H 'content-type: application/json' \
  -d '{"name":"httpbin-418","url":"https://httpbin.org/status/418","method":"GET","headers":{},"timeout_seconds":5}'
```

Schedule it:

```bash
curl -sS -X POST http://localhost:8000/schedules \
  -H 'content-type: application/json' \
  -d '{"target_id":2,"interval_seconds":5,"window_seconds":6}'
```

Then:

```bash
sleep 7
curl -sS "http://localhost:8000/runs?schedule_id=2&limit=10"
curl -sS http://localhost:8000/runs/<RUN_ID_FROM_ABOVE>
```

8) **Metrics**

```bash
curl -sS http://localhost:8000/metrics
```


If you want, tell me your current `target_id`/`schedule_id` values and I’ll tailor the exact curl commands to your DB state so you don’t have to guess IDs.
