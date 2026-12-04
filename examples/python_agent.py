#!/usr/bin/env python3
"""Minimal RAEN x402 buyer in pure stdlib + eth-account (only for signing).

Flow: tools/list -> tools/call -> decode 402 -> sign EIP-3009 -> retry with
PAYMENT-SIGNATURE -> print the tool result.

Install signing deps:  pip install eth-account
Run:                   RAEN_PRIVATE_KEY=0x... python examples/python_agent.py
Without a key it stops after decoding the challenge (safe dry run).
"""
import base64
import json
import os
import urllib.error
import urllib.request

GATEWAY = "https://raen-mcp-gateway.fly.dev/mcp"
HEADERS = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
TOOL = "raen_law_lookup"
ARGS = {"topic": "debt collection calls at work"}


def post(payload, extra_headers=None):
    headers = dict(HEADERS, **(extra_headers or {}))
    req = urllib.request.Request(GATEWAY, data=json.dumps(payload).encode(), headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, dict(r.headers), r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode("utf-8", "replace")


def rpc(method, params, rid=1):
    return {"jsonrpc": "2.0", "id": rid, "method": method, "params": params}


def decode_challenge(headers):
    raw = headers.get("payment-required") or headers.get("Payment-Required")
    if not raw:
        raise SystemExit("no payment-required header in the 402 response")
    return json.loads(base64.b64decode(raw))["accepts"][0]


def sign_transfer(accept, private_key):
    """Sign an EIP-3009 transferWithAuthorization for the accepted terms."""
    from eth_account import Account
    from eth_account.messages import encode_typed_data

    acct = Account.from_key(private_key)
    now = int(__import__("time").time())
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


def main():
    status, _, body = post(rpc("tools/list", {}))
    tools = [t["name"] for t in json.loads(body)["result"]["tools"]]
    print("tools:", ", ".join(tools))

    call = rpc("tools/call", {"name": TOOL, "arguments": ARGS}, 2)
    status, headers, body = post(call)
    print("first call ->", status)
    if status != 402:
        print(body)
        return

    accept = decode_challenge(headers)
    print(f"challenge: {int(accept['amount']) / 1e6} USDC on {accept['network']} to {accept['payTo']}")

    key = os.environ.get("RAEN_PRIVATE_KEY")
    if not key:
        print("dry run: set RAEN_PRIVATE_KEY to sign and pay")
        return

    payment = sign_transfer(accept, key)
    status, headers, body = post(call, {"PAYMENT-SIGNATURE": payment})
    print("paid call ->", status)
    print(json.dumps(json.loads(body), indent=2)[:2000])


if __name__ == "__main__":
    main()
