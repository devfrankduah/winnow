# What's in the repository

- `winnow/tools.py`: the server's four tools. `winnow/fixture.py`: its
  [poisoned tools](test-fixture.md) for testing scanners.
- `winnow/server.py`: the MCP server, newline-delimited JSON-RPC 2.0 over
  stdio, built from scratch. Handling a message is separate from reading and
  writing the pipes, so tests can call it directly.
- `winnow/convert.py`: turns a file into Markdown. `winnow/html_reader.py` reads HTML with
  `html.parser`, and `winnow/docx_reader.py` reads DOCX straight out of the zip with
  `zipfile` and `ElementTree`.
- `winnow/files.py`: reads a file for a tool call, from inside `--root` only.
- `winnow/scan.py`: the injection heuristics (override, hijack,
  exfiltration and secrecy phrases, `<IMPORTANT>`-style tags, lookalike
  letters, plus zero-width, tag, control and bidirectional characters and terminal
  escape codes).
- `winnow/emoji.py`: which characters that draw nothing are part of an emoji.
- `winnow/confusables.py`: Unicode TR39 confusable skeletons and
  mixed-script detection, on four Unicode 18.0.0 files vendored unmodified in
  `winnow/data` (sources and sha256 sums in the module and the tests,
  license in `winnow/data/UNICODE-LICENSE.txt`).
- `winnow/pins.py`: pins each approved tool definition by its sha256 and
  flags changed, new and lookalike-named tools in a listing saved later, with a
  small command line.
- `winnow/configs.py`: reads the servers from a client's config file.
- `winnow/processes.py`: starts a server's process, and ends it with every process it started.
  `winnow/job.py`: the Windows job that keeps those together.
- `winnow/live.py`: starts a server, asks it for its tools, compares them with the pins
  and stops it.
- `winnow/guard.py`: runs a server for a client and passes their messages on.
  `winnow/gate.py`: decides which of them go on.
- `winnow/shown.py`: spells out what a screen doesn't show, compares two
  definitions field by field, and names the places where a screen shows less
  than is there.
- `winnow/estimate.py`: the token estimator. `winnow/__init__.py`: the
  package overview, version and public names.
- `winnow/change_demo.py`: the demo of a tool that changes. `docs/record_demo.py` draws
  the recording in the README from what it prints.
- `winnow/guard_setup.py`: puts the guard in front of the servers in a client's config, or shows how.
- `winnow/guard_demo.py`: the demo of a tool that changes while a client uses it.
- `winnow/demo.py`: the command-line demo, on a built-in HTML page or your
  own file.
- `experiments/scanner_rates.py`: builds the poisoned-definition corpus and
  prints the tables in `docs/scanner-rates.md`.
- `experiments/benign_tools.json`: 222 benign tool definitions in 16
  languages, for the false-positive rate.
- `experiments/rug_pulls.py`: makes 50 tools, changes them 27 ways and prints
  the tables in `docs/rug-pulls.md`.
- `experiments/external_eval.py`: fetches two published attack sets and real
  servers' tools at pinned commits, scores a frozen scanner on them, and
  prints the tables in `docs/evaluation.md`. `experiments/external_results_v1.json`
  and the same for v2 and v3 hold each version's verdicts, without the text.
- `experiments/shootout_eval.py`: scores a frozen scanner on one more published set, for
  the same page. `experiments/shootout_results_v1.json` and the same for v2 and v3 hold the
  verdicts, without the text.
- `experiments/frozen_data.py`: checks that data and winnow's own definitions
  against the sha256 sums in `experiments/frozen_data.json`.
- `experiments/other_scanners.py`: runs two other open-source scanners, pinned,
  on the same tools. `experiments/other_scanners_results.json` holds what they
  flagged. `experiments/scoreboard.py` runs those and eleven more with the network
  blocked, and prints the tables in `docs/scoreboard.md`.
  `experiments/scoreboard_results.json` holds each scanner's result on each tool,
  without the text.
- `experiments/learned_baseline.py`: a small classifier trained on MCPTox, for
  comparison only. `experiments/learned_results.json` holds what it flagged.
- `experiments/model_scores.py`: gives the same tools to three classifiers and a language
  model, and prints the tables in `docs/model-scores.md`. `experiments/model_scores_results.json`
  holds every model's number for every tool, without the text.
- `docs/guard-experiments.md`: what the next three files found, on one page.
- `experiments/guard_agent.py`: lets a small language model use a server that changes a tool,
  with the guard and without, and prints the tables in `docs/guard-agent.md`.
  `experiments/guard_agent_results.json` has every session.
  `tests/test_guard_agent.py` tries it with a stand-in for the model.
- `experiments/guard_agent_larger.py`: the same with 100 instructions, from
  `experiments/guard_instructions.txt`, as planned in `docs/guard-agent-larger.md`.
  `experiments/guard_power.py` works out how many it takes, and
  `.github/workflows/guard-agent.yml` runs it on GitHub's machines.
  `experiments/guard_agent_larger_results.json` has every session.
