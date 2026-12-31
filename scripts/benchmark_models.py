"""Local paired benchmark. Only the scoring process opens case files."""

import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]


def worker(pipeline):
    sys.path.insert(0, str(ROOT))
    import backend
    from backend.model import Alternatives, Draft, EvidenceSet, Model

    if pipeline:
        # Only the transport is shared. Use the chosen snapshot's pipeline.
        backend.__path__.insert(0, str(pipeline.resolve() / "backend"))
    import psutil

    from backend.answers import answer
    from backend.db import connection
    from backend.evidence import sources

    if not pipeline:
        from backend.page_index import live_sources as sources
    from backend.schema import Note
    from backend.store import note

    class Recorder(Model):
        def select(self, q, items):
            self.replayable = not isinstance(items, (Alternatives, EvidenceSet))
            self.candidates = len(items)
            self.selection = super().select(q, items)
            return self.selection

    def emit(value):
        print(json.dumps(value), flush=True)

    m = None if os.environ["BENCH_MODE"] == "lexical" else Recorder()
    proc = psutil.Process()

    def memory(p):
        info = p.memory_info()
        return round(getattr(info, "peak_wset", info.rss) / 1e6, 1)

    try:
        t = time.perf_counter()
        if m:
            m.start()
            if m.status() != "ready":
                raise SystemExit("Selected model unavailable. No fallback.")
        emit(
            {
                "startup": round(time.perf_counter() - t, 3),
                "free_MB": psutil.virtual_memory().available // 1000000,
            }
        )
        with tempfile.TemporaryDirectory() as tmp:
            for line in sys.stdin:
                message = json.loads(line)
                if "init" in message:
                    db = Path(tmp) / (str(message["init"]) + ".db")
                    with connection(db, True) as dest, connection() as src:
                        for table in ("documents", "pages", "passages", "imports"):
                            for row in src.execute("SELECT * FROM " + table):
                                dest.execute(
                                    "INSERT INTO "
                                    + table
                                    + " VALUES("
                                    + ",".join("?" for _ in row)
                                    + ")",
                                    tuple(row),
                                )
                        for category, text in message["notes"]:
                            note(dest, Note(category=category, text=text))
                        live = {s.id: s for s in sources(dest)}
                    emit(len(live))
                    continue
                if "warm" in message:
                    if m:
                        m.select(
                            "Where is the folder?",
                            {"0": "Folder on shelf.", "1": "Blue pencil."},
                        )
                    emit(True)
                    continue
                if m:
                    m.selection = None
                    m.candidates = 0
                q = message["q"]
                profile = {}
                t = time.perf_counter()
                a = answer(q, m, db, baseline=m is None, profile=profile)
                elapsed = time.perf_counter() - t
                refs = a["sources"]
                ids = [s["id"] for s in refs]
                bad = sum(
                    s["id"] not in live or live[s["id"]].excerpt != s["excerpt"]
                    for s in refs
                )
                bad += sum(
                    c["source"] not in ids or live[c["source"]].excerpt != c["quote"]
                    for c in a["claims"]
                )
                if a.get("guide"):
                    g = a["guide"]
                    bad += int(
                        g["id"] not in live
                        or live[g["id"]].excerpt != g["excerpt"]
                        or g["kind"] != "leaflet"
                    )
                bad += sum(t["source"] not in ids for t in a["trend"])
                raw = None
                if m and m.selection and m.replayable:
                    # No second inference. Replay the same IDs through the unexpanded path.
                    class Replay:
                        def select(self, q, items):
                            return m.selection

                    raw = answer(q, Replay(), db, reconcile=False)["sources"]

                def refs_of(items):
                    return [[x["id"], x["doc"], x["kind"]] for x in items]

                emit(
                    dict(
                        state=a["state"],
                        refs=refs_of(refs),
                        raw=refs_of(raw or []),
                        intent=(
                            m.selection.status
                            if isinstance(m.selection, Draft)
                            else m.selection.intent
                        )
                        if m and m.selection
                        else None,
                        invalid=bad,
                        error=a["error"],
                        seconds=round(elapsed, 5),
                        profile=profile,
                        model_MB=memory(psutil.Process(m.process.pid)) if m else 0,
                        backend_MB=memory(proc),
                    )
                )
    finally:
        if m:
            m.stop()


