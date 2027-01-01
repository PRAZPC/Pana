"""Offline launcher. Ctrl+C stops only our processes."""

import argparse
import sys
import time

if sys.version_info[:2] != (3, 12):
    sys.exit("Start with Python 3.12 from the environment created by setup.py.")

try:
    import uvicorn

    from backend.api import ROOT, create_app
    from backend.db import connection, location
    from backend.demo import seed
    from backend.model import CONFIG, HOME, Model, free_port
except ImportError:
    raise SystemExit(
        "Dependencies missing. Run setup.py with Python 3.12 and use the resulting virtual environment."
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--demo", action="store_true")
    p.add_argument("--no-model", action="store_true")
    args = p.parse_args()
    if not (ROOT / "frontend/dist/index.html").exists():
        sys.exit("Build the frontend with setup.py first.")
    free_port(8000)
    path = HOME / "demo.sqlite3" if args.demo else location()
    if args.demo:
        seed(path)
    with connection(path):
        pass
    m = Model()
    try:
        t = time.perf_counter()
        if not args.no_model:
            print(f"Checking local model {CONFIG.name}...", flush=True)
            try:
                m.start()
            except OSError:
                print(
                    "Could not launch llama-server. Check runtime files, available memory and CPU compatibility."
                )
                m.state = "unavailable"
        print(
            f"Model {m.status()} after {time.perf_counter() - t:.1f}s. Open http://127.0.0.1:8000 - Ctrl+C to stop.",
            flush=True,
        )
        if m.status() != "ready":
            print(
                f"{CONFIG.name} unavailable ({m.state}). Stop Pana and run scripts/doctor.py. "
                "If assets are missing, run setup.py assets online with the same profile. "
                "No fallback was started. Browsing and lists still work."
            )
        uvicorn.run(
            create_app(path, m, args.demo),
            host="127.0.0.1",
            port=8000,
            access_log=False,
            log_level="critical",
            proxy_headers=False,
            ws="none",
        )
    finally:
        m.stop()


if __name__ == "__main__":
    main()
