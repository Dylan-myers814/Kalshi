"""
Stream live_settled_markets.jsonl to Excel (.xlsx).
Handles large files by processing line-by-line. Uses multiple sheets
(Excel limit 1,048,576 rows per sheet). Nested values are JSON-serialized.
Requires: pip install xlsxwriter
"""
import json
from pathlib import Path

# Folder containing live_settled_markets.jsonl — change if needed
FOLDER = Path(__file__).resolve().parent
JSONL_PATH = FOLDER / "live_settled_markets.jsonl"
EXCEL_PATH = FOLDER / "live_settled_markets.xlsx"

# Excel 2007+ max rows per sheet
MAX_ROWS_PER_SHEET = 1_048_576


def flatten_value(v):
    """Convert value for Excel: scalars as str, dict/list as JSON string."""
    if v is None:
        return ""
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    return str(v)


def main():
    try:
        import xlsxwriter
    except ImportError:
        print("Please install xlsxwriter: pip install xlsxwriter")
        return

    if not JSONL_PATH.exists():
        print(f"File not found: {JSONL_PATH}")
        return
    print(f"Reading:  {JSONL_PATH}", flush=True)
    print(f"Writing:  {EXCEL_PATH}", flush=True)

    count = 0
    columns = None
    sheet_index = 0
    row_in_sheet = 0
    workbook = None
    worksheet = None
    header_format = None

    with open(JSONL_PATH, "r", encoding="utf-8") as fin:
        for line in fin:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                if columns is None:
                    columns = list(obj.keys())
                    workbook = xlsxwriter.Workbook(EXCEL_PATH, options={"constant_memory": True})
                    header_format = workbook.add_format({"bold": True})
                    worksheet = workbook.add_worksheet(f"Sheet{sheet_index + 1}")
                    for c, col in enumerate(columns):
                        worksheet.write(0, c, col, header_format)
                    row_in_sheet = 1
                    print(f"Columns: {len(columns)}", flush=True)

                if row_in_sheet >= MAX_ROWS_PER_SHEET:
                    sheet_index += 1
                    worksheet = workbook.add_worksheet(f"Sheet{sheet_index + 1}")
                    for c, col in enumerate(columns):
                        worksheet.write(0, c, col, header_format)
                    row_in_sheet = 1

                row = [flatten_value(obj.get(k)) for k in columns]
                for c, val in enumerate(row):
                    worksheet.write(row_in_sheet, c, val)
                row_in_sheet += 1
                count += 1

                if count % 100_000 == 0:
                    print(f"  Written {count} rows...", flush=True)
            except json.JSONDecodeError:
                continue

    if workbook is not None:
        workbook.close()

    if columns is None:
        print("No valid records found.")
    else:
        print(f"Done. Wrote {count} rows to {EXCEL_PATH} (sheet(s): Sheet1 ... Sheet{sheet_index + 1})")


if __name__ == "__main__":
    main()
