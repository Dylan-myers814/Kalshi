# Kalshi 99/1 Odds Analysis

Python tooling to analyze how often settled Kalshi binary markets that close at 99/1 implied odds (YES price >= 99 cents) actually resolve YES.

## What this project does

- Authenticates to Kalshi using RSA-signed API requests from `.env` credentials.
- Fetches settled markets from both:
  - historical endpoints
  - live trading API settled markets
- Checkpoints large fetches to disk and resumes after interruption.
- Filters to binary outcomes (`yes` / `no`) and computes win rate for markets that closed at `YES >= 99c` by API `last_price`.
- Exports a summary CSV of matching markets.

## Files

- `kalshi_client.py` - signed API client + `.env` loader
- `analyze_99_odds.py` - main fetch + analysis pipeline
- `jsonl_to_csv.py` - stream convert large JSONL market files to CSV
- `jsonl_to_excel.py` - stream convert large JSONL to Excel sheets

## Setup

1. Create and activate a virtual environment (optional but recommended).
2. Install dependencies:

```bash
pip install requests cryptography xlsxwriter
```

3. Create `.env` in project root:

```env
KALSHI_API_KEY_ID=your_api_key_id
KALSHI_PRIVATE_KEY_PATH=path/to/private_key.pem
KALSHI_BASE_URL=https://api.elections.kalshi.com
```

Notes:
- `KALSHI_PRIVATE_KEY_PATH` is resolved relative to this project folder.
- For production, use the production Kalshi API base URL your account is enabled for.

## Run analysis

No limit:

```bash
python analyze_99_odds.py
```

With a market limit:

```bash
python analyze_99_odds.py 10000
```

The script writes:
- `99_odds_closed_by_api.csv`
- checkpoint/data files used for resume (`live_settled_checkpoint.json`, `historical_checkpoint.json`, and JSONL market files)

## Resume behavior

- Fetch checkpoints are written every 100,000 markets.
- On restart, the script resumes from saved cursor + saved markets without duplicating already-written pages.

## Converting large JSONL files

CSV:

```bash
python jsonl_to_csv.py
```

Excel:

```bash
python jsonl_to_excel.py
```

The Excel converter automatically creates additional sheets once a sheet reaches Excel's row limit.
