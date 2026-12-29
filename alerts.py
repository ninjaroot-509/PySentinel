"""Single worker with transactional alert state and durable per-channel retries."""

import logging
import os
import smtplib
import ssl
import time
from email.message import EmailMessage
from typing import Literal

import httpx
import psycopg
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, TypeAdapter

from api import Host, Percent


class Rule(BaseModel):
    host: Host
    metric: Literal["cpu", "ram", "swap", "disk"]
    threshold: Percent
    samples: int = Field(default=3, ge=1, le=360)


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS alert_state(
        rule text PRIMARY KEY, cursor_id bigint NOT NULL DEFAULT 0,
        streak int NOT NULL DEFAULT 0, firing boolean NOT NULL DEFAULT false)""")
    db.execute("""CREATE TABLE IF NOT EXISTS deliveries(
        id bigserial PRIMARY KEY, rule text NOT NULL, channel text NOT NULL,
        payload jsonb NOT NULL, attempts int NOT NULL DEFAULT 0,
        due timestamptz NOT NULL DEFAULT now())""")


def evaluate(db, rule, channels):
    key = rule.model_dump_json()
    with db.transaction():
        db.execute(
            "INSERT INTO alert_state(rule) VALUES (%s) ON CONFLICT DO NOTHING", (key,)
        )
        cursor, streak, firing = db.execute(
            "SELECT cursor_id,streak,firing FROM alert_state WHERE rule=%s FOR UPDATE",
            (key,),
        ).fetchone()
        rows = db.execute(
            """SELECT id,ts,data->>%s FROM samples WHERE host=%s AND id>%s
            ORDER BY id LIMIT 500""",
            (rule.metric, rule.host, cursor),
        ).fetchall()
        for cursor, ts, value in rows:
            streak = (
                min(streak + 1, rule.samples) if float(value) >= rule.threshold else 0
            )
            active = streak >= rule.samples
            if active != firing:
                firing = active
                event = {
                    **rule.model_dump(),
                    "value": float(value),
                    "time": ts.isoformat(),
                    "state": "firing" if firing else "recovered",
                    "sample_id": cursor,
                }
                for channel in channels:
                    db.execute(
                        "INSERT INTO deliveries(rule,channel,payload) VALUES (%s,%s,%s)",
                        (key, channel, Jsonb(event)),
                    )
        if rows:
            db.execute(
                "UPDATE alert_state SET cursor_id=%s,streak=%s,firing=%s WHERE rule=%s",
                (cursor, streak, firing, key),
            )


def send(channel, event):
    if channel == "webhook":
        with httpx.stream(
            "POST", os.environ["WEBHOOK_URL"], json=event, timeout=8
        ) as response:
            response.raise_for_status()
        return
    message = EmailMessage()
    message["From"] = os.environ["MAIL_FROM"]
    message["To"] = os.environ["MAIL_TO"]
    message["Subject"] = (
        f"PySentinel {event['host']} {event['metric']} {event['state']}"
    )
    message.set_content(
        f"{event['time']} · {event['value']}% (threshold {event['threshold']}%)"
    )
    with smtplib.SMTP_SSL(
        os.environ["SMTP_HOST"], 465, timeout=8, context=ssl.create_default_context()
    ) as smtp:
        smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        smtp.send_message(message)


def dispatch(db, channels, now=None):
    with db.transaction():
        row = db.execute(
            """SELECT id,channel,payload,attempts FROM deliveries d
            WHERE channel=ANY(%s) AND due<=COALESCE(%s::timestamptz, now()) AND NOT EXISTS (
            SELECT 1 FROM deliveries p WHERE p.rule=d.rule AND p.channel=d.channel AND p.id<d.id)
            ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED""",
            (channels, now),
        ).fetchone()
        if not row:
            return False
        ident, channel, event, attempts = row
        try:
            send(channel, event)
        except (OSError, httpx.HTTPError, smtplib.SMTPException) as exc:
            logging.warning("Delivery %s failed (%s)", ident, type(exc).__name__)
            db.execute(
                """UPDATE deliveries SET attempts=attempts+1,
                due=COALESCE(%s::timestamptz, now())+%s * interval '1 second' WHERE id=%s""",
                (now, min(3600, 10 * 2 ** min(attempts, 9)), ident),
            )
        else:
            db.execute("DELETE FROM deliveries WHERE id=%s", (ident,))
        return True


def main():
    rules = TypeAdapter(list[Rule]).validate_json(os.environ["RULES"])
    channels = []
    if os.getenv("WEBHOOK_URL"):
        if httpx.URL(os.environ["WEBHOOK_URL"]).scheme != "https":
            raise ValueError("HTTPS webhook required")
        channels.append("webhook")
    if os.getenv("SMTP_HOST"):
        if not all(
            os.getenv(k) for k in ("SMTP_USER", "SMTP_PASSWORD", "MAIL_FROM", "MAIL_TO")
        ):
            raise ValueError("Missing email configuration")
        channels.append("email")
    if not channels or not rules:
        raise ValueError("Configure at least one channel and one rule")
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
        setup(db)
        while True:
            for rule in rules:
                evaluate(db, rule, channels)
            for _ in range(20):
                if not dispatch(db, channels):
                    break
            time.sleep(3)


if __name__ == "__main__":
    main()
