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
