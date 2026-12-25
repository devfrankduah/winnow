# Releasing winnow

Nothing has been released. This page says what's ready, what only the owner of the
accounts can do, and in which order.

## What's ready

- **The package.** `bash tests/wheel.sh` builds the wheel, installs it alone in a new
  environment and uses it from an empty folder. CI runs it on every pull request.
- **Publishing to PyPI.** `.github/workflows/publish.yml` runs only when someone starts it
  from the Actions tab, on `main`, and types the version. It has no password. PyPI
  recognizes the workflow instead, which is called
  [Trusted Publishing](https://docs.pypi.org/trusted-publishers/).
- **The MCP registry.** `server.json` describes the server. The registry only lists it: the
  package comes from PyPI, so that goes first.

## The name

`winnow` on PyPI is another project, a JSON-schema library. On 2026-12-25 PyPI had no
project called `winnow-mcp`, `mcp-winnow`, `winnowmcp`, `winnow-guard`, `winnow-pins` or
`winnow-docs`. The package uses `winnow-mcp`. PyPI only settles a name when something is
uploaded, so it could still be taken or refused.

The import is `winnow` in both projects. Installed side by side, they'd overwrite each
other.

The registry has a server called `com.mywinnow/winnow`, for farm data. Names there start
with the publisher's, so `io.github.devfrankduah/winnow` is free.

## Before the first release

1. On PyPI, add a [pending publisher](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/):
   project `winnow-mcp`, owner `devfrankduah`, repository `winnow`, workflow
   `publish.yml`, environment `pypi`.
2. On GitHub, in the repository's settings, make an environment called `pypi`, allow only
   `main` in it, and add yourself as a required reviewer. Without that, anyone who can
   push to the repository can publish.
3. The README's links to `docs/` are relative, so they lead nowhere on PyPI. Decide
   whether that's fine for a first version.

## Each release

1. Change the version in `winnow/__init__.py` and in both places in `server.json`. A test
   fails if they differ.
2. When CI is green on `main`, start the **publish** workflow with that version and
   approve it. PyPI never lets a version be uploaded twice, so a mistake costs a number.
3. Install it from PyPI in a new environment and start it once.
4. Then publish `server.json` with the registry's
   [`mcp-publisher`](https://github.com/modelcontextprotocol/registry/blob/main/docs/modelcontextprotocol-io/quickstart.mdx).
   It looks for the `mcp-name` line in the package's README to see that both have the
   same owner.
