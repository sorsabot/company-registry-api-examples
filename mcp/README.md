# The hosted MCP server

CompanyRegistryAPI.com runs a Model Context Protocol server that lets an AI
assistant search official company registers and read company profiles:

- URL: `https://mcp.companyregistryapi.com/mcp`
- Transport: Streamable HTTP, stateless, JSON answers. `GET` answers 405.
- Authentication: none.
- Tools, from `tools/list` on 15 December 2026:
  - `search_companies(q, address_country, jurisdiction, limit, cursor)`:
    the same prefix search as `GET /v1/search`.
  - `get_company(id)`: the same profile as `GET /v1/companies/{id}`, with
    registry identifiers.

Each tool's `structuredContent` is the REST response body, so the
"Powered by Coragrid" attribution and the field names are the same as in
the [API docs](https://companyregistryapi.com/api.md). A failed call comes
back as a tool result with `isError: true` and a JSON problem such as
`{"code":"invalid_request","detail":"q must be 3 to 64 characters: ...","retryable":false}`.
The server's own instructions say a `rate_limited` error carries
`retry_after_seconds`.

## Add it to your AI client

Each snippet below was checked against the product's documentation on 15
December 2026 (UTC); the page is linked under it. Only the Claude Code
command was also run: in a scratch directory, `claude mcp list` reported
`companyregistryapi: https://mcp.companyregistryapi.com/mcp (HTTP) - ✔ Connected`
(Claude Code 2.1.346). The other clients were not available to test.

### Claude Code

```bash
claude mcp add --transport http companyregistryapi https://mcp.companyregistryapi.com/mcp
```

Add `--scope project` before the URL to share it through `.mcp.json` in the
project root, which then contains:

```json
{
  "mcpServers": {
    "companyregistryapi": {
      "type": "http",
      "url": "https://mcp.companyregistryapi.com/mcp"
    }
  }
}
```

Claude Code asks you to approve a project's `.mcp.json` servers the first
time you start it there. Source:
[Connect Claude Code to tools via MCP](https://code.claude.com/docs/en/mcp).

### Claude (claude.ai, Claude Desktop)

Remote servers are added as custom connectors to your Claude account, and
then work in claude.ai and Claude Desktop; `claude_desktop_config.json` is a
separate mechanism for local servers. On an individual Pro or Max plan (a
Free plan may add one custom connector):

1. Open the [connectors page](https://claude.ai/customize/connectors).
2. Click **+ Add**, then **Add custom connector**.
3. Enter `https://mcp.companyregistryapi.com/mcp` and click **Continue**.
4. Under **Sign-in method**, choose **No sign-in**.
5. Click **Add**.

On Team and Enterprise plans an Owner adds it first under **Organization
settings > Connectors** (**Add**, then **Custom**, then **Web**), and members
then connect it from their connectors page. Source:
[Get started with custom connectors using remote MCP](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp).

### Cursor (now Grok Build)

`cursor.com/docs/mcp` now redirects to Grok Build's documentation, and
cursor.com says "Cursor is now Grok Build". The file locations and format
are unchanged: put this in `.cursor/mcp.json` in a project, or in
`~/.cursor/mcp.json` for every project:

```json
{
  "mcpServers": {
    "companyregistryapi": {
      "url": "https://mcp.companyregistryapi.com/mcp"
    }
  }
}
```

Source: [Model Context Protocol (MCP)](https://docs.grok.com/build/agents-window/mcp).

### VS Code (GitHub Copilot)

VS Code's current documentation uses a top-level `mcpServers` object in
`.mcp.json` at the workspace root (shared with your team) or in
`~/.copilot/mcp-config.json` (for you, in every workspace):

```json
{
  "mcpServers": {
    "companyregistryapi": {
      "type": "http",
      "url": "https://mcp.companyregistryapi.com/mcp"
    }
  }
}
```

The older `.vscode/mcp.json` file uses `servers` instead of `mcpServers`,
with the same `type` and `url`; the documentation now calls that format
deprecated. Source:
[MCP configuration reference](https://code.visualstudio.com/docs/agents/reference/mcp-configuration).

### ChatGPT

ChatGPT adds custom MCP servers as plugins, on the web only. The help
centre says custom MCP server connections "are available for ChatGPT
Business and Enterprise/Edu customers on ChatGPT web", and workspace
permissions apply.

1. Go to [ChatGPT Plugins](https://chatgpt.com/plugins).
2. Select the plus button, then **Add custom MCP server**.
3. Enter a name, such as Company Registry API, and under **Connection** the
   **Server URL** `https://mcp.companyregistryapi.com/mcp`.
4. For authentication, choose **No authentication**.
5. Review the risk warning and select **I understand and want to continue**.
6. Select **Create as a plugin**, then install the plugin.
7. In a chat, type `@` and select the plugin.

Sources:
[Add custom MCP server](https://developers.openai.com/api/docs/guides/custom-mcp-server)
and
[Connecting custom MCP servers in ChatGPT](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt).

## MCP without a client library

[`mcp-over-http.mjs`](mcp-over-http.mjs) speaks to the server with nothing
but `fetch`, to show that Streamable HTTP is JSON-RPC 2.0 in a POST body:
`initialize`, the `notifications/initialized` notification, `tools/list`
and `tools/call`. It needs Node.js 18 or later.

Output on 15 December 2026 at 23:37 UTC:

```text
$ node mcp-over-http.mjs

>>> POST https://mcp.companyregistryapi.com/mcp
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"mcp-over-http-example","version":"1.0.0"}}}
<<< HTTP 200 application/json
server: companyregistryapi 0.1.0, protocol 2025-06-18

>>> POST https://mcp.companyregistryapi.com/mcp
{"jsonrpc":"2.0","method":"notifications/initialized"}
<<< HTTP 202

>>> POST https://mcp.companyregistryapi.com/mcp
{"jsonrpc":"2.0","id":2,"method":"tools/list"}
<<< HTTP 200 application/json
tool: search_companies(address_country, cursor, jurisdiction, limit, q)
tool: get_company(id)

>>> POST https://mcp.companyregistryapi.com/mcp
{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"search_companies","arguments":{"q":"Marimekko","jurisdiction":"FI","limit":5}}}
<<< HTTP 200 application/json
  co_5gbg4rt7st92tkktw8ma0hq5fe  Marimekko Oyj  active
  co_6zpkv661rc8y4vnjabc8nqr01t  Marimekko Services Oy  active
Powered by Coragrid
```

The same `tools/call` with curl:

```bash
curl -s https://mcp.companyregistryapi.com/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -H 'MCP-Protocol-Version: 2025-06-18' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"get_company","arguments":{"id":"co_5gbg4rt7st92tkktw8ma0hq5fe"}}}'
```
