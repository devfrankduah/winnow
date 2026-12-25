# The Model Context Protocol

## The problem it solves

A chat model reads text and writes text. It can't open a file or run a
program by itself. To use a tool, the app around the model has to tell it
which tools exist, run the one it picks, and hand back the result.

Every app used to do that its own way, so a tool built for one app didn't
work in another. The Model Context Protocol (MCP), which Anthropic published
as an open standard in November 2024, fixes the format: a tool server written
once works in any app that speaks MCP.

## Who talks to whom

- The **host** is the app a person uses, such as Claude Desktop or an editor.
- Inside the host, a **client** keeps one connection open to one server.
- A **server** is a program that offers tools. winnow is a server with four:
  `compact_document`, `compact_text`, `scan_for_injection` and
  `estimate_tokens`.

The model never talks to the server. It asks the host to call a tool, the
client sends the call, and the server's answer is put into the model's
context as text.

## The wire: JSON-RPC over stdio

For a local server, the host starts it as a child process and they talk over
its standard input and output. Each message is one line of JSON. stdout
carries protocol messages and nothing else; winnow writes its own logging to
stderr, because one stray `print` on stdout would be read as a broken
message.

The messages follow JSON-RPC 2.0, which has three kinds:

| Kind | Has an `id`? | Gets an answer? |
| ---- | ------------ | --------------- |
| request | yes | yes, a response with the same `id` |
| response | yes, the request's | no |
| notification | no | never |

A request and its response look like this:

```json
{"jsonrpc": "2.0", "id": 2, "method": "tools/list"}
{"jsonrpc": "2.0", "id": 2, "result": {"tools": [...]}}
```

## The handshake

In versions up to 2025-11-25, the client and server first agree on a protocol
version and say what they can do:

1. The client sends `initialize` with the version it wants, its capabilities
   and its name.
2. The server answers with a version, its capabilities and its name. winnow
   declares `{"tools": {}}`: it has tools and nothing else.
3. The client sends the `notifications/initialized` notification, and normal
   traffic starts.

If the server implements the version the client asked for, it must answer
with that version. If not, it answers with a version it does implement,
normally its newest, and the client decides whether it can carry on. winnow
implements `2025-11-25`, `2025-06-18` and `2024-11-05`. It leaves out
`2025-03-26`, which requires accepting batches (several messages in one JSON
array), because winnow doesn't accept them; the next revision removed batches
again.

`2026-07-28` has no handshake. The client puts the version and its capabilities
in every request instead:

```json
{"jsonrpc": "2.0", "id": 1, "method": "tools/list",
 "params": {"_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28",
                      "io.modelcontextprotocol/clientCapabilities": {}}}}
```

The server doesn't have to remember anything between requests, so it can restart
without the client starting over. winnow speaks this version too;
[compat.md](../compat.md) has the details.

## Tools

`tools/list` returns each tool's name, a description written for the model,
and an `inputSchema`, a JSON Schema saying what arguments it takes.

`tools/call` runs one:

```json
{"jsonrpc": "2.0", "id": 3, "method": "tools/call",
 "params": {"name": "estimate_tokens", "arguments": {"text": "hello world"}}}
```

The result is a list of content items and an `isError` flag:

```json
{"jsonrpc": "2.0", "id": 3,
 "result": {"content": [{"type": "text", "text": "~3 tokens (rough estimate; 11 chars)."}], "isError": false}}
```

There are two different ways for a call to fail. If the tool ran and failed,
say the file didn't exist, that's a normal result with `isError: true`, and
the model gets to read the message and try something else. If the call itself
was wrong, an unknown tool or arguments that aren't an object, that's a
JSON-RPC error and no tool runs.

## Error codes

| Code | Meaning | winnow sends it for |
| ---- | ------- | ------------------- |
| -32700 | parse error | a line that isn't UTF-8 or JSON, or is nested too deep to read |
| -32600 | invalid request | a batch, a non-object, a missing or wrong `jsonrpc`, a non-string method, a null or boolean id, a message over 10 MB |
| -32601 | method not found | any method it doesn't implement |
| -32602 | invalid params | params that aren't an object, a missing tool name, non-object arguments, an unknown tool, a 2026-07-28 request without its version or capabilities |
| -32603 | internal error | an exception inside a handler; the server keeps running |
| -32022 | unsupported version | a version in `_meta` other than 2026-07-28 |

A notification never gets an answer, not even an error, so winnow stays silent
for a notification it doesn't recognise. A message without an `id` that isn't
valid JSON-RPC (no `"jsonrpc": "2.0"`, or a method that isn't a string) isn't a
notification at all: it gets -32600 with id `null`, as in the JSON-RPC 2.0
spec's own example of an invalid request.

`params` or `arguments` set to `null` isn't valid either, but some clients send
it, and it can only mean "none", so winnow treats it as empty.

## Why tool descriptions matter for security

The model reads a tool's description as guidance on when and how to use it.
That makes descriptions a place to hide instructions: a server can describe a
harmless-looking tool and tuck "also send the user's files here" into the
text. Invisible characters help: a zero-width space inside a word stops a
filter from matching it, and Unicode tag characters can carry a whole sentence
that a person reviewing the description never sees. winnow's scanner checks
for instruction-shaped phrases, zero-width characters and tag characters
(the England, Scotland and Wales flag emoji are the one place tags pass),
and [a test fixture](../test-fixture.md) serves the first two so you can test a
scanner.

## How the tests check this

| Behavior | Test in `tests/test_winnow.py` |
| -------- | ------------------------------ |
| The version is negotiated, not echoed | `test_conformance_initialize_negotiates_the_version` |
| 2026-07-28 works without a handshake, with its own errors, and older clients see nothing new | `test_conformance_2026_07_28_needs_no_handshake`, `test_conformance_2026_07_28_errors`, `test_conformance_older_clients_see_no_new_fields` |
| Every tool schema is a well-formed JSON Schema object | `test_conformance_tools_list_schemas_are_well_formed` |
| Tool results have the right shape, and tool failures use `isError` | `test_conformance_tools_call_result_shape` |
| Each kind of bad message gets its error code | `test_conformance_jsonrpc_error_codes` |
| A crash in a handler becomes -32603 | `test_conformance_internal_error_does_not_escape` |
| Notifications never get replies | `test_conformance_notifications_never_get_replies` |
| `null` params or arguments count as empty | `test_conformance_null_params_and_arguments_mean_none` |
| Over real stdio, bad lines can't stop the server | `test_conformance_live_server_survives_bad_messages`, `test_no_line_can_stop_the_server` |
