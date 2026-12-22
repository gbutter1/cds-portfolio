"""
Save this month's snapshot of the Polymarket monthly leaderboard.

Source: https://polymarket.com/leaderboard (Monthly, All categories, Profit/Loss),
read through Polymarket's public Data API v2. No key needed.
Writes: projects/leaderboard_audit/data/snapshots/<YYYY-MM-DD>.csv
Run:    python projects/leaderboard_audit/fetch.py
Standard library only. Runs on the 1st of each month in GitHub Actions.
"""
import csv, json, os, re, sys, time, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = "https://data-api.polymarket.com/v2"
HERE = Path(__file__).resolve().parent
TOP = int(os.environ.get("LEADERBOARD_TOP", "200"))
DAY = 86400
BOT_MARKET = re.compile(r"^btc-updown-5m")
COLUMNS = ["rank", "name", "wallet", "reported_profit", "supported_profit", "shares_traded",
           "trades_mostly", "trades_on_profile", "has_trades", "bot_like"]


def get(path, **params):
    """GET one API path, retrying when the service is busy."""
    url = f"{API}/{path}?{urllib.parse.urlencode(params)}"
    for attempt in range(6):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "cds-portfolio"}), timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504):
                raise
            time.sleep(int(e.headers.get("Retry-After") or 2) + attempt * 2)
        except (urllib.error.URLError, TimeoutError):
            time.sleep(2 + attempt * 2)
    raise SystemExit(f"Gave up on {url}")


def category(t):
    s = " ".join(str(t.get(k) or "") for k in ("event_slug", "slug", "title")).lower()
    rules = [
        ("Crypto", r"updown|up or down|bitcoin|btc|ethereum|\beth\b|solana|xrp|crypto|airdrop|fdv|token"),
        ("Economy and interest rates", r"fed |fed-|interest rate|inflation|cpi|gdp|recession|unemployment|ecb|bank-of"),
        ("Esports", r"counter-strike|cs2|dota|league of legends|lol:|lol-|valorant|esports"),
        ("Sports", r" vs\.? |nfl|nba|mlb|nhl|epl|ufc|super bowl|champions league|world cup|premier league|la liga|spread|o/u|tennis|-20\d\d-\d\d-\d\d|championship|finals|playoff"),
        ("Politics", r"president|elect|trump|senate|house|governor|mayor|prime minister|republican|democrat|congress|vote|nominee|party|shutdown|parliament"),
    ]
    return next((name for name, rx in rules if re.search(rx, s)), "Mixed")


def supported_profit(points, reported):
    """Change in trading profit over the last 29 to 32 days, using the window closest to the reported figure."""
    if not points:
        return 0
    end = points[-1]["timestamp"]

    def at(t):
        before = [p for p in points if p["timestamp"] <= t]
        return before[-1]["position_pnl"] if before else 0

    changes = [points[-1]["position_pnl"] - at(end - d * DAY) for d in (29, 30, 31, 32)]
    return round(min(changes, key=lambda c: abs(c - reported)))


def account(row, hidden, since):
    wallet = row["user_id"].lower()
    reported = row["pnl"]
    points = (get("user-pnl", user=wallet, interval="all", fidelity="1d").get("data") or {}).get("points") or []
    trades = get("trades", user=wallet, limit=500, taker_only="false", start=since).get("data") or []
    has_trades = bool(trades) or bool(get("trades", user=wallet, limit=1, taker_only="false", start=1).get("data"))
    stats = get("user-stats", user=wallet).get("data") or {}

    value = {}
    for t in trades:
        k = "5-minute Bitcoin" if BOT_MARKET.match(t.get("slug") or "") else category(t)
        value[k] = value.get(k, 0) + float(t["size"]) * float(t["price"])
    total = sum(value.values())
    top = max(value, key=value.get) if value else None
    mostly = "No trades this month" if not trades else top if value[top] >= 0.6 * total else "Mixed"
    bot_share = value.get("5-minute Bitcoin", 0) / total if total else 0

    name = row.get("user_name") or ""
    if wallet in hidden or not name or name.lower().startswith("0x"):
        name = wallet[:6] + "…" + wallet[-4:]
    return [row["rank"], name, wallet, round(reported), supported_profit(points, reported), round(row.get("volume") or 0),
            mostly, stats.get("trades") or 0, int(has_trades), int(bot_share > 0.95 and (row.get("volume") or 0) < 1_000_000)]


def main():
    with open(HERE / "data" / "hide_names.csv", newline="", encoding="utf-8") as f:
        hidden = {r["wallet"].lower() for r in csv.DictReader(f)}
    board, cursor = [], None
    while len(board) < TOP:
        params = {"cursor": cursor} if cursor else {"category": "overall", "time_period": "month", "sort_by": "PNL", "limit": min(50, TOP)}
        page = get("leaderboard", **params)
        board += page["data"]
        cursor = page["pagination"].get("next_cursor")
        if not page["pagination"].get("has_more"):
            break
    board = board[:TOP]
    since = int(time.time()) - 30 * DAY
    rows = []
    for i, r in enumerate(board, 1):
        rows.append(account(r, hidden, since))
        print(f"{i}/{len(board)}", file=sys.stderr, end="\r")
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    out = HERE / "data" / "snapshots" / f"{today}.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(COLUMNS)
        w.writerows(rows)
    print(f"\nSaved {len(rows)} accounts to {out.relative_to(HERE.parents[1])}")


if __name__ == "__main__":
    main()
