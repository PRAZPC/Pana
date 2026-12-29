"""One factor at a time, public workshop examples only. No notebook access."""

import argparse
import json
import sys
import time
from dataclasses import replace
from pathlib import Path
from statistics import median

import psutil

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import model

CASES = [
    (
        "Which entry mentions the wrench?",
        {"0": "A steel wrench was ordered.", "1": "Notebook delivered."},
        {"0"},
    ),
    (
        "Which paper color changed?",
        {
            "0": "February: the paper was white.",
            "1": "May: paper changed to green.",
            "2": "Pencils arrived.",
        },
        {"1"},
    ),
]
SETTINGS = {
    "standard": {},
    "two_threads": {"threads": 2},
    "batch256": {"batch": 256},
    "context1536": {"context": 1536},
    "output32": {"max_tokens": 32},
}


def probe(name, repeats):
    config = model.CONFIG
    model.CONFIG = replace(config, **SETTINGS[name])
    m = model.Model()
    times = []
    correct = 0
    errors = 0
    try:
        start = time.perf_counter()
        m.start()
        if m.status() != "ready":
            raise SystemExit("Model unavailable. No fallback.")
        startup = time.perf_counter() - start
        m.select("Which box?", {"0": "A blue box."})
        for i in range(repeats):
            for q, items, required in CASES if i % 2 == 0 else CASES[::-1]:
                t = time.perf_counter()
                try:
                    choice = m.select(q, items)
                    correct += int(
                        choice.intent in ("find", "compare")
                        and required <= set(choice.ids)
                        and not (
                            set(choice.ids)
                            - required
                            - ({"0"} if len(items) > 2 else set())
                        )
                    )
                except model.ModelError:
                    errors += 1
                times.append(round(time.perf_counter() - t, 3))
        mem = psutil.Process(m.process.pid).memory_info()
        print(
            json.dumps(
                dict(
                    model=config.name,
                    setting=name,
                    n=len(times),
                    passed=correct,
                    errors=errors,
                    seconds=times,
                    median=median(times),
                    startup=round(startup, 3),
                    model_MB=round(getattr(mem, "peak_wset", mem.rss) / 1e6, 1),
                )
            ),
            flush=True,
        )
    finally:
        m.stop()
        model.CONFIG = config


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--settings", nargs="+", choices=SETTINGS, default=["standard"])
    parser.add_argument("--repeats", type=int, default=2)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("Use at least one repeat.")
    for setting in args.settings:
        probe(setting, args.repeats)
