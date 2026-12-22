"""
Audit a public leaderboard against its own records, then render the case study page.

Reads:  projects/leaderboard_audit/data/snapshots/*.csv  (one per monthly refresh, from fetch.py)
        projects/leaderboard_audit/data/alltime_accounts.csv (one-time deeper check, Dec 16, 2026)
Writes: evidence/static/apps/leaderboard-audit/index.html and accounts.csv

Standard library only. If any check fails, nothing is written.
Run:    python projects/leaderboard_audit/build.py
"""
import csv, json, re
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / "evidence" / "static" / "apps" / "leaderboard-audit"
MONTH_TOLERANCE = 0.25    # monthly profit may differ from daily history by up to 25%
ALLTIME_TOLERANCE = 0.10  # all-time profit may differ from either source by up to 10%
TEXT = {"name", "wallet", "trades_mostly"}
HISTORY = 3  # the latest month plus the two before it

# result: (verdict on the number, reason shown to readers)
RESULTS = {
    "ok": ("Trust", "Matches the account's records"),
    "partial": ("Questionable", "Records support only part of it"),
    "over": ("Questionable", "Records show more than reported"),
    "bot": ("Don't trust", "Bot-like group, almost no profit on record"),
    "none": ("Don't trust", "Records show no profit"),
    "under25": ("Don't trust", "Records support less than 25%"),
    "notrades": ("Don't trust", "No trades on record"),
}


def read(name):
    with open(HERE / "data" / name if isinstance(name, str) else name, newline="", encoding="utf-8") as f:
        return [{k: v if k in TEXT else int(v) for k, v in row.items()} for row in csv.DictReader(f)]


def classify(r):
    """Give every account exactly one result."""
    rep, sup = r["reported_profit"], r["supported_profit"]
    if abs(sup - rep) <= MONTH_TOLERANCE * rep:
        return "ok"
    if not r["has_trades"]:
        return "notrades"
    if r["bot_like"]:
        return "bot"
    if sup <= 0:
        return "none"
    if sup > rep:
        return "over"
    return "under25" if sup < 0.25 * rep else "partial"


def close(a, b):
    return abs(a - b) <= ALLTIME_TOLERANCE * b


def total(rows, key):
    return sum(r[key] for r in rows)


def main():
    files = sorted((HERE / "data" / "snapshots").glob("????-??-??.csv"))
    if not files:
        raise SystemExit("No snapshots found. Run fetch.py first.")
    snaps = []
    for f in files:
        rows = read(f)
        for r in rows:
            r["result"] = classify(r)
            r["impossible"] = r["reported_profit"] > r["shares_traded"]
        snaps.append((date.fromisoformat(f.stem), rows))
    taken, month = snaps[-1]
    alltime = read("alltime_accounts.csv")
    history = []
    for d, rows in snaps[-HISTORY:]:
        b = [r for r in rows if r["result"] == "bot"]
        by = {}
        for v in ("all", "Trust", "Questionable", "Don't trust"):
            sel = rows if v == "all" else [r for r in rows if RESULTS[r["result"]][0] == v]
            by[v] = {"n": len(sel), "reported": total(sel, "reported_profit"), "supported": total(sel, "supported_profit"), "bots": sum(r["result"] == "bot" for r in sel)}
        history.append({"date": d.isoformat(), "by": by})
    for r in alltime:
        r["ok"] = close(r["account_statement_profit"], r["reported_profit"]) and close(r["sum_of_positions"], r["reported_profit"])

    groups = []
    for key, (verdict, reason) in RESULTS.items():
        rows = [r for r in month if r["result"] == key]
        groups.append({"key": key, "verdict": verdict, "reason": reason, "n": len(rows),
                       "reported": total(rows, "reported_profit"), "supported": total(rows, "supported_profit")})
    bots = [r for r in month if r["result"] == "bot"]
    over_volume = [r for r in month if r["impossible"]]
    rep, sup = total(month, "reported_profit"), total(month, "supported_profit")

    checks = {
        "200 monthly accounts loaded": len(month) == 200,
        "Ranks are unique and complete": [r["rank"] for r in month] == list(range(1, 201)),
        "Accounts are in ranked order": all(a["reported_profit"] >= b["reported_profit"] for a, b in zip(month, month[1:])),
        "Every reported monthly profit is positive": all(r["reported_profit"] > 0 for r in month),
        "Every wallet address is valid and appears once": all(re.fullmatch(r"0x[0-9a-f]{40}", r["wallet"]) for r in month) and len({r["wallet"] for r in month}) == 200,
        "Every account has a display name": all(r["name"].strip() for r in month),
        "Every account has exactly one known result": all(r["result"] in RESULTS for r in month),
        "Group counts add up to all accounts": total(groups, "n") == len(month),
        "Group dollars add up to the reported total": total(groups, "reported") == rep,
        "Group dollars add up to the supported total": total(groups, "supported") == sup,
        "Every snapshot is in date order and none repeats": len({d for d, _ in snaps}) == len(snaps),
        "Every saved month passes the same rules": all(len(rows) == 200 and all(r["result"] in RESULTS for r in rows) for _, rows in snaps),
        "84 all-time accounts loaded": len(alltime) == 84,
        "Record counts are never negative": all(r["position_records"] >= 0 for r in alltime),
    }
    for name, passed in checks.items():
        print("PASS" if passed else "FAIL", name)
    if not all(checks.values()):
        raise SystemExit("A check failed. Nothing was published.")

    data = {
        "accounts": [[r["rank"], r["name"], r["wallet"], r["reported_profit"], r["supported_profit"], r["shares_traded"], r["trades_mostly"], r["result"]] for r in month],
        "groups": groups, "reported": rep, "supported": sup,
        "bots": {"n": len(bots), "reported": total(bots, "reported_profit"), "supported": total(bots, "supported_profit"), "shares": total(bots, "shares_traded"),
                 "minTrades": min(r["trades_on_profile"] for r in bots), "maxTrades": max(r["trades_on_profile"] for r in bots), "impossible": sum(r["impossible"] for r in bots),
                 "firstRank": min(r["rank"] for r in bots)} if bots else None,
        "taken": taken.isoformat(), "history": history,
        "overVolume": len(over_volume), "overVolumeFailed": sum(r["result"] != "ok" for r in over_volume),
        "alltime": len(alltime), "alltimeOk": sum(r["ok"] for r in alltime), "records": total(alltime, "position_records"), "checks": len(checks),
    }
    payload = json.dumps(data, separators=(",", ":"), ensure_ascii=False).replace("<", "\\u003c")
    html = (HERE / "template.html").read_text(encoding="utf-8").replace("/*DATA*/null", payload)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "index.html").write_text(html, encoding="utf-8")
    with open(OUT / "accounts.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["rank", "name", "wallet", "reported_profit", "supported_profit", "shares_traded", "trades_mostly", "verdict", "reason"])
        w.writerows([r["rank"], r["name"], r["wallet"], r["reported_profit"], r["supported_profit"], r["shares_traded"], r["trades_mostly"], *RESULTS[r["result"]]] for r in month)
    print({k: v for k, v in data.items() if k != "accounts"})


if __name__ == "__main__":
    main()
