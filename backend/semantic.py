"""Local embedding service and per-app, revision-aware SQLite vector index."""

import hashlib
import math
import os
import re
import secrets
import socket
import sqlite3
import struct
import subprocess
import threading
import time

import httpx

from .model import SERVER, WEIGHT, checksum
from .reader import body, month, months, rank, safe

WEIGHTS = WEIGHT.with_name("all-MiniLM-L6-v2-Q8_0.gguf")
DIGEST = "263215c3cadd6e16740741a7624ab4cbb6c8e777688bd5331ecfbf5681c2f8ed"
VECTOR = struct.Struct("<384f")


class Encoder:
    def __init__(self):
        self.process = self.client = None

    def start(self):
        if not WEIGHTS.is_file() or checksum(WEIGHTS) != DIGEST:
            raise ValueError("Embedding model missing or unverified")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        key = secrets.token_hex(32)
        self.process = subprocess.Popen(
            [
                str(SERVER),
                "-m",
                str(WEIGHTS),
                "--offline",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--embedding",
                "--pooling",
                "mean",
                "-c",
                "512",
                "-b",
                "512",
                "-ub",
                "512",
                "-np",
                "1",
                "-t",
                "2",
                "-tb",
                "2",
                "-ngl",
                "0",
                "--no-webui",
                "--api-key",
                key,
                "--log-disable",
            ],
            cwd=SERVER.parent,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            env={
                k: v
                for k, v in os.environ.items()
                if not k.startswith(("HF_", "LLAMA_"))
            },
        )
        self.client = httpx.Client(
            base_url=f"http://127.0.0.1:{port}",
            headers={"Authorization": "Bearer " + key},
            timeout=15,
            trust_env=False,
        )
        for _ in range(100):
            if self.process.poll() is not None:
                break
            try:
                if self.client.get("/health", timeout=1).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.1)
        raise OSError("Local encoder unavailable")

    def encode(self, text):
        if self.client is None:
            self.start()
        if self.process.poll() is not None:
            raise OSError("Encoder exited")
        data = (
            self.client.post(
                "/v1/embeddings",
                json={
                    "input": text,
                    "model": "local",
                    "encoding_format": "float",
                },
            )
            .raise_for_status()
            .json()
        )
        vec = data["data"][0]["embedding"]
        norm = math.sqrt(sum(v * v for v in vec))
        if len(vec) != 384 or not math.isfinite(norm) or not norm:
            raise ValueError("Invalid embedding")
        return [v / norm for v in vec]

    def close(self):
        if self.client:
            self.client.close()
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.client = self.process = None


class VectorIndex:
    def __init__(self, encoder=None):
        self.encoder = encoder or Encoder()
        self.lock = threading.Lock()
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.execute(
            "CREATE TABLE vectors(digest BLOB PRIMARY KEY, embedding BLOB NOT NULL)"
        )

    def search(self, query, pool):
        # Hashes identify content only. Return current live objects even if two
        # different records have identical text or a note revision has changed.
        events = {}
        chunks = {}
        for g in pool:
            if not all(safe(s) for s in g.rows):
                continue
            text = body(g) or g.text
            # Search the end of a long event as well as the beginning.
            # Chunk IDs stay internal. Citations always open the entire source.
            for start in range(0, len(text), 400):
                chunk = text[start : start + 480]
                digest = hashlib.sha256(chunk.encode()).digest()
                chunks[digest] = chunk
                events.setdefault(digest, set()).add(g)
                if start + 480 >= len(text):
                    break
        with self.lock:
            if not events:
                with self.db:
                    self.db.execute("DELETE FROM vectors")
                return []
            try:
                known = {r[0] for r in self.db.execute("SELECT digest FROM vectors")}
                with self.db:
                    self.db.executemany(
                        "DELETE FROM vectors WHERE digest=?",
                        [(d,) for d in known - events.keys()],
                    )
                    for d in events.keys() - known:
                        embedding = VECTOR.pack(*self.encoder.encode(chunks[d]))
                        self.db.execute(
                            "INSERT INTO vectors VALUES(?,?)", (d, embedding)
                        )
                vec = self.encoder.encode(query[-480:])

                def similarity(blob):
                    return sum(x * y for x, y in zip(vec, VECTOR.unpack(blob)))

                self.db.create_function("similarity", 1, similarity)
                try:
                    best = {}
                    for d, score in self.db.execute(
                        "SELECT digest,similarity(embedding) AS score FROM vectors ORDER BY score DESC,digest"
                    ):
                        for event in events[d]:
                            best.setdefault(event, score)
                    return sorted(
                        best.items(), key=lambda pair: (-pair[1], pair[0].first.id)
                    )
                finally:
                    self.db.create_function("similarity", 1, None)
            except (
                httpx.HTTPError,
                ValueError,
                OSError,
                TypeError,
                KeyError,
                IndexError,
                struct.error,
                sqlite3.Error,
            ):
                self.encoder.close()
                return None

    def close(self):
        with self.lock:
            self.encoder.close()
            self.db.close()


def retrieve(index, query, pool, applicable):
    """Fuse ranks for recall. Similarity never establishes a medical claim."""
    dates = months(query)
    years = set(re.findall(r"\b(?:19|20)\d{2}\b", query))
    allowed = [
        g
        for g in pool
        if applicable(query, g.first.section, g.text)
        and (not dates or month(g.first) in dates)
        and (not years or g.first.date and g.first.date[:4] in years)
    ]
    dense = index.search(query, pool)
    if dense is None:
        return None
    eligible = set(allowed)
    neighbors = [(g, v) for g, v in dense if g in eligible and v >= 0.30]
    literal = [h.event for h in rank(query, allowed) if h.matches]
    scores = {}
    for weight, items in [(1.2, [g for g, _ in neighbors]), (1, literal)]:
        for i, g in enumerate(items):
            scores[g] = scores.get(g, 0) + weight / (10 + i)
    ranked = sorted(scores, key=scores.get, reverse=True)
    # A dense cluster on one date must not crowd the other date out.
    representatives = []
    if len(dates) > 1:
        for d in dates:
            candidate = next((g for g in ranked if month(g.first) == d), None)
            if candidate:
                representatives.append(candidate)
    focus = list(dict.fromkeys([*representatives, *ranked]))[:6]
    return focus, dict(neighbors[:8])
