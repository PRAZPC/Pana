"""External scorer. The inference process receives only the question over stdin."""

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def worker():
    import psutil

    from backend.answers import answer
    from backend.db import connection
    from backend.model import Alternatives, EvidenceSet, Model, ModelError
    from backend.page_index import live_sources as sources

    start = time.perf_counter()
    m = Model()
    try:
        m.start()
        if m.status() != "ready":
            raise SystemExit("Local model missing or unavailable")
        print(
            json.dumps(
                {
                    "startup": round(time.perf_counter() - start, 2),
                    "free_MB": psutil.virtual_memory().available // 10**6,
                }
            ),
            flush=True,
        )
        for line in sys.stdin:
            question = json.loads(line)
            pair = []

            # Replay exactly one selection for the ablation. No expected labels enter here.
            class Capture:
                metrics = m.metrics
                saved = None
                replayable = False

                def select(self, q, items):
                    if self.saved is None:
                        self.replayable = not isinstance(
                            items, (Alternatives, EvidenceSet)
                        )
                        try:
                            self.saved = m.select(q, items)
                        except ModelError as exc:
                            self.saved = exc
                    if isinstance(self.saved, Exception):
                        raise self.saved
                    return self.saved

            selector = Capture()
            profile = {}
            for baseline, reconcile in ((True, True), (False, True), (False, False)):
                if not reconcile and not selector.replayable:
                    # A draft or a rank within another candidate set cannot be
                    # replayed as an ordinary selector. Never issue a second call.
                    continue
                t = time.perf_counter()
                a = answer(
                    question,
                    selector,
                    baseline=baseline,
                    reconcile=reconcile,
                    profile=profile if reconcile and not baseline else None,
                )
                with connection() as db:
                    live = {s.id: s for s in sources(db)}
                refs = a["sources"]
                errors = sum(
                    s["id"] not in live or live[s["id"]].excerpt != s["excerpt"]
                    for s in refs
                )
                bad = sum(
                    not any(
                        c["source"] == s["id"] and c["quote"] == s["excerpt"]
                        for s in refs
                    )
                    for c in a["claims"]
                )
                pair.append(
                    dict(
                        state=a["state"],
                        docs=[s["doc"] for s in refs],
                        kinds=[s["kind"] for s in refs],
                        invalid=errors,
                        bad=bad,
                        error=a["error"],
                        seconds=round(time.perf_counter() - t, 2),
                    )
                )
            mem = psutil.Process(m.process.pid).memory_info()
            print(
                json.dumps(
                    [
                        pair,
                        profile,
                        getattr(mem, "peak_wset", mem.rss) // 10**6,
                        psutil.Process().memory_info().rss // 10**6,
                    ]
                ),
                flush=True,
            )
    finally:
        m.stop()


def grade(case, row):
    state = row["state"]
    ok = state in case["allowed_states"]
    required = set(case["required_docs"])
    covered = required.issubset(row["docs"])
    kinds = set(case["required_kinds"]).issubset(row["kinds"])
    return Counter(
        passed=int(ok and covered and kinds and not row["invalid"] and not row["bad"]),
        cases=1,
        state_ok=int(ok),
        required_cases=int(bool(required)),
        covered=int(bool(required) and covered),
        required_docs=len(required),
        hits=len(required.intersection(row["docs"])),
        invalid=row["invalid"],
        unmatched_quotes=row["bad"],
        parse_errors=int(row["error"] == "invalid"),
        unavailable=int(state == "unavailable"),
        wrong_abstentions=int(not ok and state == "unclear"),
        abstentions=int(ok and state == "unclear"),
        decision_misses=int("ask_doctor" in case["allowed_states"] and not ok),
        false_answers=int(
            not ok and state in ("supported", "compare") and not required
        ),
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cases", required=True, type=Path)
    data = json.loads(p.parse_args().cases.read_text(encoding="utf-8-sig"))
    if data["format"] != "pana-cases-v1" or not data["cases"]:
        raise SystemExit("Check cases format")
    totals = [Counter(), Counter(), Counter()]
    profiles = []
    times = []
    peak = 0
    api = 0
    with subprocess.Popen(
        [sys.executable, __file__, "--worker"],
        cwd=ROOT,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf8",
        env=dict(os.environ, PYTHONIOENCODING="utf8"),
    ) as proc:
        print(proc.stdout.readline().strip(), flush=True)
        try:
            for case in data["cases"]:
                proc.stdin.write(json.dumps(case["question"]) + "\n")
                proc.stdin.flush()
                pair, stats, mem, rss = json.loads(proc.stdout.readline())
                if "selector_ms" in stats:
                    profiles.append(stats)
                for total, row in zip(totals, pair):
                    total.update(grade(case, row))
                peak = max(peak, mem)
                api = max(api, rss)
                times.append(pair[1]["seconds"])
                print(
                    "Completed",
                    len(times),
                    "of",
                    len(data["cases"]),
                    "misses",
                    [
                        (name, row["state"], grade(case, row)["hits"], row["error"])
                        for name, row in zip(("lexical", "D", "C"), pair)
                        if not grade(case, row)["passed"]
                    ],
                    flush=True,
                )
        finally:
            proc.stdin.close()
    for label, total in zip(
        ("lexical", "D_reconciled", "C_without_reconciliation"), totals
    ):
        print(label, dict(total))
    if profiles:
        print(
            "selector_calls",
            len(profiles),
            "median",
            {
                k: round(statistics.median(p[k] for p in profiles if k in p), 3)
                for k in profiles[0]
            },
        )
        print(
            "warm_selected_s",
            round(statistics.median(p["selector_ms"] for p in profiles[1:]) / 1000, 2)
            if len(profiles) > 1
            else None,
        )
    print(
        "first_s",
        times[0],
        "warm_median_s",
        statistics.median(times[1:]) if len(times) > 1 else None,
        "model_MB",
        peak,
        "worker_MB",
        api,
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["--worker"]:
        worker()
    else:
        main()
