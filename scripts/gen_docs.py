#!/usr/bin/env python3
"""Regenerate the tool table in docs/QUICKSTART.md from the LIVE gateway.

Reads tools/list (free) and, for each tool, a tools/call probe to read the live
402 challenge amount, so the docs can never drift from what the gateway charges.

Usage:  python scripts/gen_docs.py [--write]
Without --write it prints the table; with --write it replaces the table block
between the '| Tool | Price | Input |' header and the next blank line in
docs/QUICKSTART.md.
"""
import base64
import json
import os
import sys
import urllib.error
import urllib.request

GATEWAY = "https://raen-mcp-gateway.fly.dev/mcp"
UA = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}


def post(payload):
    req = urllib.request.Request(GATEWAY, data=json.dumps(payload).encode(), headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return r.status, dict(r.headers), r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode("utf-8", "replace")


def envelope(method, params, rid=1):
    return {"jsonrpc": "2.0", "id": rid, "method": method, "params": params}


def live_amount(tool):
    _, headers, _ = post(envelope("tools/call", {"name": tool, "arguments": {}}, 2))
    raw = headers.get("payment-required") or headers.get("Payment-Required")
    if not raw:
        return None
    accepts = (json.loads(base64.b64decode(raw)).get("accepts") or [{}])[0]
    return int(accepts.get("amount") or 0) / 1e6


def input_summary(schema):
    props = (schema or {}).get("properties", {})
    req = set((schema or {}).get("required", []))
    parts = []
    for name, spec in props.items():
        t = spec.get("type", "any")
        if t == "array":
            t = f"{spec.get('items', {}).get('type', 'any')}[]"
        parts.append(f"`{name}` ({t}{', required' if name in req else ', optional'})")
    return ", ".join(parts) or "-"


def main():
    status, _, body = post(envelope("tools/list", {}))
    tools = json.loads(body)["result"]["tools"]
    rows = ["| Tool | Price | Input |", "|---|---|---|"]
    for t in tools:
        amt = live_amount(t["name"])
        price = f"${amt:g}" if amt is not None else "?"
        rows.append(f"| `{t['name']}` | {price} | {input_summary(t.get('inputSchema'))} |")
    table = "\n".join(rows)
    print(table)
    if "--write" in sys.argv:
        path = os.path.join(os.path.dirname(__file__), "..", "docs", "QUICKSTART.md")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        start = text.index("| Tool | Price | Input |")
        end = text.index("\n\n", start)
        text = text[:start] + table + text[end:]
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print(f"\nwrote {path}")


if __name__ == "__main__":
    main()
