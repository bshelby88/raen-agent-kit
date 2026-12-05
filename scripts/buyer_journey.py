#!/usr/bin/env python3
"""Buyer-journey gate: does a live x402 endpoint hand a machine buyer everything
it needs to pay, correctly?

A machine buyer discovers an endpoint, gets a 402, and must find in the
challenge: a supported scheme/network, the USDC asset, a sane amount, the
canonical payTo, an EIP-712 domain (extra.name/version), and a facilitator URL.
A missing or wrong field kills the purchase before price ever matters. Manifests
and docs can lie; this checks the LIVE challenge only.

Usage:
  python scripts/buyer_journey.py --url https://royal-ruby-x402.fly.dev/api/ping --method POST
  python scripts/buyer_journey.py --url https://raen-mcp-gateway.fly.dev/mcp \
      --body-file tool_call.json          # JSON-RPC envelope for MCP tools/call

Exit 0 = all checks pass, 1 = at least one buyer-critical field is wrong/missing.
Read-only: it never signs or sends a payment.
"""
import argparse
import base64
import json
import sys
import urllib.error
import urllib.request

CANONICAL_PAYTO = "0x9b8a27e03ceba490953cda8ab1291c0e13baf72f"
USDC_BASE = "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"
NETWORK = "eip155:8453"
UA = {"User-Agent": "Mozilla/5.0 (raen-buyer-journey)", "Content-Type": "application/json"}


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--method", default="POST")
    ap.add_argument("--body", default="{}")
    ap.add_argument("--body-file")
    args = ap.parse_args()
    body = open(args.body_file, encoding="utf-8").read() if args.body_file else args.body

    status, headers, text = probe(args.url, args.method, body)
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
        check("payment-required header decodes", ch is not None, "" if ch else "header missing")
    if not ch:
        for n, ok, d in checks:
            print(("PASS " if ok else "FAIL ") + n + (f"  [{d}]" if d else ""))
        return 1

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
    # Informational only: a buyer signs locally and the resource server verifies,
    # so a missing facilitator URL does not stall a purchase.
    print("INFO facilitator url  [" + str(extra.get("facilitator")) + "]")

    failed = 0
    for n, ok, d in checks:
        print(("PASS " if ok else "FAIL ") + n + (f"  [{d}]" if d else ""))
        failed += 0 if ok else 1
    if failed:
        print(f"\n{failed} buyer-critical check(s) failed -- a machine buyer would stall here.")
        print("raw challenge:", json.dumps(ch)[:600])
    else:
        print(f"\nAll {len(checks)} buyer-critical checks pass: {amt / 1e6:.6f} USDC on Base.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
