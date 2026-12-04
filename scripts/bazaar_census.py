#!/usr/bin/env python3
"""Buyer-side discovery census: where does RAEN appear in the x402 Bazaar?

Machine buyers find x402 services through discovery indexes, not through our
docs. The CDP Bazaar index (api.cdp.coinbase.com/platform/v2/x402/discovery
/resources) is the largest public one. This script pages the WHOLE index and
reports every entry whose payTo is one of RAEN's wallets, plus every entry whose
resource URL matches a RAEN host substring, so we can see which paid endpoints
are discoverable and which are invisible.

Listing is passive: the Bazaar only refreshes an entry when a payment settles
through the CDP facilitator, and entries decay when nothing settles. Absence is
therefore an acquisition signal (no recent settles on that endpoint), not a
registration bug we can push our way out of.

Usage:
  python scripts/bazaar_census.py [--json out.json] [--limit 1000]

Exit code 0 always; it is a report, not a gate.
"""
import argparse
import json
import re
import sys
import time
import urllib.request

BASE = "https://api.cdp.coinbase.com/platform/v2/x402/discovery/resources"
UA = {"User-Agent": "Mozilla/5.0 (raen-bazaar-census)"}

# RAEN wallets: canonical payTo, retired payTo, internal payer (AgentCash).
PAYTO = {
    "0x9b8a27e03ceba490953cda8ab1291c0e13baf72f": "canonical",
    "0x7861db4efc14a1ed5dd8c96c528a3796560f1393": "retired",
    "0xfbc0eb7811d477e55261d956df39f0046e192240": "agentcash",
}
HOST_MARKERS = ("raen", "royal-ruby", "royalruby", "shipgate402", "contract-eye",
                "briefsnap", "nanobanana", "sentry-forge", "dispatch-x402",
                "vault-pro", "escrow-x402", "nft-alpha", "tradingagents", "dispute-forge")
FLY_SUFFIX = ".fly.dev"


def is_raen_host(url):
    m = re.match(r"https?://([^/]+)", url or "")
    if not m:
        return False
    host = m.group(1).lower()
    # Only our own Fly apps count: a third-party host that merely contains a
    # marker word (tradingagentstack.com, x402.baseguard402.xyz) is not RAEN.
    return host.endswith(FLY_SUFFIX) and any(k in host for k in HOST_MARKERS)


def fetch(offset, limit):
    url = f"{BASE}?limit={limit}&offset={offset}"
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", help="write the raw matching entries here")
    ap.add_argument("--limit", type=int, default=1000)
    ap.add_argument("--sleep", type=float, default=0.3)
    args = ap.parse_args()

    offset = 0
    total = None
    matches = []
    while True:
        d = fetch(offset, args.limit)
        total = d["pagination"]["total"]
        items = d.get("items", [])
        if not items:
            break
        for it in items:
            res = it.get("resource") or it.get("url") or ""
            reason = None
            wallets = []
            for a in it.get("accepts", []):
                p = (a.get("payTo") or "").lower()
                if p in PAYTO:
                    wallets.append(PAYTO[p])
                    reason = "payTo:" + PAYTO[p]
            if reason is None and is_raen_host(res):
                reason = "host"
            if reason:
                matches.append({
                    "reason": reason,
                    "wallets": sorted(set(wallets)),
                    "resource": res,
                    "amounts": [a.get("amount") for a in it.get("accepts", [])],
                    "description": (it.get("description") or "")[:160],
                })
        offset += len(items)
        if offset >= total:
            break
        time.sleep(args.sleep)

    paid = [m for m in matches if m["reason"] != "host"]
    print(f"scanned {offset} entries (index last reported {total})")
    print(f"RAEN matches: {len(matches)} ({len(paid)} with a RAEN payTo)")
    seen = set()
    for m in sorted(matches, key=lambda x: (x["reason"] == "host", x["resource"])):
        key = (m["resource"], tuple(m["amounts"]))
        if key in seen:
            continue
        seen.add(key)
        print(f"  [{m['reason']}] {m['resource']} amounts={m['amounts']}")
    if args.json:
        with open(args.json, "w") as fh:
            json.dump({"total": total, "matches": matches}, fh, indent=1)
        print(f"wrote {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
