import asyncio
import json
import os
import secrets

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from starlette.websockets import WebSocketDisconnect

import agent
from api import Sample, app, fetch


def auth(key):
    return {"Authorization": "Bearer " + key}


def test_collector(monkeypatch):
    def missing(*args, **kwargs):
        raise FileNotFoundError

    monkeypatch.setattr(agent.subprocess, "run", missing)
    sample = Sample(**agent.snapshot())
    assert sample.services is None and sample.processes


def test_services(monkeypatch):
    class Output:
        stdout = "ssh.service loaded active running OpenSSH\n"

    monkeypatch.setattr(agent.subprocess, "run", lambda *a, **kw: Output())
    assert agent.services() == {"ssh.service": "active"}


def test_pipeline(monkeypatch):
    op, key, other = [secrets.token_hex(32) for _ in range(3)]
    host = secrets.token_hex(5)
    monkeypatch.setenv("OPERATOR_TOKEN", op)
    monkeypatch.setenv("AGENTS", json.dumps({host: key, "other": other}))
    with TestClient(app) as c:
        data = agent.snapshot()
        assert c.get("/api/hosts").status_code == 401
        assert c.get("/api/hosts", headers=auth(key)).status_code == 403
        assert c.post("/api/samples", headers=auth(op), json=data).status_code == 403
        assert (
            c.post(
                "/api/samples", headers=auth(key), json=dict(data, cpu=101)
            ).status_code
            == 422
        )
        for cpu in [30, 60]:
            assert c.post(
                "/api/samples", headers=auth(key), json=dict(data, cpu=cpu)
            ).json() == {"host": host}
        rows = c.get("/api/history/" + host, headers=auth(op)).json()
        assert [r["cpu"] for r in rows] == [30, 60]
        assert c.get("/api/history/other", headers=auth(op)).json() == []
        with c.websocket_connect("/api/live/" + host) as ws:
            ws.send_text(key)
            with pytest.raises(WebSocketDisconnect) as err:
                ws.receive_json()
            assert err.value.code == 1008
        with c.websocket_connect("/api/live/" + host) as ws:
            ws.send_text(op)
            assert [ws.receive_json(), ws.receive_json()] == rows
            c.post("/api/samples", headers=auth(key), json=dict(data, cpu=80))
            assert ws.receive_json()["cpu"] == 80


def test_live_cursor_preserves_all_buffered_samples(monkeypatch):
    host = secrets.token_hex(5)
    monkeypatch.setenv("OPERATOR_TOKEN", secrets.token_hex(32))
    monkeypatch.setenv("AGENTS", json.dumps({host: secrets.token_hex(32)}))
    sample = dict(cpu=1, ram=2, swap=0, disk=3, rx=0, tx=0, processes=[], services=None)
    with (
        TestClient(app),
        psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db,
    ):
        ids = [
            db.execute(
                "INSERT INTO samples(host,data) VALUES (%s,%s) RETURNING id",
                (host, Jsonb(sample)),
            ).fetchone()[0]
            for _ in range(722)
        ]
        initial = asyncio.run(fetch(host))
        assert [row["id"] for row in initial] == ids[-360:]
        first = asyncio.run(fetch(host, ids[0]))
        second = asyncio.run(fetch(host, first[-1]["id"]))
        third = asyncio.run(fetch(host, second[-1]["id"]))
        assert [row["id"] for row in first + second + third] == ids[1:]


