#!/usr/bin/env bash
# RAEN x402 round-trip: discover -> get a 402 -> decode the challenge.
# No payment is made; this shows exactly what a paying client must sign.
set -euo pipefail
GATEWAY="https://raen-mcp-gateway.fly.dev/mcp"

echo "== 1. tools/list (free) =="
curl -sX POST "$GATEWAY" -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}' \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); [print(" -", t["name"], "|", (t.get("description") or "")[:80]) for t in d["result"]["tools"]]'

echo
echo "== 2. tools/call without payment (expect HTTP 402) =="
HDR=$(mktemp)
curl -si -X POST "$GATEWAY" -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"raen_law_lookup","arguments":{"topic":"debt collection calls at work"}}}' \
  > "$HDR"
sed -n '1p' "$HDR"

echo
echo "== 3. decode the payment-required challenge =="
grep -i '^payment-required:' "$HDR" | cut -d' ' -f2 | base64 -d \
  | python3 -c 'import json,sys; a=json.load(sys.stdin)["accepts"][0]; print(json.dumps({k:a[k] for k in ("scheme","network","amount","asset","payTo","extra")}, indent=2)); print("\n=> pay", int(a["amount"])/1e6, "USDC to", a["payTo"], "on", a["network"])'
rm -f "$HDR"

echo
echo "Next: sign EIP-3009 transferWithAuthorization for that amount and repeat the"
echo "same POST with the base64 JSON payload in the PAYMENT-SIGNATURE header."
