# Dashboard

With the telemetry API on 127.0.0.1:8000 and Node 24, run
`npm ci && npm run dev` here. Enter OPERATOR_TOKEN. It stays in memory.
Run `npm test && npm run build` and serve dist over HTTPS with /api
proxied to FastAPI, preserving WebSocket upgrade headers.
