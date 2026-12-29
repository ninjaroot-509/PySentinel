import json
import os
import secrets
from unittest.mock import MagicMock

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

import alerts
from api import app


def test_alert_lifecycle(monkeypatch):
    host = secrets.token_hex(6)
    key = secrets.token_hex(32)
    monkeypatch.setenv("AGENTS", json.dumps({host: key}))
    monkeypatch.setenv("OPERATOR_TOKEN", secrets.token_hex(32))
    rule = alerts.Rule(host=host, metric="ram", threshold=85, samples=2)
    channels = ["webhook", "email"]
    calls = []

    def deliver(channel, event):
        if channel == "webhook" and not calls:
            raise httpx.ConnectError("unavailable")
        calls.append((channel, event["state"]))

    monkeypatch.setattr(alerts, "send", deliver)
    with TestClient(app) as client, psycopg.connect(os.environ["DATABASE_URL"]) as db:
        alerts.setup(db)
        for ram in [90, 10, 85, 95, 96, 20]:
            response = client.post(
                "/api/samples",
                headers={"Authorization": "Bearer " + key},
                json=dict(
                    cpu=1,
                    ram=ram,
                    swap=0,
                    disk=20,
                    tx=1,
                    rx=1,
                    services=None,
                    processes=[],
                ),
            )
            assert response.status_code == 201
            alerts.evaluate(db, rule, channels)
        alerts.evaluate(db, rule, channels)
        while alerts.dispatch(db, channels):
            pass
        assert calls == [("email", "firing"), ("email", "recovered")]
        db.execute(
            "UPDATE deliveries SET due=now() WHERE rule=%s", (rule.model_dump_json(),)
        )
        while alerts.dispatch(db, channels):
            pass
        assert calls[2:] == [("webhook", "firing"), ("webhook", "recovered")]
        db.rollback()


def test_transports(monkeypatch):
    for k in ("SMTP_USER", "SMTP_PASSWORD", "SMTP_HOST", "MAIL_FROM", "MAIL_TO"):
        monkeypatch.setenv(k, "test@example.invalid")
    monkeypatch.setenv("WEBHOOK_URL", "https://example.invalid")
    smtp = MagicMock()
    stream = MagicMock()
    monkeypatch.setattr(alerts.smtplib, "SMTP_SSL", smtp)
    monkeypatch.setattr(alerts.httpx, "stream", stream)
    event = dict(
        host="edge", metric="cpu", state="firing", time="now", value=99, threshold=95
    )
    alerts.send("email", event)
    smtp.return_value.__enter__.return_value.send_message.assert_called_once()
    alerts.send("webhook", event)
    stream.assert_called_once_with(
        "POST", "https://example.invalid", json=event, timeout=8
    )


def test_pending_delivery_survives_worker_restart(monkeypatch):
    host = secrets.token_hex(6)
    key = secrets.token_hex(32)
    monkeypatch.setenv("AGENTS", json.dumps({host: key}))
    monkeypatch.setenv("OPERATOR_TOKEN", secrets.token_hex(32))
    rule = alerts.Rule(host=host, metric="ram", threshold=85, samples=1)
    events = []

    def fail(channel, event):
        raise httpx.ConnectError("unavailable")

    monkeypatch.setattr(alerts, "send", fail)
    with (
        TestClient(app) as client,
        psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db,
    ):
        alerts.setup(db)
        for ram in (90, 20):
            response = client.post(
                "/api/samples",
                headers={"Authorization": "Bearer " + key},
                json=dict(
                    cpu=1,
                    ram=ram,
                    swap=0,
                    disk=20,
                    tx=1,
                    rx=1,
                    services=None,
                    processes=[],
                ),
            )
            assert response.status_code == 201
        alerts.evaluate(db, rule, ["webhook"])
        assert alerts.dispatch(db, ["webhook"])
        assert db.execute(
            "SELECT attempts FROM deliveries WHERE rule=%s ORDER BY id",
            (rule.model_dump_json(),),
        ).fetchall() == [(1,), (0,)]

    monkeypatch.setattr(
        alerts, "send", lambda channel, event: events.append(event["state"])
    )
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
        alerts.setup(db)
        alerts.evaluate(db, rule, ["webhook"])
        assert not alerts.dispatch(db, ["webhook"])
        db.execute(
            "UPDATE deliveries SET due=now() WHERE rule=%s", (rule.model_dump_json(),)
        )
        while alerts.dispatch(db, ["webhook"]):
            pass
        assert events == ["firing", "recovered"]
        assert db.execute(
            "SELECT count(*) FROM deliveries WHERE rule=%s", (rule.model_dump_json(),)
        ).fetchone() == (0,)


