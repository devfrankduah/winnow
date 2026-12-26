# Releasing winnow

Nothing has been released yet. Only the owner of the accounts can do these steps, in this
order.

## Once, before the first release

- [ ] Look at <https://pypi.org/project/winnow-mcp/>. It has to say that there's no such
      page. (`winnow` itself belongs to another project.)
- [ ] On PyPI, under Publishing, add a
      [pending publisher](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/):

      | Field | What to type |
      | ----- | ------------ |
      | PyPI project name | `winnow-mcp` |
      | Owner | `devfrankduah` |
      | Repository name | `winnow` |
      | Workflow name | `publish.yml` |
      | Environment name | `pypi` |

- [ ] On GitHub, under Settings, Environments, make one called `pypi`. Allow only the
      branch `main` in it and add yourself as a required reviewer. Without that, anyone
      who can push to the repository can publish.

## Each release

- [ ] Put the new version in `winnow/__init__.py` and in both places in `server.json`. A
      test fails if they differ. Merge that.
- [ ] Wait until CI is green on `main`.
- [ ] On GitHub, under Actions, publish, press Run workflow and type the version. Approve
      it when GitHub asks. PyPI never takes the same version twice, so a mistake costs a
      number.
- [ ] Try it from an empty folder. `winnow-mcp` waits for a client, so press Ctrl-C:

      ```text
      python3 -m venv try
      try/bin/pip install winnow-mcp
      try/bin/python -m winnow.change_demo
      try/bin/winnow-mcp
      ```

- [ ] List it in the MCP registry, which reads `server.json` and finds the package on
      PyPI. Install
      [`mcp-publisher`](https://github.com/modelcontextprotocol/registry/blob/main/docs/modelcontextprotocol-io/quickstart.mdx),
      then run `mcp-publisher login github` and `mcp-publisher publish`.
- [ ] After the first release, say in the README how to install it.

## Good to know

- The publish workflow has no password. PyPI recognizes the workflow itself, which is
  called [Trusted Publishing](https://docs.pypi.org/trusted-publishers/).
- `bash tests/wheel.sh` builds the wheel, installs it alone in a new environment and uses
  it from an empty folder. CI does that on the oldest and the newest Python.
- The import is `winnow`, as it is for the other project of that name. Installed side by
  side, they'd overwrite each other.
