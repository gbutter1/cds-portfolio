# Leaderboard Audit

**Sector:** Finance / data audit
**Question answered:** Can the profit figures on a public leaderboard be
trusted, and where they can't, what pattern do the mismatches follow?

**Live case study:** https://gbutter1.github.io/cds-portfolio/apps/leaderboard-audit/

## Result

- The monthly ranking reported $121.5 million across 200 accounts. Their own
  daily histories supported $40.1 million. 104 of 200 did not reconcile.
- 60 bot-like accounts make up $56.3 million of the reported total and about
  $26,000 of the supported total. They traded about 9.4 million shares, each
  worth $1 at most, so the reported profit is not possible from those trades.
- The all-time ranking held up: 78 of the top 84 accounts matched both their
  own statement and the sum of every position (1.9 million records).

## Source data

Polymarket leaderboard (polymarket.com/leaderboard), Monthly view, all
categories, ranked by profit/loss, read through the public Data API v2.
`fetch.py` saves a new snapshot of the top 200 on the 1st of each month, and
the page compares the latest month with up to two before it. The first
snapshot was taken December 16, 2026. The all-time check was run once, the
same day. Names are the
public usernames on the leaderboard; two that looked like real names are shown
as wallet addresses. Names listed in `data/hide_names.csv` are always shown as wallet addresses.

| File | One row per | Columns |
|---|---|---|
| `data/snapshots/YYYY-MM-DD.csv` | account in the monthly top 200, one file per refresh | name, wallet, reported profit, profit in daily history, shares traded, what it mostly trades (from up to 500 recent trades), trades on its profile, whether any trades were found, whether it is in the bot-like group |
| `data/alltime_accounts.csv` | account in the all-time top 84 | reported profit, profit in the account's statement, sum of its positions, number of position records |

Daily history is the change over 29 to 32 days, using the closest match.
Rebates and rewards are excluded.

## Rules

- **Monthly:** reconciles when history is within 25% of the reported figure.
- **All-time:** reconciles when both sources are within 10%.
- Every account gets one result, which maps to Trust, Questionable or Don't trust.
  The verdict is about the number, not the person. The rules are in `classify()`.

## Run it

Standard library only, no database or API key needed:

```
python projects/leaderboard_audit/fetch.py   # save a new snapshot (about 10 minutes)
python projects/leaderboard_audit/build.py   # check the data and build the page
```

In GitHub Actions the fetch runs on the 1st of each month, or from the Run
workflow button with "Also save a new Polymarket leaderboard snapshot" ticked.
The new snapshot is committed only if every check passes.

It runs 14 checks, then writes `evidence/static/apps/leaderboard-audit/`.
If a check fails, nothing is written.

## Limits

All data comes straight from Polymarket's public API and has not been
validated by Creative Data Solutions. The checks compare Polymarket's own
figures with each other; they do not confirm those figures are accurate.
A mismatch is not proof of wrongdoing, and the cause was not confirmed.
"Bot-like" describes a trading pattern, not a label from Polymarket.
Independent review, not affiliated with Polymarket, not investment advice.
