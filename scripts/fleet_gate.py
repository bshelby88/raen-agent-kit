#!/usr/bin/env python3
"""Fleet-wide buyer-journey gate: run the buyer-critical checks from
buyer_journey.py against EVERY live RAEN paid endpoint in one pass.

A machine buyer judges an endpoint only by its live 402 challenge. This sweeps
the whole fleet (gateway tools + x402 walls) and reports one line per endpoint
plus an optional JSON report you can diff across runs.

Usage:
  python scripts/fleet_gate.py
  python scripts/fleet_gate.py --json-out buyers/gate-report.json

Exit 0 = every endpoint passes, 1 = at least one buyer-critical field failed.
Read-only: never signs or sends a payment. Add new endpoints to FLEET below
(pre-launch gate) so a new paid route cannot ship unverified.
"""
import argparse
import base64
import datetime
import json
import sys
import urllib.error
import urllib.request

CANONICAL_PAYTO = "0x9b8a27e03ceba490953cda8ab1291c0e13baf72f"
USDC_BASE = "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"
NETWORK = "eip155:8453"
UA = {"User-Agent": "Mozilla/5.0 (raen-buyer-journey)", "Content-Type": "application/json"}

GATEWAY = "https://raen-mcp-gateway.fly.dev/mcp"


def mcp_call(tool):
    return json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": tool, "arguments": {}}})


# Every live paid endpoint a machine buyer can reach today.
FLEET = [
    ("gateway:raen_law_lookup", GATEWAY, "POST", mcp_call("raen_law_lookup")),
    ("gateway:raen_ticker_analysis", GATEWAY, "POST", mcp_call("raen_ticker_analysis")),
    ("gateway:raen_dispute_letter", GATEWAY, "POST", mcp_call("raen_dispute_letter")),
    ("gateway:raen_image_generate", GATEWAY, "POST", mcp_call("raen_image_generate")),
    ("gateway:raen_contract_analysis", GATEWAY, "POST", mcp_call("raen_contract_analysis")),
    ("royal-ruby:/api/law-lookup", "https://royal-ruby-x402.fly.dev/api/law-lookup",
     "POST", json.dumps({"topic": "late fees"})),
    ("contract-eye:/api/analyze", "https://contract-eye-x402.fly.dev/api/analyze",
     "POST", json.dumps({"contract": "This Agreement is governed by the laws of Delaware."})),
    ("nanobanana:/api/generate-image", "https://nanobanana-x402.fly.dev/api/generate-image",
     "POST", json.dumps({"prompt": "a red cube"})),
    ("sentry-forge:/api/dispute-pack", "https://sentry-forge-x402.fly.dev/api/dispute-pack",
     "POST", json.dumps({"item": "late payment"})),
]


def probe(url, method, body):
    data = body.encode() if body else None
    req = urllib.request.Request(url, data=data, headers=UA, method=method)
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            return r.status, dict(r.headers), r.read().decode(errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode(errors="replace")


def decode_challenge(headers):
    raw = None
    for k, v in headers.items():
        if k.lower() == "payment-required":
            raw = v
            break
    if not raw:
        return None
    raw += "=" * (-len(raw) % 4)
    return json.loads(base64.b64decode(raw))


def gate(url, method="POST", body="{}"):
    """Run the buyer-critical checks against one live endpoint.

    Returns (checks, ok, info) where checks is [(name, passed, detail)].
    """
    status, headers, _text = probe(url, method, body)
    checks = []

    def check(name, ok, detail=""):
        checks.append((name, bool(ok), detail))

    check("http 402 challenge", status == 402, f"got {status}")
    try:
        ch = decode_challenge(headers)
    except Exception as e:  # malformed base64/json is itself a failure
        ch = None
        check("payment-required header decodes", False, str(e))
    else:
        check("payment-required header decodes", ch is not None,
              "" if ch else "header missing")
    if not ch:
        return checks, False, {}

    acc = (ch.get("accepts") or [{}])[0]
    payto = (acc.get("payTo") or "").lower()
    asset = (acc.get("asset") or "").lower()
    amount = acc.get("amount")
    extra = acc.get("extra") or {}

    check("x402Version", ch.get("x402Version") in (1, 2), str(ch.get("x402Version")))
    check("scheme exact", acc.get("scheme") == "exact", str(acc.get("scheme")))
    check("network base", acc.get("network") == NETWORK, str(acc.get("network")))
    check("asset = Base USDC", asset == USDC_BASE, asset[:12] or "missing")
    check("payTo canonical", payto == CANONICAL_PAYTO, payto[:12] or "missing")
    try:
        amt = int(str(amount)) if amount is not None else 0
    except ValueError:
        amt = 0
    check("amount integer > 0", amt > 0, str(amount))
    check("EIP-712 domain name", bool(extra.get("name")), str(extra.get("name")))
    check("EIP-712 domain version", bool(extra.get("version")), str(extra.get("version")))
    info = {"facilitator": extra.get("facilitator"), "amount": amt,
            "payTo": payto, "network": acc.get("network")}
    return checks, all(ok for _, ok, _ in checks), info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json-out")
    args = ap.parse_args()

    results = []
    bad = 0
    for name, url, method, body in FLEET:
        try:
            checks, ok, info = gate(url, method, body)
        except Exception as e:  # a network error is a gate failure, not a crash
            checks, ok, info = [("probe", False, str(e)[:120])], False, {}
        failed = [n for n, passed, _ in checks if not passed]
        price = (info.get("amount") or 0) / 1e6
        results.append({"endpoint": name, "url": url, "ok": ok,
                        "price_usdc": price, "payTo": info.get("payTo"),
                        "failed": failed})
        print(("PASS " if ok else "FAIL ") + name +
              ("" if ok else "  -> " + ", ".join(failed)) +
              (f"  ${price:g}" if ok else ""))
        bad += 0 if ok else 1

    print(f"\n{len(results) - bad}/{len(results)} endpoints pass the buyer-journey gate.")
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump({"generated_at": datetime.datetime.now(datetime.timezone.utc)
                       .isoformat().replace("+00:00", "Z"),
                       "endpoints": results}, f, indent=2)
        print("report:", args.json_out)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
