"""Exercise the actual launcher twice without any patient data or model."""

import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.model import free_port


@contextmanager
def running(home):
    free_port(8000)
    child = subprocess.Popen(
        [sys.executable, "start.py", "--no-model"],
        cwd=ROOT,
        env=dict(os.environ, PANA_HOME=home, PYTHONUTF8="1"),
        stdout=subprocess.DEVNULL,
    )
    try:
        with httpx.Client(base_url="http://127.0.0.1:8000", trust_env=False) as c:
            for _ in range(200):
                if child.poll() is not None:
                    raise RuntimeError("Launcher stopped")
                try:
                    if c.get("/api/status").status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.1)
            else:
                raise RuntimeError("Launcher timeout")
            assert c.get("/").status_code == 200
            yield c
    finally:
        child.terminate()
        child.wait(10)
        for _ in range(50):
            try:
                free_port(8000)
                break
            except SystemExit:
                time.sleep(0.1)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as home:
        with running(home) as c:
            assert c.get("/api/documents").json() == []
            assert (
                c.post(
                    "/api/history", json={"text": "Paper", "category": "Other"}
                ).status_code
                == 201
            )
            assert (
                c.post("/api/questions", json={"text": "Which paper?"}).status_code
                == 201
            )
        with running(home) as c:
            assert c.get("/api/history").json()[0]["text"] == "Paper"
            assert c.get("/api/questions").json()[0]["text"] == "Which paper?"
            assert (
                c.post("/api/ask", json={"question": "paper"}).json()["state"]
                == "unavailable"
            )
    print("Empty startup, restart, persistence and missing-model checks passed.")
