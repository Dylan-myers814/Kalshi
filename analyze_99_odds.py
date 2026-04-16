"""
99/1 odds analysis: Of markets where YES hit 99% implied probability (99¢),
what percent actually resolve YES (win) vs NO (lose)?
"""
import json
import time
from pathlib import Path

import requests
from kalshi_client import kalshi_request, load_env

# Checkpoint every N markets so we can resume after timeout (historical and live)
CHECKPOINT_INTERVAL = 100_000
_SCRIPT_DIR = Path(__file__).resolve().parent
LIVE_MARKETS_PATH = _SCRIPT_DIR / "live_settled_markets.jsonl"
LIVE_CHECKPOINT_PATH = _SCRIPT_DIR / "live_settled_checkpoint.json"
HISTORICAL_MARKETS_PATH = _SCRIPT_DIR / "historical_markets.jsonl"
HISTORICAL_CHECKPOINT_PATH = _SCRIPT_DIR / "historical_checkpoint.json"


def _load_live_checkpoint():
    """Load saved live markets and cursor. Returns (list, cursor) or (None, None) if no checkpoint or already done."""
    if not LIVE_CHECKPOINT_PATH.exists():
        return None, None
    try:
        with open(LIVE_CHECKPOINT_PATH, encoding="utf-8") as f:
            cp = json.load(f)
    except (json.JSONDecodeError, OSError):
        return None, None
    cursor = cp.get("cursor")
    count = cp.get("count", 0)
    # cursor null/empty and count > 0 means we finished previously; return full list from file
    if not cursor and count > 0:
        out = []
        with open(LIVE_MARKETS_PATH, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    out.append(json.loads(line))
        return out, None
    if not cursor or count == 0:
        return None, None
    # Partial: load 'count' markets from file, resume with cursor
    out = []
    with open(LIVE_MARKETS_PATH, encoding="utf-8") as f:
        for _ in range(count):
            line = f.readline()
            if not line:
                break
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out, cursor


def _save_live_checkpoint(cursor, markets_to_append, total_count):
    """Append markets to JSONL and write checkpoint JSON. total_count = total markets on disk after this append."""
    with open(LIVE_MARKETS_PATH, "a", encoding="utf-8") as f:
        for m in markets_to_append:
            f.write(json.dumps(m, ensure_ascii=False) + "\n")
    with open(LIVE_CHECKPOINT_PATH, "w", encoding="utf-8") as f:
        json.dump({"cursor": cursor, "count": total_count}, f)


def _load_historical_checkpoint():
    """Load saved historical markets and cursor. Returns (list, cursor) or (None, None) if no checkpoint or already done."""
    if not HISTORICAL_CHECKPOINT_PATH.exists():
        return None, None
    try:
        with open(HISTORICAL_CHECKPOINT_PATH, encoding="utf-8") as f:
            cp = json.load(f)
    except (json.JSONDecodeError, OSError):
        return None, None
    cursor = cp.get("cursor")
    count = cp.get("count", 0)
    if not cursor and count > 0:
        out = []
        with open(HISTORICAL_MARKETS_PATH, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    out.append(json.loads(line))
        return out, None
    if not cursor or count == 0:
        return None, None
    out = []
    with open(HISTORICAL_MARKETS_PATH, encoding="utf-8") as f:
        for _ in range(count):
            line = f.readline()
            if not line:
                break
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out, cursor


def _save_historical_checkpoint(cursor, markets_to_append, total_count):
    """Append markets to JSONL and write checkpoint JSON."""
    with open(HISTORICAL_MARKETS_PATH, "a", encoding="utf-8") as f:
        for m in markets_to_append:
            f.write(json.dumps(m, ensure_ascii=False) + "\n")
    with open(HISTORICAL_CHECKPOINT_PATH, "w", encoding="utf-8") as f:
        json.dump({"cursor": cursor, "count": total_count}, f)


def get_cutoff(env):
    """GET /historical/cutoff -> market_settled_ts (may be int or ISO string)."""
    data = kalshi_request("GET", "/historical/cutoff", env=env)
    ts = data.get("market_settled_ts") or data.get("market_settled_timestamp") or 0
    if isinstance(ts, str) and ts.isdigit():
        return int(ts)
    return ts


def fetch_all_historical_markets(env, limit=500, max_total=None):
    """Paginate GET /historical/markets. Checkpoints every 100k to disk; resumes from checkpoint if present."""
    out, cursor = _load_historical_checkpoint()
    if out is not None and cursor is None:
        print(f"  Historical: resuming from checkpoint (already complete): {len(out)} markets", flush=True)
        return out[:max_total] if max_total else out
    written_count = 0
    if out is not None and cursor is not None:
        written_count = len(out)
        print(f"  Historical: resuming from checkpoint ({len(out)} markets so far)...", flush=True)
    else:
        out = []
        cursor = None
        if HISTORICAL_MARKETS_PATH.exists():
            HISTORICAL_MARKETS_PATH.unlink()
        if HISTORICAL_CHECKPOINT_PATH.exists():
            HISTORICAL_CHECKPOINT_PATH.unlink()

    max_retries = 3
    retry_delay = 5

    while True:
        for attempt in range(max_retries):
            try:
                params = {"limit": limit}
                if cursor is not None:
                    params["cursor"] = cursor
                data = kalshi_request("GET", "/historical/markets", params=params, env=env)
                break
            except (requests.exceptions.ConnectionError, requests.exceptions.Timeout):
                if attempt == max_retries - 1:
                    raise
                print(f"  Historical: connection error, retry in {retry_delay}s ({attempt + 1}/{max_retries})...", flush=True)
                time.sleep(retry_delay)
        else:
            data = None
        if data is None:
            raise RuntimeError("Failed to get response after retries")

        markets = data.get("markets") or data.get("market") or []
        if isinstance(markets, dict):
            markets = [markets]
        out.extend(markets)
        if len(out) >= 100 and (len(out) - len(markets)) // 100 < len(out) // 100:
            print(f"  Historical: {len(out)} markets...", flush=True)
        if max_total and len(out) >= max_total:
            if written_count < len(out):
                _save_historical_checkpoint(data.get("cursor"), out[written_count:], len(out))
                print(f"  Historical: checkpoint saved ({len(out)} markets on disk)", flush=True)
            return out[:max_total]
        cursor = data.get("cursor")
        if len(out) >= written_count + CHECKPOINT_INTERVAL and cursor:
            chunk = out[written_count:written_count + CHECKPOINT_INTERVAL]
            written_count += len(chunk)
            _save_historical_checkpoint(cursor, chunk, written_count)
            print(f"  Historical: checkpoint saved ({written_count} markets on disk)", flush=True)
        if not cursor:
            if written_count < len(out):
                _save_historical_checkpoint(None, out[written_count:], len(out))
            break
        time.sleep(0.2)

    return out


def fetch_all_settled_live_markets(env, limit=100, max_total=None):
    """Paginate GET /markets?status=settled. Checkpoints every 100k to disk; resumes from checkpoint if present."""
    # Try resume from checkpoint
    out, cursor = _load_live_checkpoint()
    if out is not None and cursor is None:
        print(f"  Live settled: resuming from checkpoint (already complete): {len(out)} markets", flush=True)
        return out[:max_total] if max_total else out
    written_count = 0
    if out is not None and cursor is not None:
        written_count = len(out)
        print(f"  Live settled: resuming from checkpoint ({len(out)} markets so far)...", flush=True)
    else:
        out = []
        cursor = None
        # Fresh start: remove old checkpoint files so we don't append to stale data
        if LIVE_MARKETS_PATH.exists():
            LIVE_MARKETS_PATH.unlink()
        if LIVE_CHECKPOINT_PATH.exists():
            LIVE_CHECKPOINT_PATH.unlink()

    max_retries = 3
    retry_delay = 5

    while True:
        for attempt in range(max_retries):
            try:
                params = {"status": "settled", "limit": limit}
                if cursor is not None:
                    params["cursor"] = cursor
                data = kalshi_request("GET", "/markets", params=params, env=env)
                break
            except (requests.exceptions.ConnectionError, requests.exceptions.Timeout):
                if attempt == max_retries - 1:
                    raise
                print(f"  Live settled: connection error, retry in {retry_delay}s ({attempt + 1}/{max_retries})...", flush=True)
                time.sleep(retry_delay)
        else:
            data = None
        if data is None:
            raise RuntimeError("Failed to get response after retries")

        markets = data.get("markets") or data.get("market") or []
        if isinstance(markets, dict):
            markets = [markets]
        out.extend(markets)
        if len(out) >= 100 and (len(out) - len(markets)) // 100 < len(out) // 100:
            print(f"  Live settled: {len(out)} markets...", flush=True)
        if max_total and len(out) >= max_total:
            # Save full fetch to checkpoint (with cursor to resume later) before capping return
            if written_count < len(out):
                _save_live_checkpoint(data.get("cursor"), out[written_count:], len(out))
                print(f"  Live settled: checkpoint saved ({len(out)} markets on disk)", flush=True)
            return out[:max_total]
        cursor = data.get("cursor")
        # Checkpoint every CHECKPOINT_INTERVAL
        if len(out) >= written_count + CHECKPOINT_INTERVAL and cursor:
            chunk = out[written_count:written_count + CHECKPOINT_INTERVAL]
            written_count += len(chunk)
            _save_live_checkpoint(cursor, chunk, written_count)
            print(f"  Live settled: checkpoint saved ({written_count} markets on disk)", flush=True)
        if not cursor:
            if written_count < len(out):
                _save_live_checkpoint(None, out[written_count:], len(out))
            break
        time.sleep(0.2)

    return out


def market_result(m):
    """Normalize result: yes, no, scalar, void."""
    r = m.get("result") or m.get("market_result") or ""
    return (r or "").lower().strip()


def market_closing_price_cents(m):
    """Return the closing/last YES price in cents from the market object (last_price or last_price_dollars)."""
    v = m.get("last_price")
    if v is not None:
        if isinstance(v, (int, float)):
            return int(v) if v >= 1 else int(round(float(v) * 100))
        if isinstance(v, str):
            try:
                x = float(v)
                return int(round(x * 100)) if 0 < x <= 1 else int(x)
            except (TypeError, ValueError):
                pass
    v = m.get("last_price_dollars")
    if v is not None:
        try:
            x = float(v)
            return int(round(x * 100)) if 0 <= x <= 1 else int(x)
        except (TypeError, ValueError):
            pass
    return 0


def closed_at_99_by_api(m):
    """True if the market's closing price (last_price) was >= 99¢ (99/1 odds)."""
    return market_closing_price_cents(m) >= 99


def fetch_candlesticks(ticker, env, start_ts, end_ts, period_interval=60):
    """
    GET historical candlesticks. period_interval: 1, 60, or 1440 (minutes).
    Returns (candles_list, status) where status is "ok", "request_failed", or "empty".
    """
    if not start_ts or not end_ts or start_ts >= end_ts:
        return None, "skipped_no_times"
    path = f"/historical/markets/{ticker}/candlesticks"
    params = {
        "start_ts": start_ts,
        "end_ts": end_ts,
        "period_interval": period_interval,
    }
    try:
        data = kalshi_request("GET", path, params=params, env=env)
    except Exception:
        return None, "request_failed"
    candles = data.get("candlesticks") or data.get("candles") or []
    if not candles:
        return [], "empty"
    return candles, "ok"


def candle_high_cents(candle):
    """Return the YES high price in cents from a candlestick.
    Kalshi returns yes_ask/yes_bid with OHLC as dollar strings: "1.0000", "0.9900".
    """
    def to_cents(v):
        if v is None:
            return 0
        if isinstance(v, (int, float)):
            # API may return cents (99) or dollars (0.99)
            if isinstance(v, float) and 0 < v <= 1:
                return int(round(v * 100))
            return int(v)
        if isinstance(v, str):
            try:
                x = float(v)
                # Dollar format (0.99, 1.0) -> cents
                if 0 < x <= 1:
                    return int(round(x * 100))
                return int(x)
            except (TypeError, ValueError):
                return 0
        if isinstance(v, dict):
            best_inner = 0
            for k in ("high", "close", "open", "low", "max", "yes", "mid"):
                c = to_cents(v.get(k))
                if c > best_inner:
                    best_inner = c
            return best_inner
        return 0
    best = 0
    # PriceDistribution: price.high, price.close (OHLC in cents)
    price_dist = candle.get("price")
    if isinstance(price_dist, dict):
        for k in ("high", "close", "open", "low"):
            c = to_cents(price_dist.get(k))
            if c > best:
                best = c
    # Flat or other shapes
    for key in ("high", "yes_high", "close", "yes_close", "yes_price", "price", "yes_ask", "yes_bid"):
        v = candle.get(key)
        if v is not None:
            c = to_cents(v)
            if c > best:
                best = c
    return best


def candle_close_cents(candle):
    """Return the YES close price in cents from a candlestick (yes_ask.close)."""
    def to_cents(v):
        if v is None:
            return 0
        if isinstance(v, (int, float)):
            if isinstance(v, float) and 0 < v <= 1:
                return int(round(v * 100))
            return int(v)
        if isinstance(v, str):
            try:
                x = float(v)
                if 0 < x <= 1:
                    return int(round(x * 100))
                return int(x)
            except (TypeError, ValueError):
                return 0
        if isinstance(v, dict):
            return to_cents(v.get("close") or v.get("high") or v.get("open"))
        return 0
    for key in ("yes_ask", "yes_bid", "price"):
        v = candle.get(key)
        if isinstance(v, dict):
            c = to_cents(v.get("close") or v.get("high") or v.get("open"))
            if c > 0:
                return c
    return to_cents(candle.get("close"))


def hit_99(candles):
    """True if any candlestick had YES high >= 99 (99% implied probability)."""
    if not candles:
        return False
    for c in candles:
        if candle_high_cents(c) >= 99:
            return True
    return False


def closed_at_99(candles):
    """True if the last 1-minute candlestick had YES close >= 99 (stricter: ended at 99¢)."""
    if not candles:
        return False
    last = max(candles, key=lambda c: c.get("end_period_ts") or 0)
    return candle_close_cents(last) >= 99


def _parse_ts(v):
    """Convert to unix seconds (int)."""
    if v is None:
        return 0
    if isinstance(v, int):
        return v // 1000 if v > 1e12 else v
    if isinstance(v, str):
        if v.isdigit():
            n = int(v)
            return n // 1000 if n > 1e12 else n
        try:
            from datetime import datetime
            # Z -> UTC
            s = v.replace("Z", "+00:00")
            if "+" not in s and s[-1] != "Z":
                s = s + "+00:00"
            dt = datetime.fromisoformat(s)
            return int(dt.timestamp())
        except Exception:
            return 0
    return 0


def get_market_times(m):
    """Return (start_ts, end_ts) in unix seconds for candlestick range."""
    end = _parse_ts(m.get("close_time") or m.get("expiration_time") or m.get("updated_time"))
    start = _parse_ts(m.get("open_time") or m.get("created_time"))
    if not end and start:
        end = start + 86400 * 30
    if not start and end:
        start = max(0, end - 86400 * 30)
    return start, end


def main():
    import sys
    env = load_env()
    max_markets = None
    if len(sys.argv) > 1 and sys.argv[1].isdigit():
        max_markets = int(sys.argv[1])
        print(f"Limit: process at most {max_markets} markets")
    print("Fetching cutoff...")
    get_cutoff(env)
    # Full run: no cap. With limit: cap fetch to 2x limit.
    fetch_cap = (max_markets * 2) if max_markets else None
    print("Fetching historical (settled) markets...")
    historical = fetch_all_historical_markets(env, max_total=fetch_cap)
    print("Fetching live settled markets...")
    live = fetch_all_settled_live_markets(env, max_total=fetch_cap)

    # Dedupe by ticker; prefer live for recency if both
    by_ticker = {}
    for m in historical:
        t = (m.get("ticker") or "").strip()
        if t:
            by_ticker[t] = m
    for m in live:
        t = (m.get("ticker") or "").strip()
        if t:
            by_ticker[t] = m
    settled = list(by_ticker.values())
    print(f"Total settled markets (deduped): {len(settled)}")

    # Filter binary: result in yes | no only
    binary = [m for m in settled if market_result(m) in ("yes", "no")]
    if max_markets:
        binary = binary[:max_markets]
    print(f"Binary (yes/no) settled to check: {len(binary)}")

    # Debug: show price fields on first few binary markets so we can see why last_price >= 99 might be 0
    print()
    print("--- DEBUG: sample market price fields (first 5 binary) ---")
    for i, m in enumerate(binary[:5]):
        ticker = m.get("ticker", "")
        lp = m.get("last_price")
        lpd = m.get("last_price_dollars")
        cents = market_closing_price_cents(m)
        result = market_result(m)
        print(f"  {ticker}: last_price={lp!r}, last_price_dollars={lpd!r} -> cents={cents}, result={result}")
    # Also show any keys that look like price (so we can add them if needed)
    if binary:
        sample = binary[0]
        price_keys = [k for k in sample.keys() if "price" in k.lower() or "value" in k.lower() or "settlement" in k.lower()]
        print(f"  Price-related keys in market object: {price_keys}")
    print()

    # Closed at 99/1 by API (last_price) - only metric we care about
    closed_at_99_by_api_list = [m for m in binary if closed_at_99_by_api(m)]
    n_yes_api = sum(1 for m in closed_at_99_by_api_list if market_result(m) == "yes")
    n_no_api = sum(1 for m in closed_at_99_by_api_list if market_result(m) == "no")
    total_api = n_yes_api + n_no_api

    print("--- Result: Closed at 99/1 (by API last_price) ---")
    if total_api == 0:
        print("  No markets with last_price >= 99¢ in this sample.")
        print("  Check DEBUG above: if last_price/last_price_dollars are missing or wrong, we may need another field.")
    else:
        win_api = (n_yes_api / total_api) * 100
        print(f"  Markets: {total_api}  |  Resolved YES (win): {n_yes_api} ({win_api:.1f}%)  |  Resolved NO (lose): {n_no_api}")
        print(f"  Win rate: {win_api:.1f}%  (expected ~99%% if well-calibrated)")

    api_summary_path = Path(__file__).resolve().parent / "99_odds_closed_by_api.csv"
    with open(api_summary_path, "w", encoding="utf-8") as f:
        f.write("ticker,result,last_price_cents\n")
        for m in closed_at_99_by_api_list:
            cents = market_closing_price_cents(m)
            f.write(f"{m.get('ticker', '')},{market_result(m)},{cents}\n")
    print(f"Closed-at-99-by-API list saved to {api_summary_path}")
    print()


if __name__ == "__main__":
    main()
