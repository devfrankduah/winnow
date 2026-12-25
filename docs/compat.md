# Which MCP versions winnow works with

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
