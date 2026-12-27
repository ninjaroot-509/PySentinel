import json
import secrets

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import agent
from api import Sample, app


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
