#!/usr/bin/env python3
"""x402 ecosystem growth tracker — per-chain payment totals for the chains
it covers (Base, Solana, XRPL, Cardano, Polygon), across ALL sellers on
each chain (not any one operator's own sales).

Snapshots cumulative all-time counters from public sources so growth is the
difference between our own daily snapshots:

  Base    : x402scan tRPC public.stats.overall (timeframe=0 = all-time)
            https://www.x402scan.com/api/trpc/public.stats.overall
            total_amount is atomic USDC (6dp) -> USD = /1e6.
            Cross-check volume: DefiLlama chainBreakdown (alt_volume_usd).
  Solana  : x402scan tRPC, same as Base.
  Polygon : tx from agenteconomy.to/data.json (x402.chains cumulative tx,
            tracked-facilitator address-activity scope — dominated by a
            $0.01 single-payee loop); volume from DefiLlama
            api.llama.fi/summary/dexs/x402 chainBreakdown totalAllTime.
  XRPL    : XRPL AI Hub (xrpl-ai.org, t54 Labs) homepage embedded
            initialData: totalTransactions + settledValue.current (USD).
            sellers = totalMerchants (registered merchants).
            7d/30d volume windows summed from its settledDays daily series.
  Cardano : NO public aggregate x402 payment source found (Dec 2026) —
            recorded as nulls. x402dash counts 210 registered endpoints
            (registry size, not payments) so it is not used as a payment
            source.

Usage:
  python3 x402-ecosystem-growth.py            # fetch + append snapshot
  python3 x402-ecosystem-growth.py --summary  # print growth summary

History: ecosystem-growth-history.json next to this script (override with
the X402_GROWTH_HISTORY environment variable). One snapshot per UTC day;
re-running the same day replaces that day's entry. Stdlib only.
"""

import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

HISTORY_PATH = Path(os.environ.get(
    "X402_GROWTH_HISTORY",
    Path(__file__).resolve().parent / "ecosystem-growth-history.json"))
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
CHAINS = ["base", "solana", "xrpl", "cardano", "polygon"]


def fetch(url, timeout=60, retries=3):
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (attempt + 1))
    raise last


def fetch_llama(url, timeout=60):
    """DefiLlama's api.llama.fi truncates responses to Python-urllib
    clients from some networks (observed Dec 2026: IncompleteRead at
    varying offsets, while curl succeeds). Try urllib first, then fall
    back to the system curl binary if present."""
    try:
        return fetch(url, timeout=timeout, retries=2)
    except Exception:  # noqa: BLE001
        out = subprocess.run(
            ["curl", "-s", "-m", str(timeout), "-A", UA, url],
            capture_output=True, text=True, check=True)
        return out.stdout


# ---------------------------------------------------------------- sources

def x402scan_overall(chain, timeframe):
    """x402scan tRPC public.stats.overall. timeframe 0 = all-time,
    otherwise days lookback (1/7/30). Returns dict or None."""
    inp = urllib.parse.quote(json.dumps(
        {"0": {"json": {"timeframe": timeframe, "chain": chain}}}))
    url = ("https://www.x402scan.com/api/trpc/public.stats.overall"
           f"?batch=1&input={inp}")
    data = json.loads(fetch(url, timeout=45))
    j = data[0]["result"]["data"]["json"]
    return {
        "tx": j["total_transactions"],
        "volume_usd": round(j["total_amount"] / 1e6, 2),
        "buyers": j["unique_buyers"],
        "sellers": j["unique_sellers"],
    }


def defillama_chains():
    """DefiLlama x402 per-chain USD volume: {chain: {totalAllTime,
    total30d, total7d, total24h}} or {} on failure."""
    d = json.loads(fetch_llama("https://api.llama.fi/summary/dexs/x402",
                               timeout=45))
    out = {}
    for name, v in (d.get("chainBreakdown") or {}).items():
        out[name.lower()] = {
            "totalAllTime": v.get("totalAllTime"),
            "total30d": v.get("total30d"),
            "total7d": v.get("total7d"),
            "total24h": v.get("total24h"),
        }
    return out


def agenteconomy_chains():
    """agenteconomy.to cumulative tx per chain: {chain_lower: txs}."""
    d = json.loads(fetch("https://agenteconomy.to/data.json", timeout=45))
    return {c["name"].lower(): c["txs"] for c in d["x402"]["chains"]}


