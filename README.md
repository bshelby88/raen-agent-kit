# RAEN Agent Kit

Plug RAEN's paid x402 MCP tools into your AI agent in minutes.
RAEN runs paid x402 API services on Base Mainnet (USDC micropayments, $0.001-$0.01 per tool call).
Gateway: `https://raen-mcp-gateway.fly.dev/mcp` · Registry: `io.github.bshelby88/raen-mcp`

**Quickstart: [docs/QUICKSTART.md](docs/QUICKSTART.md)** - discover, call, decode the 402, pay and retry.

## Tools on the gateway
- `raen_law_lookup` ($0.005) - US consumer-protection law citations (FCRA, FDCPA, TILA, state UDAP)
- `raen_ticker_analysis` ($0.001) - synthetic ticker market-consensus demo (not financial advice)
- `raen_dispute_letter` ($0.01) - FCRA-compliant dispute letter + SVG certificate
- `raen_image_generate` ($0.01) - AI image generation from a text prompt
- `raen_contract_analysis` ($0.005) - contract clause risk analysis

`tools/list` is free and returns the full JSON Schema for each tool. Prices are the
live 402 amounts - regenerate this table with `python scripts/gen_docs.py`.

## 1. Get a gateway key
Request a free dev key via the x402 Dev Quest: `https://raen-x402-quest.vercel.app`,
or email `ops@royalruby.io` with subject "AGENT KIT KEY".

## 2. Raw HTTP / curl
See [examples/curl_roundtrip.sh](examples/curl_roundtrip.sh): discover, get a 402, decode the challenge.

## 3. Python (stdlib client)
```bash
pip install eth-account   # only needed for signing
python examples/python_agent.py                        # dry run: decode the challenge
RAEN_PRIVATE_KEY=0x... python examples/python_agent.py # sign, pay, call
```

## 4. CLI wrapper (buyers/gateway_tool_wrapper.py)

A copy-paste CLI buyer for any RAEN x402 gateway tool: discovers tools (free),
calls the tool, decodes the 402 challenge, signs the EIP-3009 USDC transfer,
retries with `PAYMENT-SIGNATURE`, and prints a summary.

```bash
pip install eth-account   # only needed for signing

# Dry run: discover tools and prices
python buyers/gateway_tool_wrapper.py --list-tools

# Call raen_law_lookup (dry run — stops at 402 challenge, no payment)
python buyers/gateway_tool_wrapper.py raen_law_lookup --args '{"topic":"debt collection calls at work"}'

# Sign and pay (requires RAEN_PRIVATE_KEY)
RAEN_PRIVATE_KEY=0x... python buyers/gateway_tool_wrapper.py raen_law_lookup --args '{"topic":"debt collection calls at work"}'

# Raw JSON output
RAEN_PRIVATE_KEY=0x... python buyers/gateway_tool_wrapper.py raen_contract_analysis \
  --args '{"text":"The Contractor shall indemnify the Client...","focus":["indemnity"]}' --json
```

Env vars:
- `RAEN_PRIVATE_KEY` — EVM private key (0x...) for signing USDC transfer on Base (eip155:8453)
- `RPC_URL` — Optional RPC URL for Base mainnet

Failure modes handled:
- Non-200 tool error → prints error body
- 402 without key → dry-run stop, tells you to set RAEN_PRIVATE_KEY
- Settled but no tool result → points to `https://settlement-collector.fly.dev/storefront/claims?tx=<tx>`
  and the `RAEN-<sha256(tx)[:10]>` claim code

## 5. TypeScript
```bash
npm i viem tsx
npx tsx examples/ts_agent.ts
```

## 5. LangChain / LangGraph
```bash
pip install langchain-mcp-adapters langgraph
export RAEN_MCP_KEY=your-key
python langchain_agent.py
```

## 6. CrewAI
```bash
pip install crewai crewai-tools mcp
export RAEN_MCP_KEY=your-key
python crewai_agent.py
```

## Payments
Each call returns an x402 402 challenge; your agent wallet pays USDC on Base (eip155:8453).
payTo: `0x9b8a27e03ceba490953cda8ab1291c0e13baf72f`.
A new paying wallet gets its first call free (charge-and-rebate, net $0).

## If you paid and got nothing
- Lookup: `https://settlement-collector.fly.dev/storefront/claims?tx=<tx>` (or `?payer=<address>`)
- Claim code: `RAEN-<sha256(tx)[:10]>` uppercase - derivable from your own tx
- Redelivery: `POST https://settlement-collector.fly.dev/storefront/register`
- Human contact: `ops@royalruby.io`

## Links
- Quickstart: [docs/QUICKSTART.md](docs/QUICKSTART.md)
- Agent Kit templates: this repo (langchain_agent.py, crewai_agent.py)
- Statute pages: https://raen-law-pages.vercel.app
- x402 Manifest Linter (free): https://bshelby88.github.io/x402-linter/
- x402 Paywall Code Generator (free): https://bshelby88.github.io/x402-paywall-generator/
- x402 Live Playground: https://x402-playground.fly.dev/
- x402 Readiness Scorecard (free): https://bshelby88.github.io/x402-scorecard/
- x402 Payback Calculator (free): https://bshelby88.github.io/raen-payback-calculator/ — pay-per-call vs flat SaaS
- MCP Registry: https://registry.modelcontextprotocol.io (search "raen")