def test_live_reconnect_resumes_more_than_one_page(monkeypatch):
    host = secrets.token_hex(5)
    op = secrets.token_hex(32)
    monkeypatch.setenv("OPERATOR_TOKEN", op)
    monkeypatch.setenv("AGENTS", json.dumps({host: secrets.token_hex(32)}))
    sample = dict(cpu=1, ram=2, swap=0, disk=3, rx=0, tx=0, processes=[], services=None)
    with (
        TestClient(app) as client,
        psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db,
    ):
        first = db.execute(
            "INSERT INTO samples(host,data) VALUES (%s,%s) RETURNING id",
            (host, Jsonb(sample)),
        ).fetchone()[0]
        with client.websocket_connect("/api/live/" + host) as ws:
            ws.send_text(op)
            assert ws.receive_json()["id"] == first
        ids = [
            db.execute(
                "INSERT INTO samples(host,data) VALUES (%s,%s) RETURNING id",
                (host, Jsonb(sample)),
            ).fetchone()[0]
            for _ in range(361)
        ]
        with client.websocket_connect(f"/api/live/{host}?after={first}") as ws:
            ws.send_text(op)
            assert ws.receive_json()["id"] == ids[0]
            assert [ws.receive_json()["id"] for _ in range(360)] == ids[1:]


def test_reconnect_reports_only_confirmed_retention_gap(monkeypatch):
    host = secrets.token_hex(5)
    op, key = secrets.token_hex(32), secrets.token_hex(32)
    monkeypatch.setenv("OPERATOR_TOKEN", op)
    monkeypatch.setenv("AGENTS", json.dumps({host: key}))
    sample = dict(cpu=1, ram=2, swap=0, disk=3, rx=0, tx=0, processes=[], services=None)
    with (
        TestClient(app) as client,
        psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db,
    ):
        ids = [
            row[0]
            for row in db.execute(
                "INSERT INTO samples(host,data) SELECT %s,%s FROM generate_series(1,8641) RETURNING id",
                (host, Jsonb(sample)),
            ).fetchall()
        ]
        assert (
            client.post("/api/samples", headers=auth(key), json=sample).status_code
            == 201
        )
        with client.websocket_connect(
            f"/api/live/{host}?after={ids[0]}&gap_notice=true"
        ) as ws:
            ws.send_text(op)
            assert ws.receive_json() == {"type": "retention_gap", "through": ids[1]}
            assert ws.receive_json()["id"] == ids[2]
        with client.websocket_connect(
            f"/api/live/{host}?after={ids[1]}&gap_notice=true"
        ) as ws:
            ws.send_text(op)
            assert ws.receive_json()["id"] == ids[2]
        with client.websocket_connect(f"/api/live/{host}?after={ids[0]}") as ws:
            ws.send_text(op)
            assert ws.receive_json()["id"] == ids[2]


def test_initial_live_connection_reports_retention_overtaking_reader(monkeypatch):
    host = secrets.token_hex(5)
    op, key = secrets.token_hex(32), secrets.token_hex(32)
    monkeypatch.setenv("OPERATOR_TOKEN", op)
    monkeypatch.setenv("AGENTS", json.dumps({host: key}))
    sample = dict(cpu=1, ram=2, swap=0, disk=3, rx=0, tx=0, processes=[], services=None)
    with (
        TestClient(app) as client,
        psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db,
    ):
        first = db.execute(
            "INSERT INTO samples(host,data) VALUES (%s,%s) RETURNING id",
            (host, Jsonb(sample)),
        ).fetchone()[0]
        # Existing watermark must not warn on the initial load (cursor zero).
        db.execute(
            "INSERT INTO retention_watermarks(host,last_deleted) VALUES (%s,%s)",
            (host, first - 1),
        )
        with client.websocket_connect(f"/api/live/{host}?gap_notice=true") as ws:
            ws.send_text(op)
            assert ws.receive_json()["id"] == first
            ids = [
                row[0]
                for row in db.execute(
                    "INSERT INTO samples(host,data) SELECT %s,%s FROM generate_series(1,8641) RETURNING id",
                    (host, Jsonb(sample)),
                ).fetchall()
            ]
            assert (
                client.post("/api/samples", headers=auth(key), json=sample).status_code
                == 201
            )
            assert ws.receive_json() == {"type": "retention_gap", "through": ids[1]}
            assert ws.receive_json()["id"] == ids[2]
