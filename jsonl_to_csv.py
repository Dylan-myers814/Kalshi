"""
Stream live_settled_markets.jsonl to CSV. Handles ~15GB file by processing line-by-line.
Nested values (dict, list) are JSON-serialized.
"""
import csv
import json
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
JSONL_PATH = SCRIPT_DIR / "live_settled_markets.jsonl"
CSV_PATH = SCRIPT_DIR / "live_settled_markets.csv"


def flatten_value(v):
    """Convert value for CSV: scalars as str, dict/list as JSON string."""
    if v is None:
        return ""
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    return str(v)


def main():
    # Single pass: first record defines columns, then stream all
    count = 0
    columns = None
    with open(JSONL_PATH, "r", encoding="utf-8") as fin:
        with open(CSV_PATH, "w", encoding="utf-8", newline="") as fout:
            writer = None
            for line in fin:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                    if columns is None:
                        columns = list(obj.keys())
                        writer = csv.DictWriter(fout, fieldnames=columns, extrasaction="ignore")
                        writer.writeheader()
                        print(f"Columns: {len(columns)}", flush=True)
                    row = {k: flatten_value(obj.get(k)) for k in columns}
                    writer.writerow(row)
                    count += 1
                    if count % 100_000 == 0:
                        print(f"  Written {count} rows...", flush=True)
                except json.JSONDecodeError:
                    continue

    if columns is None:
        print("No valid records found.")
    else:
        print(f"Done. Wrote {count} rows to {CSV_PATH}")


if __name__ == "__main__":
    main()
