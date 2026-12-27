"""Host-side collector. Never send command arguments or environment variables."""

import logging
import os
import subprocess
import time

import httpx
import psutil


def services():
    try:
        result = subprocess.run(
            [
                "systemctl",
                "list-units",
                "--type=service",
                "--all",
                "--plain",
                "--no-legend",
                "--no-pager",
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=3,
            env={**os.environ, "LC_ALL": "C"},
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return {
        parts[0]: parts[2]
        for line in result.stdout.splitlines()[:1000]
        if len(parts := line.split()) >= 3
    }


def snapshot():
    processes = []
    for proc in psutil.process_iter():
        try:
            processes.append(
                dict(pid=proc.pid, name=proc.name()[:256], rss=proc.memory_info().rss)
            )
        except (psutil.Error, OSError):
            continue
    net = psutil.net_io_counters()
    return dict(
        cpu=psutil.cpu_percent(interval=0.2),
        ram=psutil.virtual_memory().percent,
        swap=psutil.swap_memory().percent,
        disk=psutil.disk_usage("/").percent,
        rx=net.bytes_recv,
        tx=net.bytes_sent,
        processes=sorted(processes, key=lambda p: p["rss"], reverse=True)[:25],
        services=services(),
    )


def main():
    url = httpx.URL(os.environ["API_URL"])
    if url.scheme != "https" and not (
        url.scheme == "http" and url.host in ("localhost", "127.0.0.1", "::1")
    ):
        raise ValueError("HTTPS required for remote hosts")
    with httpx.Client(
        headers={"Authorization": "Bearer " + os.environ["AGENT_TOKEN"]}
    ) as client:
        while True:
            try:
                client.post(
                    url.join("/api/samples"), json=snapshot()
                ).raise_for_status()
            except (httpx.HTTPError, OSError, psutil.Error) as exc:
                logging.warning("Collection or upload failed (%s)", type(exc).__name__)
            time.sleep(10)


if __name__ == "__main__":
    main()
