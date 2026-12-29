"""For trusted re-exports only. The user maps an independently reviewed PDF to each brief slot."""

import argparse
import json
import sys
from pathlib import Path
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.ingest import SLOTS, pypdf, read_zip, sha

p = argparse.ArgumentParser()
p.add_argument("--zip", type=Path, required=True)
p.add_argument("--out", type=Path, required=True)
args = p.parse_args()
valid = read_zip(args.zip)
docs = []
with ZipFile(args.zip) as z:
    names = {
        sha(z.read(i)): i.filename
        for i in z.infolist()
        if not i.is_dir()
        and i.filename.lower().endswith(".pdf")
        and "__MACOSX/" not in i.filename
        and not Path(i.filename).name.startswith("._")
    }
    for slot, (date, title) in SLOTS.items():
        remaining = list(valid)
        for i, key in enumerate(remaining):
            print(i + 1, ascii(names[key]))
        n = int(
            input(
                f"After checking the original, select {slot} {title} {date} (0 cancels): "
            )
        )
        if not 1 <= n <= len(remaining):
            sys.exit("Cancelled")
        key = remaining[n - 1]
        valid.pop(key)
        docs.append(dict(slot=slot, reviewed=True, sha256=key, spans=[]))
with args.out.open("x", encoding="utf8") as f:
    json.dump(
        dict(
            format="pana-anchors-v1",
            pypdf=pypdf.__version__,
            complete=True,
            documents=docs,
        ),
        f,
    )
