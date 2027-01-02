# What winnow stops, and what it doesn't

This is winnow's threat model: who it's against, what gets past it, and the test behind each claim. I went through
OWASP's [MCP Top 10](https://owasp.org/www-project-mcp-top-10/) for it, a list of the ten biggest risks with MCP. That list is still
a beta. I read it on 2026-12-30, [as it was at commit 165fe0f](https://github.com/OWASP/www-project-mcp-top-10/tree/165fe0f/2025).

**winnow is about one of the ten, tool poisoning, and mostly about one kind of it: a tool that changes after you approved it.**
It does something small about five others, and nothing or next to nothing about the other four.

## Who it's against

Someone who can change what a server says about its tools, after you started to trust that server. They could have taken over its
project, or run the service that the server gets its texts from. They can send any bytes they like in place of a list
of tools, whenever they like.

winnow trusts these, so anyone who can change one of them is past it:

- the folder with your pins
- the terminal where you approve a tool
- your client's config, which is what puts the guard there
- the Python that runs winnow, and everything else that runs on your computer as you

The last one takes in the server's own code. A server that is malware can do what you can do, and winnow doesn't put it in a
sandbox.

## OWASP's ten

| Risk | What winnow does about it | What it leaves open | Tests |
| --- | --- | --- | --- |
| **MCP01** Token mismanagement and secret exposure | It doesn't print the values of the variables in a config, except a value under 8 characters that's part of other text. A server that `winnow.live` starts gets those that the config names, and a few that programs need, such as `PATH`. | The secrets stay in your config, and in the copy of it that `winnow.guard_setup` makes. One in an argument like `--token=abc` is printed, on your own screen, unless a variable has the same value. What a tool sends or gives back isn't looked at. | `test_live_never_prints_a_variables_value`, `test_guard_setup_keeps_secrets_to_itself` |
| **MCP02** Privilege escalation via scope creep | A tool with a new parameter or another annotation is a changed tool, and a new tool is a new one. Both are held back. | What a server may do in your accounts, and a tool that does more without saying so. | `test_definition_hash_is_canonical_and_covers_every_field`, `test_guard_holds_back_what_isnt_approved` |
| **MCP03** Tool poisoning | What winnow is for. Once the guard has seen that a tool changed, it can't be used until you approve it again. `check` shows each changed word, with what a screen would hide. A new name that looks like an approved one is pointed out. | A tool that was poisoned when you approved it: the scan found 15 of 485. Two servers with a tool of the same name: nothing compares them. | `test_guard_holds_back_what_isnt_approved`, `test_pins_catch_the_rug_pull_fixture`, `test_gaps_between_a_screen_and_the_text`, `test_pins_flag_new_tools_lookalike_names_and_removals`, `test_evaluation_doc_and_readme_match_the_results` |
| **MCP04** Supply chain attacks and dependency tampering | If an update of a server changes what its tools say, they need your approval again. winnow itself needs no other package. | An update that changes only the code. winnow doesn't look at a server's package, its version or who signed it. | `test_pins_catch_the_rug_pull_fixture`, `test_winnow_needs_only_the_standard_library` |
| **MCP05** Command injection and execution | `winnow.live` shows a server's command and starts it after a yes. Nothing in a tool's or a document's text is run. | What a server does with the arguments that the model gives it. The guard starts what the config says, without asking. | `test_live_starts_nothing_without_a_yes`, `test_no_document_makes_winnow_write_run_or_connect` |
| **MCP06** Intent flow subversion: the agent obeys what it reads | Next to nothing. The document tools warn about a few common phrases. | What a tool gives back goes through the guard as it is, unless it looks like a list of tools. So do resources and prompts. | `test_guard_passes_everything_else_on_byte_for_byte` |
| **MCP07** Insufficient authentication and authorization | Nothing. winnow talks over stdin and stdout, and has no accounts. | All of it. | |
| **MCP08** Lack of audit and telemetry | Next to nothing. The guard logs which tools it held back. If you keep your pins in git, its history shows the approvals that were committed. | There's no record of calls. Some clients [don't keep the log](guard.md#if-you-cant-find-the-log). | `test_guard_holds_back_what_isnt_approved` |
| **MCP09** Shadow MCP servers, which nobody approved | Nothing. `winnow.live --config` checks the servers in the one file you give it. | It doesn't look for others. | |
| **MCP10** Context injection and over-sharing | The document tools read files only inside the folder you give them. | What other tools are given. The guard doesn't look at the arguments of a call. | `test_files_are_read_only_inside_the_root`, `test_no_path_reads_a_file_outside_the_root` |

## What gets past it

These are the ways I know. The first two are the easiest.

- **A tool that does something else and says the same.** Only the definition is compared.
- **Other words from the server.** Its instructions, prompts, resources and results go on as they are, and so does a request that
  has your client's model use tools. A server that wants to give your agent an order can put it there. A test makes sure that the guard
  doesn't touch them: `test_guard_passes_everything_else_on_byte_for_byte`.
- **An agent that approves the tool itself.** `approve` wants an answer typed at a terminal, and that stops an agent that only runs the
  command. Some agents can have a terminal, though. Codex's shell tool
  [can run a command in one and type into it](https://github.com/openai/codex/blob/cfbdbdc/codex-rs/core/src/tools/handlers/shell_spec.rs).
  winnow's own tests answer the question that way, with `tests/at_a_terminal.py`. An agent that can write files can also
  change the pins.
- **A change that isn't announced.** The new definition doesn't reach your client. Calls to the tool go on, though, until the guard sees the
  next list.
- **The same definition, written another way.** The order of the keys doesn't count, so a model could get to read the parameters in another
  order. Neither does the spelling of a number: `1e2` is `100.0`, and `-0` is `0`.
- **A faked note in the log.** The server writes to the same log. It could print a command that approves a file of its own. `approve`
  shows what's new or changed in that file before it asks.
- **Two servers with one folder of pins.** What you approve for one counts for the other. `winnow.guard_setup` makes a folder for each server's
  name, so the configs of two clients share one if both have a server of that name and you give the same `--pins`.
- **Someone who can merge.** If your pins are in a repository, a pull request that changes a pin is an approval. Read it like
  one.
- **A server at a web address that you log in to on a page.** The guard can send a fixed key, and no more than that
  ([docs/remote-servers.md](remote-servers.md)).

## Attacks on winnow

| Someone tries to | What happens | Tests |
| --- | --- | --- |
| write a list so that winnow and your client read it differently | The client gets an error in its place, or nothing. | `test_guard_lets_no_reading_of_a_line_show_an_unapproved_tool`, `test_guard_leaves_out_what_isnt_one_clear_message`, `test_pins_reject_malformed_listings_and_pin_files` |
| change the tool while you read about it | You approve what you were shown, or nothing. | `test_guard_cant_have_a_list_changed_after_someone_read_it`, `test_approve_asks_someone_at_a_terminal` |
| hide a change from you, or make a tool's text look like winnow's own words | What a screen doesn't draw is spelled out, unless it's part of an emoji, and every line of a tool's text has a mark in front, on a screen of 80 columns or more. | `test_nothing_winnow_prints_can_hide_or_move_text`, `test_two_texts_are_never_spelled_the_same`, `test_a_long_line_of_the_report_wraps_behind_a_mark` |
| have your agent read the new text in winnow's note | The note is always the same words. | `test_guard_says_nothing_of_a_changed_tool_but_that_it_changed` |
| write outside the pins folder with a tool's name | The file's name is a few plain characters and a hash. | `test_each_tool_has_its_own_pin_file` |
| keep the guard waiting, or send it far too much | Calls are refused if the list takes 30 seconds or comes to over 10 MB. A single line over 10 MB ends the session. Nothing is let through unchecked. | `test_guard_refuses_calls_when_it_cant_check`, `test_a_definition_too_big_to_show_is_refused` |
| get your key, as a server at a web address that you gave one to | It has the key already. winnow sends it to no other server, doesn't follow a redirect to one, and keeps it out of the log and of every file. | `test_remote_follows_redirects_only_on_the_same_server`, `test_remote_never_writes_the_key_down`, `test_remote_key_comes_only_from_a_variable` |
| sit between winnow and a server at a web address | The certificate is always checked. Without a valid one, nothing is sent. | `test_remote_trusts_only_a_valid_certificate` |
| change a tool at a web address while the connection is down | No call goes on until the whole list was checked again. | `test_remote_checks_again_after_anything_went_wrong`, `test_remote_passes_no_call_on_when_it_cant_be_sure` |
| leave a program running after the session | winnow ends the server and what the server started. Something can stay if it cut itself loose on purpose, or [if the guard itself is killed](guard.md#if-the-guard-itself-is-killed). | `test_guard_ends_the_server_whoever_ends_first`, `test_live_leaves_no_process_behind` |
| put a `json.py` in your project, for winnow to run | The configs that winnow writes and the commands that it prints keep Python from looking there. (In a clone of winnow that isn't installed, a command has to look there to find winnow.) If you type `python -m winnow.pins` yourself, without `-P`, it does look. | `test_guard_setup_starts_the_guard_so_that_a_client_can`, `test_a_command_that_winnow_prints_runs_no_file_from_its_folder` |
| read a file with the document tools that you didn't share | It's refused, also by way of `..` or a link. | `test_files_are_read_only_inside_the_root` |
| stop the document server with a file or a message | It's refused, or the call is cut off after 30 seconds, and the server goes on. Windows has no time limit. | `test_no_line_can_stop_the_server`, `test_a_slow_call_is_stopped_and_the_server_goes_on`, `test_docx_limits` |

The row about `json.py` is new. I found that hole when I wrote this page: the commands that winnow printed left out the `-P`
([#72](https://github.com/devfrankduah/winnow/pull/72)).

If you find a way past winnow that isn't on this page, [SECURITY.md](../SECURITY.md) says how to tell me.
