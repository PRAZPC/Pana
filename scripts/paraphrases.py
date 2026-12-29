"""Two independent stationery questions. No assessment files needed."""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.answers import answer
from backend.demo import seed
from backend.model import Model

if __name__ == "__main__":
    model = Model()
    with tempfile.TemporaryDirectory() as home:
        db = Path(home) / "demo.db"
        seed(db)
        try:
            model.start()
            if model.status() != "ready":
                raise SystemExit("Model unavailable")
            for q in (
                "Which tint was used for the sheets?",
                "What happened to the shade of the stationery?",
            ):
                for baseline in (True, False):
                    a = answer(q, model, db, baseline)
                    print(
                        "lexical" if baseline else "model",
                        q,
                        a["state"],
                        [s["id"] for s in a["sources"]],
                    )
        finally:
            model.stop()
