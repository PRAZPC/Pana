"""Offline preflight. Does not open ports for listening or modify the notebook."""

import hashlib
import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
failures = []


def check(ok, reason):
    if not ok:
        failures.append(reason)
    print("OK" if ok else "CHECK", reason)


check(sys.version_info[:2] == (3, 12), "Python 3.12")
check(
    all(
        importlib.util.find_spec(name)
        for name in ("fastapi", "uvicorn", "pypdf", "httpx", "pydantic", "psutil")
    ),
    "Python runtime packages",
)
if failures:
    sys.exit("Run setup.py with Python 3.12, then use .venv.")
import re

import psutil
import pypdf

from backend.db import location
from backend.ingest import BUNDLED_INDEX
from backend.model import CONFIG, HASH, SERVER, WEIGHT, checksum, free_port
from backend.semantic import DIGEST, WEIGHTS

check(pypdf.__version__ == "6.21.4", "Pinned PDF parser")
check(
    WEIGHT.is_file() and checksum(WEIGHT) == HASH,
    f"{CONFIG.name} local weights and SHA-256",
)
check(
    WEIGHTS.is_file() and checksum(WEIGHTS) == DIGEST,
    "MiniLM local weights and SHA-256",
)
check(SERVER.is_file(), "Local llama-server executable")
if sys.platform == "win32":
    libraries = (
        "llama-server-impl.dll",
        "llama-common.dll",
        "llama.dll",
        "libomp.dll",
        "ggml.dll",
        "ggml-base.dll",
        "ggml-cpu-x64.dll",
        "mtmd.dll",
    )
    check(
        all((SERVER.parent / name).is_file() for name in libraries),
        "Windows CPU runtime libraries (rerun setup.py assets if missing)",
    )
dist = root / "frontend/dist"
files = list((dist / "assets").glob("*"))
check(
    (dist / "index.html").is_file()
    and all(
        any(f.suffix == suffix for f in files) for suffix in (".js", ".css", ".svg")
    ),
    "Built web application",
)
check(len(list((dist / "assets").glob("*.ttf"))) >= 3, "Local fonts")
check(
    (root / "frontend/assets/teacup.svg").is_file()
    and len(list((root / "frontend/assets/icons").glob("*.svg"))) >= 8,
    "Local artwork and icons",
)
for path in list(dist.glob("*.html")) + list((dist / "assets").glob("*.css")):
    refs = re.findall(
        r"""(?:src=|href=|url\()["']?(/assets/[^"')\s]+)""",
        path.read_text(encoding="utf8"),
    )
    check(
        all((dist / item[1:]).is_file() for item in refs),
        "Referenced assets in " + path.suffix,
    )
try:
    index = json.loads((root / "config/anchors.json").read_text(encoding="utf-8-sig"))
    check(
        hashlib.sha256(json.dumps(index, sort_keys=True).encode()).hexdigest()
        == BUNDLED_INDEX,
        "Reviewed position map",
    )
except (OSError, ValueError):
    check(False, "Restore config/anchors.json from source")
try:
    with sqlite3.connect(location().resolve().as_uri() + "?mode=ro", uri=True) as db:
        check(
            db.execute("pragma quick_check").fetchone()[0] == "ok", "SQLite quick check"
        )
        check(
            db.execute("select count(*) from documents").fetchone()[0] == 10
            and db.execute(
                "select count(*) from passages where topic is not null"
            ).fetchone()[0]
            == 53,
            "Imported assignment pack",
        )
except sqlite3.Error:
    check(
        False,
        "Import the assignment ZIP with scripts/import_records.py and --anchors config/anchors.json",
    )
for port in [8000, 8081]:
    try:
        free_port(port)
    except SystemExit:
        check(False, f"Port {port} in use. Stop Pana before preflight.")
    else:
        check(True, f"Port {port} available")
if psutil.virtual_memory().available < 2 * 10**9:
    print("Low free memory. Close other apps if startup is slow.")
if failures:
    sys.exit(
        "Resolve CHECK items above. Run setup.py online for missing dependencies or assets."
    )
print("Offline preflight complete. Use scripts/verify.py for the full import audit.")
