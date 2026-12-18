#!/usr/bin/env python3
"""CLI wrapper for RAEN x402 paid MCP gateway tools.

Buyer tool: takes a gateway tool name on the command line, calls it through
the x402 payment flow, handles the 402 challenge (sign EIP-3009, retry with
PAYMENT-SIGNATURE), parses the MCP result, and prints a human-readable summary
plus raw JSON with --json.

Usage:
    python buyers/gateway_tool_wrapper.py raen_law_lookup --args '{"topic":"debt collection calls at work"}'
    python buyers/gateway_tool_wrapper.py raen_contract_analysis --args '{"text":"...","focus":["indemnity"]}' --json
    python buyers/gateway_tool_wrapper.py raen_ticker_analysis --args '{"ticker":"AAPL"}'

Env:
    RAEN_PRIVATE_KEY   EVM private key (0x...) for signing USDC transfer on Base
    RPC_URL            Optional RPC URL for the Base network (eip155:8453)

Install signing deps:
    pip install eth-account
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request

GATEWAY = "https://raen-mcp-gateway.fly.dev/mcp"
SETTLEMENT_CLAIMS = "https://settlement-collector.fly.dev/storefront/claims"
HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
}
TOOLS = {
    "raen_law_lookup": {"price_usdc": 0.005, "args": {"topic": "string"}},
    "raen_ticker_analysis": {"price_usdc": 0.001, "args": {"ticker": "string", "date": "string (optional)"}},
    "raen_dispute_letter": {"price_usdc": 0.01, "args": {"creditor": "string", "reason": "string"}},
    "raen_image_generate": {"price_usdc": 0.01, "args": {"prompt": "string", "aspectRatio": "string (optional)"}},
    "raen_contract_analysis": {"price_usdc": 0.005, "args": {"text": "string", "focus": "string[] (optional)"}},
}


def post(payload, extra_headers=None, timeout=45):
    headers = dict(HEADERS, **(extra_headers or {}))
    req = urllib.request.Request(GATEWAY, data=json.dumps(payload).encode(), headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode("utf-8", "replace")


def rpc(method, params, rid=1):
    return {"jsonrpc": "2.0", "id": rid, "method": method, "params": params}


def decode_challenge(headers):
    raw = headers.get("payment-required") or headers.get("Payment-Required")
    if not raw:
        raise SystemExit("no payment-required header in the 402 response")
    raw += "=" * (-len(raw) % 4)
    return json.loads(base64.b64decode(raw))["accepts"][0]


def sign_transfer(accept, private_key):
    """Sign an EIP-3009 transferWithAuthorization for the accepted terms."""
    from eth_account import Account
    from eth_account.messages import encode_typed_data

    acct = Account.from_key(private_key)
    now = int(time.time())
    domain = {
        "name": accept["extra"]["name"],
        "version": accept["extra"]["version"],
        "chainId": int(accept["network"].split(":")[1]),
        "verifyingContract": accept["asset"],
    }
    message = {
        "from": acct.address,
        "to": accept["payTo"],
        "value": int(accept["amount"]),
        "validAfter": now - 600,
        "validBefore": now + int(accept.get("maxTimeoutSeconds", 300)),
        "nonce": "0x" + os.urandom(32).hex(),
    }
    types = {
        "TransferWithAuthorization": [
            {"name": "from", "type": "address"},
            {"name": "to", "type": "address"},
            {"name": "value", "type": "uint256"},
            {"name": "validAfter", "type": "uint256"},
            {"name": "validBefore", "type": "uint256"},
            {"name": "nonce", "type": "bytes32"},
        ]
    }
    signed = acct.sign_message(encode_typed_data(domain, types, message))
    payload = {
        "x402Version": 2,
        "scheme": accept["scheme"],
        "network": accept["network"],
        "payload": {
            "signature": signed.signature.to_0x_hex(),
            "authorization": {
                "from": message["from"],
                "to": message["to"],
                "value": str(message["value"]),
                "validAfter": str(message["validAfter"]),
                "validBefore": str(message["validBefore"]),
                "nonce": message["nonce"],
            },
        },
    }
    return base64.b64encode(json.dumps(payload).encode()).decode()


def summary(tool, args, result):
    """Human-readable one-line summary of the tool result."""
    if not result:
        return f"{tool}: no result returned"
    if isinstance(result, dict):
        # Common first-field summary
        for key in ("result", "output", "summary", "text", "message", "answer", "content"):
            if key in result and result[key]:
                val = result[key]
                if isinstance(val, (str, int, float)):
                    return f"{tool}: {val}"
                return f"{tool}: {json.dumps(val)[:120]}"
        return f"{tool}: {json.dumps(result)[:120]}"
    return f"{tool}: {result}"


def main():
    ap = argparse.ArgumentParser(description="Call a RAEN x402 MCP tool with payment")
    ap.add_argument("tool", choices=sorted(TOOLS), help="Gateway tool name")
    ap.add_argument("--args", default="{}", help='JSON object of tool arguments, e.g. \'{"topic":"..."}\'')
    ap.add_argument("--json", action="store_true", help="Print raw JSON response instead of summary")
    ap.add_argument("--list-tools", action="store_true", help="List available gateway tools and prices")
    args = ap.parse_args()

    if args.list_tools:
        print("Available RAEN gateway tools:")
        for name, meta in sorted(TOOLS.items()):
            print(f"  {name}  ~${meta['price_usdc']:.3f} USDC  args: {meta['args']}")
        return 0

    # Parse tool arguments
    try:
        tool_args = json.loads(args.args)
    except json.JSONDecodeError as e:
        print(f"error: --args must be valid JSON: {e}", file=sys.stderr)
        return 1

    private_key = os.environ.get("RAEN_PRIVATE_KEY")
    rpc_url = os.environ.get("RPC_URL")

    # Step 1: discover tools (free)
    status, _, body = post(rpc("tools/list", {}))
    if status != 200:
        print(f"error: tools/list returned {status}: {body[:200]}", file=sys.stderr)
        return 1
    tools_list = [t["name"] for t in json.loads(body)["result"]["tools"]]
    if args.tool not in tools_list:
        print(f"error: tool '{args.tool}' not found on gateway. Available: {', '.join(tools_list)}", file=sys.stderr)
        return 1

    # Step 2: call the tool (expects 402 on first attempt)
    call = rpc("tools/call", {"name": args.tool, "arguments": tool_args}, 2)
    status, headers, body = post(call)
    print(f"first call -> HTTP {status}")

    if status == 200:
        # Already paid / first call free
        result = json.loads(body)
        print(summary(args.tool, tool_args, result))
        if args.json:
            print(json.dumps(result, indent=2))
        return 0

    if status != 402:
        # Non-200 tool error (not a payment challenge)
        print(f"error: tool call failed HTTP {status}: {body[:500]}", file=sys.stderr)
        return 1

    # Step 3: decode the 402 challenge
    accept = decode_challenge(headers)
    amount_usdc = int(accept["amount"]) / 1e6
    print(f"challenge: {amount_usdc:.6f} USDC on {accept['network']} to {accept['payTo']}")

    if not private_key:
        print("error: RAEN_PRIVATE_KEY not set — cannot sign and pay", file=sys.stderr)
        print("dry run: set RAEN_PRIVATE_KEY=0x... to complete the payment", file=sys.stderr)
        return 1

    # Step 4: sign EIP-3009 and retry with PAYMENT-SIGNATURE
    payment = sign_transfer(accept, private_key)
    status, headers, body = post(call, {"PAYMENT-SIGNATURE": payment})
    print(f"paid call -> HTTP {status}")

    if status == 200:
        result = json.loads(body)
        print(summary(args.tool, tool_args, result))
        if args.json:
            print(json.dumps(result, indent=2))
        # Check for payment-response header (settlement confirmation)
        presp = headers.get("payment-response") or headers.get("Payment-Response")
        if presp:
            print(f"payment-response: {presp[:200]}")
        return 0

    if status == 402:
        print("error: payment rejected — challenge still required", file=sys.stderr)
        return 1

    # Settle landed but no tool result — point user at settlement claims
    print(f"warning: settled but no tool result (HTTP {status})", file=sys.stderr)
    print(f"  If you have a tx hash, check: {SETTLEMENT_CLAIMS}?tx=<tx>", file=sys.stderr)
    print(f"  Claim code: RAEN-<sha256(tx)[:10]> (uppercase)", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
