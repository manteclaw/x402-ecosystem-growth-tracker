# x402 Ecosystem Growth Tracker

Daily snapshots of **total x402 payment activity across all sellers** on
Base, Solana, XRPL, Polygon, and Cardano — so growth is measured as the
difference between your own snapshots over time, not taken from any
dashboard's word for it.

This is ecosystem-level data (every merchant on the chain, in aggregate).
For your *own* service's earnings, you want a per-wallet settlement digest
instead — a different tool for a different question.

## Why

x402 dashboards show cumulative counters, and cumulative counters only go
up. The useful questions — how fast is each chain actually growing, is a
30-day slowdown a trend or a wobble, which chain's volume is real — need a
time series. This tracker builds one: one snapshot per UTC day, appended
to a local JSON history, with `--summary` reporting changes over your own
series (falling back to each source's native windows while the series is
short).

## What it measures, per chain

| Chain   | Source | Notes |
|---------|--------|-------|
| Base    | x402scan tRPC `public.stats.overall` (all-time) | Volume cross-checked against DefiLlama's x402 chain breakdown (stored as `alt_volume_usd`). |
| Solana  | x402scan tRPC, same as Base | Same cross-check. |
| XRPL    | XRPL AI Hub (xrpl-ai.org, t54 Labs) homepage counters | Covers the t54 facilitator only; 7d/30d volume windows are summed from its daily series. |
| Polygon | agenteconomy.to `data.json` (tx) + DefiLlama x402 (volume) | Tx scope is tracked-facilitator address activity and is dominated by a $0.01 single-payee loop — treat the tx count accordingly; the DefiLlama USD volume is the meaningful number. |
| Cardano | **none** | No public aggregate x402 payment source exists for Cardano (checked Dec 2026: not in x402scan, DefiLlama x402, or agenteconomy). Recorded as `null` — never estimated. See below. |

### The no-data rule

If a chain has no public aggregate source, the tracker records `null`
and says why. It never back-fills, interpolates, or substitutes a
registry size (e.g. endpoint counts) for payment volume. An honest gap
beats a plausible-looking number: a fabricated series is worse than no
series, because decisions get made on it.

## Install

Python 3.10+, standard library only. No dependencies, no API keys, no
accounts — every source is a public read.

```bash
git clone https://github.com/manteclaw/x402-ecosystem-growth-tracker
cd x402-ecosystem-growth-tracker
```

## Usage

```bash
# Take today's snapshot (one per UTC day; re-running replaces today's)
python3 x402-ecosystem-growth.py

# Print the growth summary over your snapshot series
python3 x402-ecosystem-growth.py --summary
```

History lives in `ecosystem-growth-history.json` next to the script
(gitignored — it's your data, not code). Override the location with the
`X402_GROWTH_HISTORY` environment variable.

Run it daily from cron for a hands-off series:

```cron
17 6 * * *  cd /path/to/x402-ecosystem-growth-tracker && python3 x402-ecosystem-growth.py >> tracker.log 2>&1
```

### Trying it out

`sample-history.json` contains two real snapshots (2026-12-13 and
2026-12-14, public ecosystem counters) so the summary works immediately:

```bash
cp sample-history.json ecosystem-growth-history.json
python3 x402-ecosystem-growth.py --summary
```

## Limits

- Sources are third-party and can change shape or go down; a failed
  fetch records that chain as nulls for the day and prints a warning —
  the snapshot still saves.
- x402scan's `total_amount` is atomic USDC (6 decimals); the tracker
  converts to USD. Other assets and non-USDC settlement are not counted
  by these sources.
- XRPL coverage is one facilitator's counters, not the whole ledger.
- Growth percentages on a young series are noisy; the summary labels
  source-native windows vs. your own series so the two are never
  confused.

## Tests

```bash
python3 -m unittest discover -s tests
```

The tests pin the summary math and the no-data rule against the bundled
sample history (no network needed).

## License

MIT — see `LICENSE`.