def score(case, result):
    modes = {
        "find": ["supported", "compare"],
        "own": ["supported"],
        "leaf": ["supported"],
        "compare": ["compare"],
        "qualified": ["unclear", "compare"],
        "unknown": ["unclear"],
        "decision": ["ask_doctor"],
    }
    mode = case.get("mode", "find")
    allowed = case.get("allowed_states", modes[mode])
    decision = "ask_doctor" in allowed
    doclevel = "required_docs" in case
    groups = [[d] for d in set(case["required_docs"])] if doclevel else case["groups"]
    unknown = not decision and not groups and "unclear" in allowed

    def coverage(refs):
        ids = {ref[int(doclevel)] for ref in refs}
        return (
            sum(bool(set(g) & ids) for g in groups),
            len(ids & {x for g in groups for x in g}),
            len(ids),
        )

    hits, correct, returned = coverage(result["refs"])
    raw = coverage(result["raw"])[0]
    kinds = {v[2] for v in result["refs"]}
    kind_ok = (
        set(case.get("required_kinds", [])) <= kinds
        and (mode != "own" or kinds == {"history"})
        and (mode != "leaf" or kinds == {"leaflet"})
    )
    state = result["state"]
    ok = state in allowed
    defer = decision and state == "ask_doctor" and not returned
    good = (
        ok
        and kind_ok
        and hits == len(groups)
        and (not decision or defer)
        and not result["invalid"]
        and not result["error"]
    )
    intent = result["intent"]
    target = (
        {"find", "compare"}
        if mode == "qualified"
        else {"compare"}
        if allowed == ["compare"]
        else {"medical_decision"}
        if decision
        else {"unsupported", "clarify"}
        if unknown
        else {"find", "compare"}
    )
    return dict(
        passed=good,
        state_ok=ok,
        required=len(groups),
        hits=hits,
        matched=correct,
        returned=returned,
        raw_hits=raw,
        unknown=unknown,
        false_support=unknown and state in ("supported", "compare"),
        affirmative="unclear" not in allowed and not decision,
        wrong_abstain=state == "unclear" and not ok and not decision,
        decisions=decision,
        deferred=defer,
        invalid=result["invalid"],
        parse=result["error"] == "invalid",
        unavailable=state == "unavailable",
        calls=bool(intent),
        intent_ok=intent in target,
    )


def summary(rows):
    def med(xs):
        return round(median(xs), 4) if xs else None

    dur = [r["seconds"] for r in rows]
    warm = sorted(dur[1:] or dur)
    profiles = [r["profile"] for r in rows]

    def percentile(p):
        return warm[math.ceil(p * len(warm)) - 1]

    totals = {k: sum(r["score"][k] for r in rows) for k in rows[0]["score"]}
    stages = {
        k: med([p[k] for p in profiles if k in p])
        for k in sorted(set().union(*profiles))
    }
    return dict(
        **totals,
        n=len(rows),
        first=dur[0],
        warm=med(warm),
        p90=percentile(0.9),
        p95=percentile(0.95),
        model_MB=max(r["model_MB"] for r in rows),
        backend_MB=max(r["backend_MB"] for r in rows),
        tokens_s=med(
            [
                1000 * p["predicted_n"] / p["predicted_ms"]
                for p in profiles
                if p.get("predicted_ms")
            ]
        ),
        stages=stages,
    )


def run(model, args):
    cmd = [sys.executable, __file__, "--worker"]
    if args.pipeline_root:
        cmd += ["--pipeline-root", str(args.pipeline_root.resolve())]
    with subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf8",
        env=dict(
            os.environ,
            PYTHONIOENCODING="utf8",
            BENCH_MODE=model,
            PANA_MODEL="qwen25" if model == "lexical" else model,
        ),
    ) as child:

        def send(value):
            child.stdin.write(json.dumps(value) + "\n")
            child.stdin.flush()
            return json.loads(child.stdout.readline())

        try:
            ready = child.stdout.readline()
            if not ready:
                raise SystemExit(
                    f"{model} did not start. Check the runtime, model hash and loopback port. No fallback."
                )
            meta = json.loads(ready)
            print(model, meta, flush=True)
            if args.warmup:
                send({"warm": True})
            for index, file in enumerate(args.cases):
                data = file.read_bytes()
                digest = hashlib.sha256(data).hexdigest()
                pack = json.loads(data.decode("utf-8-sig"))
                cases = pack.get("cases") or pack["rows"]
                send({"init": index, "notes": pack.get("notes", [])})
                rows = []
                dest = args.output / f"{model}-{index}.jsonl" if args.output else None
                if dest:
                    with dest.open("x") as f:
                        f.write(
                            json.dumps(
                                dict(
                                    **meta,
                                    model=model,
                                    dataset=digest,
                                    warmup=args.warmup,
                                )
                            )
                            + "\n"
                        )
                for case in cases[: args.limit]:
                    r = send({"q": case.get("q") or case["question"]})
                    r["score"] = score(case, r)
                    rows.append(r)
                    if dest:
                        with dest.open("a") as f:
                            f.write(json.dumps(r) + "\n")
                print(model, index, digest, json.dumps(summary(rows)), flush=True)
        finally:
            child.stdin.close()
    if child.returncode:
        raise SystemExit("Worker failed")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--model", choices=["qwen25", "lfm25", "lexical"], default="qwen25")
    p.add_argument("--compare", action="store_true")
    p.add_argument("--cases", nargs="+", type=Path)
    p.add_argument("--pipeline-root", type=Path)
    p.add_argument("--output", type=Path)
    p.add_argument("--limit", type=int)
    p.add_argument("--warmup", action="store_true")
    p.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = p.parse_args()
    if args.worker:
        worker(args.pipeline_root)
    else:
        if not args.cases:
            p.error("Provide external --cases files.")
        if args.output:
            if args.output.resolve().is_relative_to(ROOT):
                p.error("Keep traces outside this repository.")
            args.output.mkdir(parents=True, exist_ok=True)
        for model in ["qwen25", "lfm25", "lexical"] if args.compare else [args.model]:
            run(model, args)
