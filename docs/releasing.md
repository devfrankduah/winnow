# Releasing winnow

Only the owner of the accounts can do these steps, in this order.

## Once, before the first release

- [ ] On GitHub, in the repository's Settings, under Environments, make one called `pypi`.
      Do this before the PyPI steps: GitHub makes a missing environment by itself, with
      nothing guarding it, and then whoever can push to the repository can publish.
      - Tick **Required reviewers**, add yourself, leave **Prevent self-review** off (you
        start the release and approve it too), and press **Save protection rules**.
      - Under **Deployment branches and tags**, choose **Selected branches and tags** and
        add a rule for the branch `main`. "Protected branches only" lets every branch
        through while no branch is protected.
      - Reload the page and check that both are still there.
- [ ] Look at <https://pypi.org/project/winnow-mcp/>. It has to say that there's no such
      page. (`winnow` itself belongs to another project.)
- [ ] Make a PyPI account if you have none, confirm its email address and turn on
      two-factor authentication. PyPI refuses the next step without them.
- [ ] On <https://pypi.org/manage/account/publishing/>, add a
      [pending publisher](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/)
      for GitHub:

      | Field | What to type |
      | ----- | ------------ |
      | PyPI project name | `winnow-mcp` |
      | Owner | `devfrankduah` |
      | Repository name | `winnow` |
      | Workflow name | `publish.yml` |
      | Environment name | `pypi` |

      This doesn't reserve the name: anyone can still take it until your first release.

## Each release

- [ ] Put the new version in `winnow/__init__.py` and in both places in `server.json`, and
      write in `CHANGELOG.md` what's new in it, with the date. Merge that. A test fails if
      they differ.
- [ ] Wait until CI is green on `main`.
- [ ] On GitHub, open Actions, choose **publish** on the left, press **Run workflow** and
      type the version. When the build is done, GitHub asks for your approval: press
      **Review deployments**, tick `pypi`, then **Approve and deploy**. PyPI never takes
      the same version twice, so a mistake costs a number.
- [ ] Try it in a new, empty folder, so that nothing comes from a checkout. The last
      command waits for a client: press Ctrl-C. The `KeyboardInterrupt` it then prints is
      normal.

      ```text
      cd "$(mktemp -d)"
      python3 -m venv try
      try/bin/pip install winnow-mcp
      try/bin/python -m winnow.change_demo
      try/bin/winnow-mcp
      ```

- [ ] List it in the MCP registry, which finds the package on PyPI. Install
      [`mcp-publisher`](https://github.com/modelcontextprotocol/registry/blob/main/docs/modelcontextprotocol-io/quickstart.mdx).
      Then go back to the repository's folder, on an up-to-date `main`, because it reads
      `server.json` from there. Run `mcp-publisher login github`, which gives you a code to
      enter on GitHub, and `mcp-publisher publish`.

## Good to know

- The publish workflow has no password. PyPI recognizes the workflow itself, which is
  called [Trusted Publishing](https://docs.pypi.org/trusted-publishers/).
- `bash tests/wheel.sh` builds the wheel, installs it alone in a new environment and uses
  it from an empty folder. CI does that on the oldest and the newest Python.
- `.github/workflows/rehearsal.yml` builds the package on two machines and compares the two. Then it installs
  one on Linux, a Mac and Windows, with the oldest and the newest Python, and runs the server, the guard, its
  setup command and the demos from there.
- Two builds of the same commit have the same files in them, but the archives differ by the times in them. So to check a
  wheel from PyPI against a build of your own, use `python tests/same_builds.py`.
- `bash tests/hook.sh` commits to a new repository that has the pre-commit hook, set up as
  `docs/rug-pulls.md` says. CI runs it, and it runs the GitHub Action on an approved listing
  and on a changed one.
- The import is `winnow`, as it is for the other project of that name. Installed side by
  side, they'd overwrite each other.