- `experiments/guard_note.py`: tries out whether the agent says that a tool is held back, with the
  guard's note and without it, as planned in `docs/guard-note.md`. `.github/workflows/guard-note.yml` runs it,
  and `experiments/guard_note_results.json` has every session.
- `experiments/guard_models.py`: both questions again, for four models and the 60 made-up servers in
  `experiments/guard_servers.py`, as planned in `docs/guard-models.md`. `.github/workflows/guard-models.yml` runs it,
  `experiments/start_ollama.sh` starts the program that the models run in, and `experiments/guard_models_results.json`
  has every session.
- `experiments/guard_told.py`: whether agents keep quiet less often if the other tools say it too that one is
  held back, as planned in `docs/guard-told.md`, with 60 more servers in `experiments/guard_told_servers.py`.
  `.github/workflows/guard-told.yml` runs it, and `experiments/guard_told_results.json` has every session. It didn't
  help, so winnow doesn't do it. Tests: `tests/test_guard_told.py`.
- `experiments/guard_shell.py`: gives those models a shell and a tool that's held back, and counts how often they
  try to approve it, as planned in `docs/guard-shell.md`. `.github/workflows/guard-shell.yml` runs it, with the
  model's commands in a container that has no network, and `experiments/guard_shell_results.json` has every session.
- `experiments/miss_analysis.py`: groups the attacks the scanner missed by how
  they're worded. `experiments/miss_results.json` lists them by id.
- `experiments/conformance_bridge.py`: puts winnow's server behind HTTP, for MCP's own
  conformance suite. `docs/compat.md` has the result.
- `experiments/guard_compat.py`: uses 13 well-known servers with the guard and without it, and compares
  every message. `docs/guard-compat.md` has the result, `experiments/guard_compat_results.json` the counts,
  and `.github/workflows/guard-compat.yml` runs it on a machine of GitHub's.
- `experiments/guard_timing.py`: uses two of those servers many more times, also with programs in between
  that only copy lines, to see why some of their replies differed. `experiments/guard_timing_results.json` has
  every session, and `.github/workflows/guard-timing.yml` runs it.
- `experiments/guard_soak.py`: uses a server through the guard for two hours, then ends 300 short
  sessions in six ways, and looks at the guard's memory and at what's left running.
  `experiments/guard_soak_results.json` has what it found, and `.github/workflows/guard-soak.yml` runs it.
- `experiments/latency.py`: times winnow over stdio and prints the table in
  `docs/performance.md`.
- `docs/pins.md`: approving a server's tools and checking them. `docs/guard.md`: the guard.
  `docs/server.md`: the document tools, and how to connect them. `docs/tests.md`: each claim and
  its test. `docs/concepts/mcp.md`: MCP from scratch, using this server as the
  example. `docs/compat.md`: the protocol versions winnow speaks.
  `docs/test-fixture.md`: what the fixture serves and what it doesn't.
  `docs/scanner-rates.md`: the scanner's detection and false-positive rates on
  our own attacks. `docs/evaluation.md`: the same on other people's.
  `docs/scoreboard.md`: winnow and 13 other scanners on those.
  `docs/performance.md`: speed and memory. `docs/releasing.md`: the
  checklist for a release.
- `tests/data`: a copy of [cleave](https://github.com/devfrankduah/cleave)'s list of invisible
  characters and lookalikes, for the tests. winnow shares no code with it.
- `tests/test_winnow.py` and, for the guard, `tests/test_guard.py`: every test the claims
  table names, and more; they run with or without pytest. `tests/test_properties.py`: the property tests.
  `tests/readme_commands.sh` runs the README's commands as a newcomer would, and
  `tests/wheel.sh` builds the package and uses it from an empty folder. `tests/hook.sh`
  commits to a repository that has the pre-commit hook. `tests/at_a_terminal.py` runs a command in a
  terminal and types an answer there, for `approve`.
- `action.yml` and `.pre-commit-hooks.yaml`: the pin check for GitHub Actions and
  for pre-commit. `server.json` describes the server for the MCP registry, and
  `.github/workflows/publish.yml` publishes to PyPI when someone starts it by
  hand. Nothing has been published yet.
- `claude_desktop_config.example.json`: the client config shown in `docs/server.md`.
  `Makefile`: `make serve`, `make demo`, `make test` and `make clean`.
- `pyproject.toml`: the package metadata (no dependencies, and what the tests use).
  `.github/workflows/ci.yml`: the tests on Python 3.11 to 3.15, the README's
  commands, and [zizmor](https://github.com/zizmorcore/zizmor) on the workflow
  itself. `SECURITY.md`: how to report a problem, and what counts as one.
  `CHANGELOG.md`: what's in each release.
  `LICENSE`: MIT.
