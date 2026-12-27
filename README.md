# PySentinel

Linux fleet monitoring • Python 3.12+ • FastAPI • PostgreSQL • React and TypeScript

## Technical roadmap

1. **Host telemetry** (#2–4). Run an unprivileged agent directly on each Linux
   host. Push bounded snapshots over HTTPS to POST /api/samples. The API maps
   each bearer secret to a host, timestamps the sample and stores JSONB in
   PostgreSQL. Test authenticated REST history and WebSocket updates against
   a real database. Build the API image in CI.
2. **Operator dashboard** (#5). Serve the SPA and proxy /api on one origin.
   GET /api/hosts returns host names. GET /api/history/{host} returns the latest
   samples oldest first. /api/live/{host} accepts the operator token in the
   first socket message. Test rendering, reconnection and the production build.
3. **Alert delivery** (#6–7). Evaluate sustained thresholds off the request
   path. Persist transitions and retry deliveries. Validate restore, TLS,
   host restarts and real SMTP/webhook delivery in staging.

Each stage requires passing tests and CI before release. Keep PostgreSQL private,
use distinct high-entropy credentials, terminate TLS at the edge and restrict
access to trusted operators. Process names and service states are sensitive.
Never expose the Docker socket or mount the host filesystem into the API.

## Local evaluation

With Docker Compose, uv and OpenSSL installed, run in one shell on Linux.
Keep generated values secure across restarts. DB_PASSWORD must be URL-safe.

```sh
export DB_PASSWORD=$(openssl rand -hex 32)
export AGENT_TOKEN=$(openssl rand -hex 32)
export OPERATOR_TOKEN=$(openssl rand -hex 32)
export AGENTS=$(printf '{"edge-1":"%s"}' "$AGENT_TOKEN")
docker compose up -d --build
API_URL=http://127.0.0.1:8000 uv run --locked --no-dev python agent.py
```

Open http://127.0.0.1:8000/docs and authorize with OPERATOR_TOKEN.
Add one unique token per host in AGENTS and restart the API. Give each
remote agent only its own AGENT_TOKEN and HTTPS API_URL. Rotate credentials
by recreating the API and restarting affected agents. Restrict proxy body
size to 1 MiB and rate limit requests. This evaluation stack uses a database
superuser. Provision a restricted schema owner before deployment.

CPU, RAM, swap and root disk are percentages. RX/TX are cumulative bytes.
Every ~10 seconds the agent sends the top 25 processes by resident bytes
and up to 1000 service states (null when unavailable). History returns 360
samples. Storage rolls over at 8640 per host. Remove retired hosts manually
from the samples table according to your retention policy.

Run `uv sync --locked && uv run pytest -q` with DATABASE_URL pointing
to a disposable PostgreSQL database. Tests create tables and insert samples.
