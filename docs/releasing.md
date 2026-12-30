# Releasing winnow

Nothing has been released yet. Only the owner of the accounts can do these steps, in this
order.

## What goes into the first release

Everything that's on `main`, which is pull requests #1 to #33, #35 to #41, #43 to #45, #47 to #56, #60, #62, #63 and
#66. These are open and belong in it too. Merge them in this order:

| Pull request | What it brings |
| ------------ | -------------- |
| [#65](https://github.com/devfrankduah/winnow/pull/65) | The guard tells your agent when it holds a changed tool back. |
| [#67](https://github.com/devfrankduah/winnow/pull/67) | On Windows, a server that keeps starting programs leaves none behind. |
| [#64](https://github.com/devfrankduah/winnow/pull/64) | One command puts the guard in a client's config. |
| [#59](https://github.com/devfrankduah/winnow/pull/59) | The install line in the README and the release's date. Last, on the day itself. |

[#57](https://github.com/devfrankduah/winnow/pull/57) is a test with four models and an agent. It changes nothing in the package, so it can go in before the release or
after it, once a person has read the ten replies that its page mentions.

These stay out:

- [#58](https://github.com/devfrankduah/winnow/pull/58) and [#61](https://github.com/devfrankduah/winnow/pull/61), the second
  opinion from a language model and its larger test. None of the five small models was good enough to rely on.
- [#68](https://github.com/devfrankduah/winnow/pull/68), the test of the guard's note to the agent, because it builds on #61.
- [#34](https://github.com/devfrankduah/winnow/pull/34), [#42](https://github.com/devfrankduah/winnow/pull/42) and
  [#46](https://github.com/devfrankduah/winnow/pull/46), a study of how tools change over time. It has its own schedule, and
  nothing in the package needs it.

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
      they differ. The first release only needs its date, where `CHANGELOG.md` says "Not
      released yet": the version is 0.1.0 everywhere.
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
- [ ] After the first release, say in the README how to install it. "Use it" says
      that there's no release yet, and so does the top of this page.

## Good to know

- The publish workflow has no password. PyPI recognizes the workflow itself, which is
  called [Trusted Publishing](https://docs.pypi.org/trusted-publishers/).
- `bash tests/wheel.sh` builds the wheel, installs it alone in a new environment and uses
  it from an empty folder. CI does that on the oldest and the newest Python.
- `bash tests/hook.sh` commits to a new repository that has the pre-commit hook, set up as
  `docs/rug-pulls.md` says. CI runs it, and it runs the GitHub Action on an approved listing
  and on a changed one.
- The import is `winnow`, as it is for the other project of that name. Installed side by
  side, they'd overwrite each other.
