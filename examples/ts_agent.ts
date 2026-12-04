/**
 * RAEN x402 buyer in TypeScript: discover -> 402 -> sign EIP-3009 -> retry.
 *
 *   npm i viem
 *   RAEN_PRIVATE_KEY=0x... npx tsx examples/ts_agent.ts
 *
 * Without RAEN_PRIVATE_KEY it stops after decoding the challenge (dry run).
 */
import { privateKeyToAccount } from "viem/accounts";
import { base } from "viem/chains";

const GATEWAY = "https://raen-mcp-gateway.fly.dev/mcp";
const TOOL = "raen_law_lookup";
const ARGS = { topic: "debt collection calls at work" };

type Accept = {
  scheme: string;
  network: string;
  amount: string;
  asset: `0x${string}`;
  payTo: `0x${string}`;
  maxTimeoutSeconds: number;
  extra: { name: string; version: string };
};

const rpc = (method: string, params: unknown, id = 1) => ({ jsonrpc: "2.0", id, method, params });

async function post(payload: unknown, extra: Record<string, string> = {}) {
  const res = await fetch(GATEWAY, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json, text/event-stream",
      ...extra,
    },
    body: JSON.stringify(payload),
  });
  const text = await res.text();
  return { status: res.status, headers: res.headers, text };
}

function decodeChallenge(headers: Headers): Accept {
  const raw = headers.get("payment-required");
  if (!raw) throw new Error("no payment-required header in the 402 response");
  return JSON.parse(Buffer.from(raw, "base64").toString("utf-8")).accepts[0];
}

async function main() {
  const list = await post(rpc("tools/list", {}));
  const tools: string[] = JSON.parse(list.text).result.tools.map((t: { name: string }) => t.name);
  console.log("tools:", tools.join(", "));

  const call = rpc("tools/call", { name: TOOL, arguments: ARGS }, 2);
  const first = await post(call);
  console.log("first call ->", first.status);
  if (first.status !== 402) {
    console.log(first.text);
    return;
  }

  const accept = decodeChallenge(first.headers);
  console.log(
    `challenge: ${Number(accept.amount) / 1e6} USDC on ${accept.network} to ${accept.payTo}`,
  );

  const pk = process.env.RAEN_PRIVATE_KEY as `0x${string}` | undefined;
  if (!pk) {
    console.log("dry run: set RAEN_PRIVATE_KEY to sign and pay");
    return;
  }

  const account = privateKeyToAccount(pk);
  const now = Math.floor(Date.now() / 1000);
  const nonce = `0x${Buffer.from(crypto.getRandomValues(new Uint8Array(32))).toString("hex")}` as `0x${string}`;

  const signature = await account.signTypedData({
    domain: {
      name: accept.extra.name,
      version: accept.extra.version,
      chainId: base.id,
      verifyingContract: accept.asset,
    },
    types: {
      TransferWithAuthorization: [
        { name: "from", type: "address" },
        { name: "to", type: "address" },
        { name: "value", type: "uint256" },
        { name: "validAfter", type: "uint256" },
        { name: "validBefore", type: "uint256" },
        { name: "nonce", type: "bytes32" },
      ],
    },
    primaryType: "TransferWithAuthorization",
    message: {
      from: account.address,
      to: accept.payTo,
      value: BigInt(accept.amount),
      validAfter: BigInt(now - 600),
      validBefore: BigInt(now + accept.maxTimeoutSeconds),
      nonce,
    },
  });

  const payload = {
    x402Version: 2,
    scheme: accept.scheme,
    network: accept.network,
    payload: {
      signature,
      authorization: {
        from: account.address,
        to: accept.payTo,
        value: accept.amount,
        validAfter: String(now - 600),
        validBefore: String(now + accept.maxTimeoutSeconds),
        nonce,
      },
    },
  };

  const paid = await post(call, {
    "PAYMENT-SIGNATURE": Buffer.from(JSON.stringify(payload)).toString("base64"),
  });
  console.log("paid call ->", paid.status);
  console.log(paid.text.slice(0, 2000));
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