def xrpl_hub():
    """Parse XRPL AI Hub homepage embedded initialData."""
    html = fetch("https://xrpl-ai.org/", timeout=45)
    u = html.replace('\\"', '"')
    tx = re.search(r'"totalTransactions":(\d+)', u)
    merchants = re.search(r'"totalMerchants":(\d+)', u)
    settled = re.search(r'"settledValue":\{"current":([\d.]+)', u)
    if not (tx and settled):
        return None
    out = {
        "tx": int(tx.group(1)),
        "volume_usd": round(float(settled.group(1)), 2),
        "buyers": None,
        "sellers": int(merchants.group(1)) if merchants else None,
    }
    # daily USD series -> source-native 7d / 30d volume windows
    days = {}
    for day, usd in re.findall(r'\{"day":"(\d{4}-\d{2}-\d{2})","usd":([\d.]+)\}', u):
        days[day] = float(usd)  # dedupe repeated RSC copies
    if days:
        ordered = sorted(days)
        def window_sum(n):
            return round(sum(days[d] for d in ordered[-n:]), 2)
        out["windows"] = {
            "7d": {"tx": None, "volume_usd": window_sum(7)},
            "30d": {"tx": None, "volume_usd": window_sum(30)},
        }
    return out


# ---------------------------------------------------------------- snapshot

def blank(source, note=None):
    b = {"tx": None, "volume_usd": None, "buyers": None, "sellers": None,
         "window": "all-time (cumulative)", "source": source}
    if note:
        b["note"] = note
    return b


def build_snapshot():
    chains = {}
    errors = []

    # --- Base + Solana: x402scan cumulative + source-native windows
    llama = {}
    try:
        llama = defillama_chains()
    except Exception as e:  # noqa: BLE001
        errors.append(f"defillama: {e}")
    for chain in ("base", "solana"):
        try:
            snap = x402scan_overall(chain, 0)
            snap["window"] = "all-time (cumulative)"
            snap["source"] = "x402scan tRPC public.stats.overall (timeframe=0)"
            wins = {}
            for tf, label in ((1, "1d"), (7, "7d"), (30, "30d")):
                try:
                    w = x402scan_overall(chain, tf)
                    wins[label] = {"tx": w["tx"], "volume_usd": w["volume_usd"]}
                except Exception as e:  # noqa: BLE001
                    errors.append(f"x402scan {chain} tf={tf}: {e}")
            if wins:
                snap["windows"] = wins
            if chain in llama and llama[chain]["totalAllTime"] is not None:
                snap["alt_volume_usd"] = round(llama[chain]["totalAllTime"], 2)
                snap["alt_volume_source"] = "DefiLlama x402 chainBreakdown"
            chains[chain] = snap
        except Exception as e:  # noqa: BLE001
            errors.append(f"x402scan {chain}: {e}")
            chains[chain] = blank("x402scan tRPC (fetch failed)")

    # --- Polygon: tx agenteconomy + volume DefiLlama
    poly = blank("agenteconomy.to data.json (tx) + DefiLlama x402 (volume)")
    try:
        ae = agenteconomy_chains()
        if "polygon" in ae:
            poly["tx"] = ae["polygon"]
            poly["note"] = ("tx scope: tracked-facilitator address activity; "
                            "dominated by a $0.01 single-payee loop")
    except Exception as e:  # noqa: BLE001
        errors.append(f"agenteconomy: {e}")
    if "polygon" in llama and llama["polygon"]["totalAllTime"] is not None:
        p = llama["polygon"]
        poly["volume_usd"] = round(p["totalAllTime"], 2)
        poly["windows"] = {
            "1d": {"tx": None, "volume_usd": round(p["total24h"], 2)},
            "7d": {"tx": None, "volume_usd": round(p["total7d"], 2)},
            "30d": {"tx": None, "volume_usd": round(p["total30d"], 2)},
        }
    chains["polygon"] = poly

    # --- XRPL: XRPL AI Hub homepage counters
    try:
        x = xrpl_hub()
        if x:
            wins = x.pop("windows", None)
            snap = blank("XRPL AI Hub (xrpl-ai.org, t54 Labs) homepage counters")
            snap.update(x)
            if wins:
                snap["windows"] = wins
            chains["xrpl"] = snap
        else:
            chains["xrpl"] = blank("XRPL AI Hub (parse failed)")
    except Exception as e:  # noqa: BLE001
        errors.append(f"xrpl hub: {e}")
        chains["xrpl"] = blank("XRPL AI Hub (fetch failed)")

    # --- Cardano: no public aggregate payment source exists
    chains["cardano"] = blank(
        "none",
        "No public aggregate x402 payment source for Cardano as of "
        "2026-12 (not covered by x402scan, DefiLlama x402, or "
        "agenteconomy). Recorded null — do not estimate.")

    return {c: chains[c] for c in CHAINS}, errors


