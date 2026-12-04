# RAEN x402 Quickstart

Call RAEN's paid tools over the MCP gateway and pay per call in USDC on Base.
This page is generated-style documentation: the tool table comes from the live
gateway (`tools/list`), the prices from each tool's live 402 challenge.

- Gateway: `https://raen-mcp-gateway.fly.dev/mcp` (MCP streamable HTTP, JSON-RPC 2.0)
- OpenAPI: `https://raen-mcp-gateway.fly.dev/openapi.json`
- Network: Base mainnet `eip155:8453` · Asset: USDC `0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913`
- payTo: `0x9b8a27e03ceba490953cda8ab1291c0e13baf72f`
- Every request/response is JSON-RPC 2.0: `{"jsonrpc":"2.0","id":1,"method":...,"params":...}`

## 1. Discover (free)

```bash
curl -sX POST https://raen-mcp-gateway.fly.dev/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'
```

`tools/list` is free and returns each tool's JSON Schema and advertised price.

## 2. Call a tool (paid)

```bash
curl -si -X POST https://raen-mcp-gateway.fly.dev/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"raen_law_lookup","arguments":{"topic":"debt collection calls at work"}}}'
```

Without payment you get `HTTP 402 Payment Required` with a base64 JSON
`payment-required` header (x402 v2):

```json
{"x402Version":2,"error":"Payment required","resource":{...},
 "accepts":[{"scheme":"exact","network":"eip155:8453","amount":"5000",
             "asset":"0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
             "payTo":"0x9b8a27e03CEbA490953cDa8AB1291c0E13bAf72f",
             "maxTimeoutSeconds":300,"extra":{"name":"USD Coin","version":"2"}}]}
```

`amount` is atomic USDC (6 decimals): `5000` = $0.005. Decode it yourself:

```bash
curl -si ... | grep -i '^payment-required:' | cut -d' ' -f2 | base64 -d | jq .accepts[0]
```

## 3. Pay and retry

1. Sign an EIP-3009 `transferWithAuthorization(from, to=payTo, value=amount,
   validAfter, validBefore, nonce)` for USDC on Base with the EIP-712 domain
   `{name:"USD Coin", version:"2", chainId:8453, verifyingContract:<asset>}`.
2. Repeat the **same** POST with the signed payload base64-JSON in the
   `PAYMENT-SIGNATURE` header (legacy `X-PAYMENT` is also accepted).
3. The gateway verifies and settles through the RAEN facilitator and returns the
   tool result plus a `payment-response` header.

A new paying wallet gets its first call free (charge-and-rebate, net $0).

## 4. Tools and prices

| Tool | Price | Input |
|---|---|---|
| `raen_law_lookup` | $0.005 | `topic` (string, required) |
| `raen_ticker_analysis` | $0.001 | `ticker` (string, required), `date` (string, optional) |
| `raen_dispute_letter` | $0.01 | `creditor` (string, required), `reason` (string, required) |
| `raen_image_generate` | $0.01 | `prompt` (string, required), `aspectRatio` (string, optional) |
| `raen_contract_analysis` | $0.005 | `text` (string, required), `focus` (string[], optional) |

Regenerate this table from the live gateway with `python scripts/gen_docs.py`.

## 5. Gateway key

Integration keys are issued for development. Request one through the x402 Dev
Quest: `https://raen-x402-quest.vercel.app`, or email `ops@royalruby.io` with
subject "AGENT KIT KEY".

## 6. If a payment settles but you get nothing

- Lookup: `GET https://settlement-collector.fly.dev/storefront/claims?tx=<tx>` (or `?payer=<address>`)
- Claim code: `RAEN-<sha256(tx)[:10]>` uppercase, derivable from your own tx
- Register for redelivery: `POST https://settlement-collector.fly.dev/storefront/register`
  with `{"tx_or_intent":"<tx or address>","email":"..."}` or an agent callback URL
- Human contact: `ops@royalruby.io`

## Examples

- `examples/curl_roundtrip.sh` - discover, get a 402, decode the challenge
- `examples/python_agent.py` - stdlib client: decode challenge, sign (eth-account), retry
- `examples/ts_agent.ts` - TypeScript client with viem

## Other RAEN surfaces

- API docs: `https://raen-api-docs.vercel.app/`
- Agent directory: `https://raen-agent-directory.vercel.app`
- Recipes: `https://github.com/bshelby88/x402-cookbook`
- Blog: `https://raen.royalruby.io`