def test_alert_evaluation_rolls_back_when_delivery_insert_fails(monkeypatch):
    host = secrets.token_hex(6)
    key = secrets.token_hex(32)
    monkeypatch.setenv("AGENTS", json.dumps({host: key}))
    monkeypatch.setenv("OPERATOR_TOKEN", secrets.token_hex(32))
    rule = alerts.Rule(host=host, metric="ram", threshold=85, samples=1)

    class FailingConnection:
        def __init__(self, db):
            self.db = db
            self.inserts = 0

        def transaction(self):
            return self.db.transaction()

        def execute(self, sql, *args):
            if "INSERT INTO deliveries" in sql:
                self.inserts += 1
                if self.inserts == 2:
                    raise RuntimeError("simulated delivery insert failure")
            return self.db.execute(sql, *args)

    with (
        TestClient(app) as client,
        psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db,
    ):
        alerts.setup(db)
        response = client.post(
            "/api/samples",
            headers={"Authorization": "Bearer " + key},
            json=dict(
                cpu=1, ram=90, swap=0, disk=20, rx=0, tx=0, processes=[], services=None
            ),
        )
        assert response.status_code == 201
        with pytest.raises(RuntimeError, match="simulated delivery insert failure"):
            alerts.evaluate(FailingConnection(db), rule, ["webhook", "email"])
        assert db.execute(
            "SELECT count(*) FROM alert_state WHERE rule=%s", (rule.model_dump_json(),)
        ).fetchone() == (0,)
        assert db.execute(
            "SELECT count(*) FROM deliveries WHERE rule=%s", (rule.model_dump_json(),)
        ).fetchone() == (0,)
        alerts.evaluate(db, rule, ["webhook", "email"])
        rows = db.execute(
            "SELECT channel, payload->>'state' FROM deliveries WHERE rule=%s ORDER BY id",
            (rule.model_dump_json(),),
        ).fetchall()
        assert rows == [("webhook", "firing"), ("email", "firing")]
        alerts.evaluate(db, rule, ["webhook", "email"])
        assert db.execute(
            "SELECT count(*) FROM deliveries WHERE rule=%s", (rule.model_dump_json(),)
        ).fetchone() == (2,)


def test_webhook_retry_schedule_with_controlled_clock(monkeypatch):
    from datetime import datetime, timedelta, timezone

    host = secrets.token_hex(6)
    rule = alerts.Rule(host=host, metric="ram", threshold=85, samples=1)
    key = rule.model_dump_json()
    start = datetime(2030, 1, 1, tzinfo=timezone.utc)
    calls = []

    def webhook(channel, event):
        calls.append(event["state"])
        if len(calls) <= 10:
            raise httpx.ConnectError("simulated outage")

    monkeypatch.setattr(alerts, "send", webhook)
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
        alerts.setup(db)
        db.execute("DELETE FROM deliveries")
        db.execute(
            "INSERT INTO deliveries(rule,channel,payload,due) VALUES (%s,%s,%s,%s)",
            (key, "webhook", psycopg.types.json.Jsonb({"state": "firing"}), start),
        )
        now = start
        for attempt, delay in enumerate(
            [10, 20, 40, 80, 160, 320, 640, 1280, 2560, 3600], 1
        ):
            assert alerts.dispatch(db, ["webhook"], now=now)
            attempts, due = db.execute(
                "SELECT attempts,due FROM deliveries WHERE rule=%s", (key,)
            ).fetchone()
            assert attempts == attempt
            assert due == now + timedelta(seconds=delay)
            assert not alerts.dispatch(
                db, ["webhook"], now=due - timedelta(microseconds=1)
            )
            now = due
        assert alerts.dispatch(db, ["webhook"], now=now)
        assert calls == ["firing"] * 11
        assert db.execute(
            "SELECT count(*) FROM deliveries WHERE rule=%s", (key,)
        ).fetchone() == (0,)


def test_retry_deadline_survives_worker_reconnection(monkeypatch):
    from datetime import datetime, timedelta, timezone

    start = datetime(2030, 1, 1, tzinfo=timezone.utc)
    key = alerts.Rule(
        host=secrets.token_hex(6), metric="ram", threshold=85
    ).model_dump_json()
    event = {"state": "firing"}
    calls = []

    def webhook(channel, payload):
        calls.append((channel, payload))
        raise httpx.ConnectError("simulated outage")

    monkeypatch.setattr(alerts, "send", webhook)
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
        alerts.setup(db)
        db.execute("DELETE FROM deliveries")
        db.execute(
            "INSERT INTO deliveries(rule,channel,payload,due) VALUES (%s,%s,%s,%s)",
            (key, "webhook", psycopg.types.json.Jsonb(event), start),
        )
        assert alerts.dispatch(db, ["webhook"], now=start)
        due = start + timedelta(seconds=10)
        assert db.execute(
            "SELECT attempts,due FROM deliveries WHERE rule=%s", (key,)
        ).fetchone() == (1, due)

    # A new interpreter reconnects to the same database like a restarted worker.
    import subprocess
    import sys

    worker = """
import os, sys
from datetime import datetime
import httpx, psycopg
import alerts

def webhook(channel, payload):
    print("attempted", flush=True)
    raise httpx.ConnectError("simulated outage")

alerts.send = webhook
with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    alerts.setup(db)
    alerts.dispatch(db, ["webhook"], now=datetime.fromisoformat(sys.argv[1]))
"""

    def run_worker(now):
        return subprocess.run(
            [sys.executable, "-c", worker, now.isoformat()],
            check=True,
            capture_output=True,
            text=True,
        ).stdout

    assert run_worker(due - timedelta(microseconds=1)) == ""
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
        assert db.execute(
            "SELECT attempts,due FROM deliveries WHERE rule=%s", (key,)
        ).fetchone() == (1, due)
    assert run_worker(due).strip() == "attempted"
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
        assert db.execute(
            "SELECT attempts,due FROM deliveries WHERE rule=%s", (key,)
        ).fetchone() == (2, due + timedelta(seconds=20))
    assert calls == [("webhook", event)]