def load_history():
    if HISTORY_PATH.exists():
        return json.loads(HISTORY_PATH.read_text())
    return {"snapshots": []}


def save_snapshot():
    now = datetime.now(timezone.utc)
    chains, errors = build_snapshot()
    snap = {"ts": now.isoformat(), "date": now.strftime("%Y-%m-%d"),
            "chains": chains}
    hist = load_history()
    hist["snapshots"] = [s for s in hist["snapshots"]
                          if s["date"] != snap["date"]]
    hist["snapshots"].append(snap)
    hist["snapshots"].sort(key=lambda s: s["date"])
    HISTORY_PATH.write_text(json.dumps(hist, indent=2))
    for c in CHAINS:
        s = chains[c]
        print(f"{c:8s} tx={fmt_num(s['tx'])}  vol=${fmt_num(s['volume_usd'])}"
              f"  buyers={fmt_num(s['buyers'])}  sellers={fmt_num(s['sellers'])}"
              f"  [{s['source'][:60]}]")
    for e in errors:
        print(f"WARN: {e}", file=sys.stderr)
    print(f"snapshot saved: {snap['date']} ({HISTORY_PATH})")


# ---------------------------------------------------------------- summary

def fmt_num(v):
    if v is None:
        return "n/a"
    if isinstance(v, float):
        return f"{v:,.2f}"
    return f"{v:,}"


def fmt_change(latest, prior):
    if latest is None or prior is None:
        return "n/a"
    d = latest - prior
    pct = (d / prior * 100) if prior else 0.0
    sign = "+" if d >= 0 else ""
    if isinstance(d, float) or isinstance(latest, float):
        return f"{sign}{d:,.2f} ({sign}{pct:.1f}%)"
    return f"{sign}{d:,} ({sign}{pct:.1f}%)"


def print_summary():
    hist = load_history()
    snaps = hist["snapshots"]
    if not snaps:
        print("No snapshots yet — run without --summary first.")
        return
    latest = snaps[-1]
    latest_date = datetime.strptime(latest["date"], "%Y-%m-%d").date()
    print(f"x402 ecosystem growth — latest snapshot {latest['date']} "
          f"({len(snaps)} snapshot(s) in series)")
    for chain in CHAINS:
        cur = latest["chains"].get(chain) or {}
        print(f"\n== {chain} ==")
        print(f"  cumulative: tx={fmt_num(cur.get('tx'))}  "
              f"volume=${fmt_num(cur.get('volume_usd'))}  "
              f"buyers={fmt_num(cur.get('buyers'))}  "
              f"sellers={fmt_num(cur.get('sellers'))}")
        print(f"  source: {cur.get('source')}")
        if cur.get("note"):
            print(f"  note: {cur['note']}")
        for days in (1, 7, 30):
            target = latest_date - timedelta(days=days)
            prior = None
            for s in snaps[:-1]:
                d = datetime.strptime(s["date"], "%Y-%m-%d").date()
                if d <= target and (latest_date - d).days <= days + 2:
                    if prior is None or d > datetime.strptime(
                            prior["date"], "%Y-%m-%d").date():
                        prior = s
            label = f"{days}d"
            if prior is not None:
                p = prior["chains"].get(chain) or {}
                print(f"  {label} change (own series, vs {prior['date']}): "
                      f"tx {fmt_change(cur.get('tx'), p.get('tx'))} | "
                      f"volume {fmt_change(cur.get('volume_usd'), p.get('volume_usd'))}")
            else:
                w = (cur.get("windows") or {}).get(label)
                if w and (w.get("tx") is not None or w.get("volume_usd") is not None):
                    print(f"  {label} (source-native window, not own series): "
                          f"tx={fmt_num(w.get('tx'))}  "
                          f"volume=${fmt_num(w.get('volume_usd'))}")
                else:
                    print(f"  {label}: n/a (series too short, no source-native window)")


if __name__ == "__main__":
    if "--summary" in sys.argv:
        print_summary()
    else:
        save_snapshot()
