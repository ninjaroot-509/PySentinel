#!/usr/bin/env bash
# Run in an isolated CI Compose project only.
set -euo pipefail
export COMPOSE_PROJECT_NAME="sentinel-smoke-$RANDOM-$$"
export DB_PASSWORD OPERATOR_TOKEN AGENT_TOKEN AGENTS
DB_PASSWORD=$(openssl rand -hex 32)
OPERATOR_TOKEN=$(openssl rand -hex 32)
AGENT_TOKEN=$(openssl rand -hex 32)
AGENTS=$(printf '{"ci":"%s"}' "$AGENT_TOKEN")
trap 'docker compose down --volumes' EXIT
docker compose up -d --build
curl -fsS --retry 15 --retry-connrefused --retry-delay 2 http://127.0.0.1:8000/openapi.json >/dev/null
uv run python - <<'PY'
import os
import agent
import httpx

base = 'http://127.0.0.1:8000/api'
headers = {'Authorization': 'Bearer ' + os.environ['AGENT_TOKEN']}
httpx.post(base+'/samples',headers=headers,json=agent.snapshot()).raise_for_status()
headers['Authorization'] = 'Bearer ' + os.environ['OPERATOR_TOKEN']
assert len(httpx.get(base+'/history/ci',headers=headers).json()) == 1
PY
docker compose exec -T db createdb -U postgres restored
docker compose exec -T db pg_dump -U postgres postgres |
  docker compose exec -T db psql -v ON_ERROR_STOP=1 -U postgres restored >/dev/null
count=$(docker compose exec -T db psql -U postgres -At restored -c "SELECT count(*) FROM samples WHERE host='ci'")
test "$count" = 1
