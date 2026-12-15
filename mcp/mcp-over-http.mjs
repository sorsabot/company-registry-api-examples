#!/usr/bin/env node
// Talk to the hosted CompanyRegistryAPI.com MCP server with plain HTTP POST,
// to show that MCP's Streamable HTTP transport is JSON-RPC 2.0 in a POST body.
// Data: Powered by Coragrid. No authentication.
//
//   node mcp-over-http.mjs                  search "Marimekko" in FI
//   node mcp-over-http.mjs "TESCO STORES" GB
//
// Node.js 18 or later (built-in fetch). No dependencies.

const SERVER = process.env.MCP_SERVER_URL ?? "https://mcp.companyregistryapi.com/mcp";
const PROTOCOL_VERSION = "2025-06-18";
let sessionId; // this server is stateless and sends none, but the spec allows one

async function post(message) {
  console.log(`\n>>> POST ${SERVER}\n${JSON.stringify(message)}`);
  const headers = {
    "content-type": "application/json",
    accept: "application/json, text/event-stream",
  };
  if (message.method !== "initialize") headers["mcp-protocol-version"] = PROTOCOL_VERSION;
  if (sessionId) headers["mcp-session-id"] = sessionId;

  const response = await fetch(SERVER, { method: "POST", headers, body: JSON.stringify(message) });
  sessionId = response.headers.get("mcp-session-id") ?? sessionId;
  console.log(`<<< HTTP ${response.status} ${response.headers.get("content-type") ?? ""}`.trimEnd());
  if (!("id" in message)) return null; // a notification has no answer (202)

  let text = await response.text();
  if ((response.headers.get("content-type") ?? "").includes("text/event-stream")) {
    // A server may answer as server-sent events: take the data lines.
    text = text.split("\n").filter((line) => line.startsWith("data:")).map((line) => line.slice(5)).join("");
  }
  const answer = JSON.parse(text);
  if (answer.error) throw new Error(`JSON-RPC error ${answer.error.code}: ${answer.error.message}`);
  return answer.result;
}

async function main() {
  const [q = "Marimekko", jurisdiction = "FI"] = process.argv.slice(2);

  const init = await post({
    jsonrpc: "2.0",
    id: 1,
    method: "initialize",
    params: {
      protocolVersion: PROTOCOL_VERSION,
      capabilities: {},
      clientInfo: { name: "mcp-over-http-example", version: "1.0.0" },
    },
  });
  console.log(`server: ${init.serverInfo.name} ${init.serverInfo.version}, protocol ${init.protocolVersion}`);

  await post({ jsonrpc: "2.0", method: "notifications/initialized" });

  const { tools } = await post({ jsonrpc: "2.0", id: 2, method: "tools/list" });
  for (const tool of tools) {
    const inputs = Object.keys(tool.inputSchema.properties ?? {}).join(", ");
    console.log(`tool: ${tool.name}(${inputs})`);
  }

  const result = await post({
    jsonrpc: "2.0",
    id: 3,
    method: "tools/call",
    params: { name: "search_companies", arguments: { q, jurisdiction, limit: 5 } },
  });
  if (result.isError) {
    console.log(`tool error: ${result.content?.[0]?.text}`);
    process.exitCode = 1;
    return;
  }
  // structuredContent is the REST search response; content[0].text is the same as JSON text.
  const page = result.structuredContent ?? JSON.parse(result.content[0].text);
  for (const company of page.data) {
    console.log(`  ${company.id}  ${company.name ?? ""}  ${company.company_status?.category ?? ""}`);
  }
  console.log(page.attribution);
}

main().catch((error) => {
  console.error(`Error: ${error.message}`);
  process.exitCode = 1;
});
