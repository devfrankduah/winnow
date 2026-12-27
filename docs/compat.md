# Which MCP versions and config files winnow works with

winnow works with clients on 2026-07-28, 2025-11-25, 2025-06-18 and 2024-11-05,
over stdio.

The newest version changed how a connection starts. Up to 2025-11-25, a client
sends `initialize`, the two sides agree on a version, and everything after that
relies on it. [2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28/changelog)
removed that handshake. Every request now carries its version and the client's
capabilities in `_meta`, so each one can be answered on its own. A client that
wants to know what a server speaks can ask with `server/discover`, which every
server on this version has to answer.

winnow does both, and picks by the message:

| The client sends | winnow answers with |
| ---------------- | ------------------- |
| `initialize` | the version asked for if it's 2025-11-25, 2025-06-18 or 2024-11-05, and otherwise 2025-11-25 |
| `server/discover` with 2026-07-28 in `_meta` | the versions that need no handshake (only 2026-07-28), and its capabilities |
| any other request with 2026-07-28 in `_meta` | the result, with no handshake needed |
| a request with another version in `_meta` | error -32022 and the versions to retry with |
| a request whose `_meta` has a version and no capabilities | error -32602 |
| `server/discover` with no version in `_meta` | error -32602 |
| any other request with no version in `_meta` | the result in the older shape |

## What differs on 2026-07-28

- Every result has `resultType` and names the server in `_meta`.
- `server/discover` and `tools/list` say how long they may be cached. winnow says
  0 milliseconds: ask every time, so nobody works from an old tool definition.
- `ping` is gone, so it gets "method not found". Older clients can still use it.
- `subscriptions/listen` is acknowledged with an empty list. winnow's tools don't
  change while it runs, so there's nothing to notify anyone about.

The tools and their definitions are the same on every version.

2025-03-26 is missing on purpose. It requires accepting several messages in one
JSON array, which winnow doesn't do, and the next version removed that again.

## What was tested

On 2026-12-24, with winnow started over stdio and one tool called:

| Client | Before this change | Now |
| ------ | ------------------ | --- |
| Claude Code 2.1.358 | asked for 2026-07-28, fell back, used 2025-06-18 | uses 2026-07-28 |
| Python SDK `mcp` 2.4.1, `mode="auto"` | fell back, used 2025-06-18 | uses 2026-07-28 |
| the same, `mode="legacy"` | used 2025-06-18 | uses 2025-11-25 |
| the same, `mode="2026-07-28"` | **failed** on the first `tools/list` | uses 2026-07-28 |

winnow's replies were also checked against the official JSON schemas for
2025-11-25 and 2026-07-28. Those checks were done by hand. The tests in
`tests/test_winnow.py` that start with `test_conformance_` cover the same rules
on every run, without the SDK.

Not tested: Claude Desktop, and any client on Windows.

winnow has no HTTP transport, so the parts of the spec about HTTP headers,
sessions and authorization don't apply to it.

### MCP's own conformance suite

[The suite](https://github.com/modelcontextprotocol/conformance) tests a server over HTTP, so
`experiments/conformance_bridge.py` passes each of its messages on to winnow. With version 0.2.0,
on 2026-12-27:

| Version | Checks passed | Failed: needs a tool only the suite's own server has | Failed: a feature winnow doesn't offer | Failed: other |
| ------- | ------------- | --- | --- | --- |
| 2025-06-18 | 33 | 9 | 14 | 0 |
| 2025-11-25 | 39 | 11 | 14 | 0 |
| 2026-07-28 | 69 | 20 | 14 | 2 |

The suite expects a server with prompts, resources, completion and logging, and with test tools
like `test_simple_text`. winnow has none of those and doesn't say that it does. One of the other
two is about an HTTP header, which winnow never sees. The last one wants `initialize` refused when
the request says 2026-07-28. winnow answers it as an older client expects, because
[the specification](https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning) says
that an `initialize` request selects the older way of working. So none of the failures led to a
change in winnow.

## Which config files the live check reads

`python -m winnow.live --config` reads these. The formats are from each client's documentation on
2026-12-27, and the tests have copies of their examples, at least one for each format. I haven't
tried it with a file that a client wrote itself.

| Client | File | Where it lists its servers |
| ------ | ---- | -------------------------- |
| [Claude Desktop](https://modelcontextprotocol.io/docs/develop/connect-local-servers) | `claude_desktop_config.json` | `mcpServers` |
| [Claude Code](https://code.claude.com/docs/en/mcp) | `.mcp.json`, `~/.claude.json` | `mcpServers`, and the same inside each project under `projects` |
| [Cursor](https://cursor.com/docs/context/mcp), now part of Grok Build | `.cursor/mcp.json`, `~/.cursor/mcp.json` | `mcpServers` |
| [GitHub Copilot in VS Code](https://code.visualstudio.com/docs/agents/reference/mcp-configuration) | `.mcp.json`, `~/.copilot/mcp-config.json` | `mcpServers` |
| VS Code's older format, on the same page | `.vscode/mcp.json` | `servers` |
| [Gemini CLI](https://geminicli.com/docs/tools/mcp-server/) | `settings.json` | `mcpServers` |
| [Cline](https://docs.cline.bot/mcp/mcp-overview) | `cline_mcp_settings.json` | `mcpServers` |
| [Devin](https://docs.devin.ai/cli/extensibility/mcp/configuration), where Windsurf's documentation leads now | `.devin/mcp_config.json`, `~/.config/devin/mcp_config.json` | `mcpServers` |
| [Zed](https://zed.dev/docs/ai/mcp) | `settings.json` | `context_servers` |
| [opencode](https://opencode.ai/docs/mcp-servers/) | `opencode.json`, `opencode.jsonc` | `mcp.servers` |
| [Codex](https://learn.chatgpt.com/docs/extend/mcp) | `.codex/config.toml`, `~/.codex/config.toml` | `mcp_servers` |
| [Grok Build in a terminal](https://docs.grok.com/build/features/mcp-servers) | `.grok/config.toml`, `~/.grok/config.toml` | `mcp_servers` |

A JSON file can have comments and a comma after the last item. A file that ends in `.toml` is read
as TOML.

winnow says why it can't check a server, and exits with 2, if the config:

- has an address for it and no command
- has a `${NAME}`, a `{env:NAME}` or a `{file:...}` in its command, folder or variables, or a variable
  that's only `$NAME` or `%NAME%`. The client fills those in
- gives it variables from a file (`envFile`)
- runs it in the client's sandbox (`sandboxEnabled`), because winnow would start it outside
- runs it on another computer (`environment_id`)
- has no command for it, because an extension of the client brings it

For any of those except the first you can give winnow the command yourself, after `--`.

- A server that's turned off with the setting that its client has for that is skipped: `disabled`
  under `mcpServers` and `mcp.servers`, and `enabled` under `context_servers` and `mcp_servers`.
  winnow can't tell which client a file with `mcpServers` is for, so it takes `disabled` there even
  if your client doesn't know that setting and starts the server. A client can also keep a list of the ones it leaves out, like Claude Code's `disabledMcpServers`.
  winnow doesn't read those, so it checks the servers in them.
- A folder like `.` counts from where you run winnow, so run it in the project's own folder. A
  server that Claude Code keeps for one project is started in that project's folder.
- The variables that Codex passes on (`env_vars`) come from winnow's own environment.
