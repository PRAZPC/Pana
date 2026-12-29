import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.ingest import Invalid, import_pack

if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    p = argparse.ArgumentParser()
    p.add_argument("--zip", type=Path, required=True)
    p.add_argument("--anchors", type=Path)
    p.add_argument("--database", type=Path)
    args = p.parse_args()
    if not args.zip.is_file():
        sys.exit(
            "ZIP not found. Supply --zip with the original local file, including its extension."
        )
    if args.anchors and not args.anchors.is_file():
        sys.exit(
            "Missing source index. Use --anchors config/anchors.json from the project root."
        )
    try:
        print(import_pack(args.zip, args.anchors, args.database))
    except Invalid as exc:
        sys.exit(
            "Import refused: "
            + str(exc)
            + ". Check the original ZIP, matching index and pinned parser. Preserve existing data."
        )
    except Exception as exc:
        sys.exit(
            "Check archive, index and database. Import failed: " + type(exc).__name__
        )
