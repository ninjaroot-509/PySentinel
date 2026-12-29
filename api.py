import asyncio
import os
import secrets
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import (
    Depends,
    FastAPI,
    HTTPException,
    Query,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.security import HTTPBearer
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel, Field, TypeAdapter

Host = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9.-]{0,62}$")]
Percent = Annotated[float, Field(ge=0, le=100)]
Name = Annotated[str, Field(max_length=256)]
Count = Annotated[int, Field(ge=0, le=2**64 - 1)]


class Process(BaseModel):
    pid: Count
    name: Name
    rss: Count


class Sample(BaseModel):
    cpu: Percent
    ram: Percent
    swap: Percent
    disk: Percent
    rx: Count
    tx: Count
    processes: list[Process] = Field(max_length=25)
    services: dict[Name, Name] | None = Field(max_length=1000)


@asynccontextmanager
async def lifespan(app):
    app.state.operator = os.environ["OPERATOR_TOKEN"]
    app.state.agents = TypeAdapter(dict[Host, str]).validate_json(os.environ["AGENTS"])
    keys = [app.state.operator, *app.state.agents.values()]
    if (
        not app.state.agents
        or len(set(keys)) != len(keys)
        or any(
            len(k) < 32 or not k.isascii() or not k.isprintable() or " " in k
            for k in keys
        )
    ):
        raise RuntimeError("Use unique ASCII secrets of at least 32 characters")
    async with AsyncConnectionPool(
        os.environ["DATABASE_URL"], min_size=1, max_size=10, timeout=5
    ) as pool:
        app.state.pool = pool
        async with pool.connection() as db:
            await db.execute("""CREATE TABLE IF NOT EXISTS samples (
                id bigserial PRIMARY KEY, host text NOT NULL,
                ts timestamptz NOT NULL DEFAULT now(), data jsonb NOT NULL)""")
            await db.execute(
                "CREATE INDEX IF NOT EXISTS host_samples ON samples(host,id DESC)"
            )
            await db.execute(
                "CREATE TABLE IF NOT EXISTS retention_watermarks (host text PRIMARY KEY, last_deleted bigint NOT NULL)"
            )
        yield


app = FastAPI(title="PySentinel", lifespan=lifespan)
bearer = HTTPBearer()


def matches(token, secret):
    return token.isascii() and secrets.compare_digest(token, secret)


def operator(auth=Depends(bearer)):
    if not matches(auth.credentials, app.state.operator):
        raise HTTPException(403)


def identify(auth=Depends(bearer)):
    for host, key in app.state.agents.items():
        if matches(auth.credentials, key):
            return host
    raise HTTPException(403)


@app.post("/api/samples", status_code=201)
async def ingest(sample: Sample, host=Depends(identify)):
    async with app.state.pool.connection() as db:
        await db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (host,))
        await db.execute(
            "INSERT INTO samples(host,data) VALUES (%s,%s)",
            (host, Jsonb(sample.model_dump())),
        )
        await db.execute(
            """WITH deleted AS (
                DELETE FROM samples WHERE host=%s AND id <=
                (SELECT id FROM samples WHERE host=%s ORDER BY id DESC OFFSET 8640 LIMIT 1)
                RETURNING id
            ) INSERT INTO retention_watermarks(host,last_deleted)
              SELECT %s, max(id) FROM deleted HAVING count(*) > 0
              ON CONFLICT (host) DO UPDATE SET last_deleted =
              greatest(retention_watermarks.last_deleted, excluded.last_deleted)""",
            (host, host, host),
        )
    return {"host": host}


@app.get("/api/hosts", dependencies=[Depends(operator)])
async def hosts():
    return sorted(app.state.agents)


async def fetch(host, after=0, with_gap=False):
    if host not in app.state.agents:
        raise HTTPException(404)
    async with app.state.pool.connection() as db:
        if with_gap:
            await db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (host,))
            watermark = await (
                await db.execute(
                    "SELECT last_deleted FROM retention_watermarks WHERE host=%s",
                    (host,),
                )
            ).fetchone()
        query = "SELECT id,ts,data FROM samples WHERE host=%s AND id>%s " + (
            "ORDER BY id ASC LIMIT 360" if after else "ORDER BY id DESC LIMIT 360"
        )
        rows = await (await db.execute(query, (host, after))).fetchall()
    if not after:
        rows.reverse()
    samples = [dict(id=i, ts=t.isoformat(), **data) for i, t, data in rows]
    return (
        (samples, watermark[0] if watermark and after and watermark[0] > after else 0)
        if with_gap
        else samples
    )


@app.get("/api/history/{host}", dependencies=[Depends(operator)])
async def history(host: Host):
    return await fetch(host)


@app.websocket("/api/live/{host}")
async def live(
    ws: WebSocket,
    host: str,
    after: int = Query(default=0, ge=0, le=2**63 - 1),
    gap_notice: bool = False,
):
    await ws.accept()
    try:
        token = await asyncio.wait_for(ws.receive_text(), 5)
        if not matches(token, app.state.operator) or host not in app.state.agents:
            await ws.close(1008)
            return
        last = after
        while True:
            if gap_notice:
                rows, gap = await fetch(host, last, with_gap=True)
                if gap:
                    await ws.send_json({"type": "retention_gap", "through": gap})
                    last = gap
            else:
                rows = await fetch(host, last)
            for row in rows:
                await ws.send_json(row)
                last = row["id"]
            try:
                event = await asyncio.wait_for(ws.receive(), 2)
                if event["type"] != "websocket.disconnect":
                    await ws.close(1008)
                return
            except TimeoutError:
                pass
    except TimeoutError:
        await ws.close(1008)
    except WebSocketDisconnect:
        return
