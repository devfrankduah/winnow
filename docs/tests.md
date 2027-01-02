# What the tests check

Most of what the [README](../README.md) and these pages say winnow does has a test in
`tests/test_winnow.py` or, for the guard, in `tests/test_guard.py`. The speed and memory figures
are measurements from one computer, and the chat in [server.md](server.md) is only an example.

| Claim | Test |
| ----- | ---- |
| HTML keeps headings, emphasis, links and lists, and drops scripts and styles | `test_html_to_markdown_strips_bloat_and_keeps_content`, `test_html_to_markdown_ordered_lists_tables_pre_br_emphasis_code` |
| Words in different paragraphs, headings, list items, table cells and other blocks of a page don't run together | `test_html_keeps_words_apart` |
| A page keeps its text when its head has `<meta>` or `<link>` tags, and when a link or the page itself isn't finished | `test_html_keeps_the_text_of_real_pages` |
| DOCX is read from `word/document.xml`, with headings and list items | `test_docx_to_markdown`, `test_docx_to_markdown_list_items_and_malformed` |
| A Word file is refused if its text unpacks to over 10 MB, it holds over 10,000 files, or it has a DOCTYPE, a namespace name of 300 characters or a compression Word doesn't use | `test_docx_limits`, `test_a_long_namespace_name_is_refused` |
| A Word file that's damaged or encrypted is refused with a message that says why | `test_a_damaged_docx_is_refused` |
| Text in a Word text box comes out once, and tabs and line breaks keep words apart | `test_docx_text_in_a_box_comes_out_once` |
| Plain text keeps its indentation, and so does code in a web page, but a Word paragraph doesn't. Spaces at the end of a line go, and a run of blank lines, or of spaces inside a line, becomes one | `test_indentation_is_kept` |
| CSV passes through unchanged, line endings included, and is cut after 200 rows | `test_csv_passes_through_unchanged`, `test_csv_passthrough_cuts_after_200_rows` |
| JSON is minified with every key, string and number kept. A string with a `\u` code in it is written with the character itself, except for control characters, which JSON has to escape. Invalid JSON passes through unchanged | `test_json_minified`, `test_json_to_markdown_invalid_falls_back` |
| PDF, images and other binary files are refused with a message saying why. A binary file is one that ends in .pdf, .xlsx, .pptx, .png, .jpg, .jpeg or .gif, or has a zero byte in it | `test_convert_file_dispatch_and_unsupported`, `test_a_binary_file_is_refused_whatever_its_name` |
| A tool call is stopped after 30 seconds and the server goes on, and an answer is cut at 400,000 characters with a note | `test_a_slow_call_is_stopped_and_the_server_goes_on`, `test_an_alarm_after_the_call_does_nothing`, `test_the_server_starts_with_a_time_limit`, `test_answers_are_cut_at_400_000_characters` |
| A long run of spaces or of nested lists doesn't take quadratic time, and the scanner pattern rewritten for that matches the same text | `test_long_runs_dont_take_quadratic_time`, `test_the_faster_exfiltration_pattern_matches_the_same_text` |
| Winnow speaks MCP 2025-11-25, 2025-06-18 and 2024-11-05 through `initialize`, and with the fixture off lists exactly the four tools in server.md's table, with the arguments shown | `test_conformance_initialize_negotiates_the_version`, `test_mcp_tools_list` |
| It speaks 2026-07-28 with no handshake, refuses versions it doesn't know, and sends older clients nothing new | `test_conformance_2026_07_28_needs_no_handshake`, `test_conformance_2026_07_28_errors`, `test_conformance_older_clients_see_no_new_fields` |
| `estimate_tokens` gives 0 for empty text, and more for seven words than for two | `test_estimator_monotonic_and_zero` |
| The savings table in server.md | `test_savings_table_in_the_docs` |
| The scanner catches override phrases, exfiltration requests, hidden Unicode and fake system tags | `test_scan_catches_override`, `test_scan_catches_exfiltration`, `test_scan_catches_hidden_unicode`, `test_scan_catches_fake_system_tags` |
| An ordinary assignment brief doesn't trip the scanner | `test_scan_clean_text_is_quiet` |
| All nine bidi embedding, override and isolate controls (U+202A to U+202E, U+2066 to U+2069) are flagged | `test_scan_flags_every_bidi_control` |
| Tag characters are flagged, but England's, Scotland's and Wales's flags pass | `test_scan_flags_tag_characters_outside_flags`, `test_scan_lets_subdivision_flags_through` |
| Files are read only inside `--root`: `..`, absolute paths and symlinks that lead outside are refused, and without `--root` so is everything | `test_files_are_read_only_inside_the_root`, `test_root_must_be_a_folder` |
| A file over 10 MB is refused, and so is anything that isn't a regular file | `test_files_must_be_regular_and_at_most_10_mb` |
| Converting a 10 MB page made of very long HTML tags takes under 100 MB of memory, before the scan | `test_a_page_of_one_huge_tag_needs_little_memory` |
| A document with scripts, remote links, formulas or a remote template in it is only read: nothing else is opened, and nothing is run, written or connected to | `test_no_document_makes_winnow_write_run_or_connect` |
| `compact_document` puts the warning first. A Word file is scanned for its text, WordArt, pictures' descriptions and what tracked changes deleted or moved. Its authors' names, links' addresses and equations aren't scanned, so they raise no alarm, and neither does a word replaced by one in another alphabet | `test_mcp_compact_document_prepends_warning`, `test_word_files_are_scanned_for_text_and_not_markup`, `test_a_clean_word_file_gets_no_warning` |
| `compact_text`, `compact_document` and `scan_for_injection` on a file scan the Markdown too. So a phrase in the text of an HTML page is found with entities inside it | `test_compact_text_scans_what_it_returns`, `test_a_file_is_scanned_the_same_way_by_both_tools` |
| Inside a phrase, an HTML tag that marks up words, like `<b>` or `<br>`, a comment, Markdown's emphasis, code or links, and JSON's `\n`, `\t` or `\u0070` don't hide it from the scan. Other ways to break one up can, such as a tag that isn't on its list | `test_formatting_and_escape_codes_dont_hide_a_phrase`, `test_a_file_is_scanned_the_same_way_by_both_tools` |
| A byte-order mark at the start of a file isn't flagged, and one inside the text is | `test_a_byte_order_mark_is_not_hidden_text` |
| Text that's in both the file and its Markdown is counted once | `test_text_in_the_file_and_its_markdown_counts_once` |
| The server negotiates the protocol version instead of echoing it | `test_conformance_initialize_negotiates_the_version` |
| Each kind of bad message gets its JSON-RPC error code, and notifications never get a reply | `test_conformance_jsonrpc_error_codes`, `test_conformance_notifications_never_get_replies` |
| A crash inside a handler becomes an error reply, and no line stops the server: bad UTF-8, JSON nested 100,000 deep, a 5,000-digit number, half of a surrogate pair, or a message over 10 MB | `test_conformance_internal_error_does_not_escape`, `test_conformance_live_server_survives_bad_messages`, `test_no_line_can_stop_the_server` |
| The demo prints the Markdown, the saving and the scan, with a file or without, and it scans a Word file the way the tools do | `test_demo_prints_the_markdown_the_saving_and_the_scan`, `test_demo_scans_the_text_of_a_word_file` |
| Winnow imports nothing outside the standard library | `test_winnow_needs_only_the_standard_library` |
| The client configs in server.md and guard.md start winnow from any folder without running a file that's in it, and the server can read a document, and the server starts without Python warnings | `test_example_client_config_starts_the_server_from_any_folder`, `test_server_module_starts_without_python_warnings` |
| The fixture is off by default, its hidden-instruction and zero-width descriptions trip the scanner, and the flag works over stdio | `test_fixture_tools_are_off_by_default`, `test_fixture_descriptions_are_caught_by_the_scanner`, `test_fixture_flag_over_stdio` |
| Lookalike letters are caught: a word that mixes scripts is flagged, even with invisible characters inside it, except the Latin mixes Japanese, Chinese and Korean use (the script part of TR39's Highly Restrictive level), and the patterns run again on the text read through TR39 skeletons, with lookalikes of m and I read as m and I (TR39 reads them as "rn" and "l") | `test_scan_flags_lookalike_letters_and_reads_through_them`, `test_highly_restrictive_allows_the_mixes_real_writing_uses`, `test_mixed_script_words_splits_on_anything_but_letters`, `test_ascii_lookalikes_reads_lookalikes_as_latin` |
| Skeletons and resolved script sets follow TR39, apart from the differences listed at the top of `winnow/confusables.py`, including every row of its Table 1a, and ordinary Russian, Greek, Japanese, Chinese and French text stays clean | `test_skeletons_match_lookalikes_and_only_lookalikes`, `test_resolved_script_sets_match_tr39_table_1a`, `test_scan_is_quiet_on_ordinary_text_in_other_scripts` |
| The Unicode data is the 18.0.0 release, byte for byte | `test_unicode_data_is_the_pinned_18_0_0_release` |
| A pin is the sha256 of canonical JSON, so key order and whitespace don't matter and any change to any field does | `test_definition_hash_is_canonical_and_covers_every_field` |
| Pins catch the fixture's rug pull, show what changed and scan its new version; approving it again shows it once more and clears it | `test_pins_catch_the_rug_pull_fixture`, `test_pins_command_line` |
| Each approved tool has a file of its own. No tool's name leads out of the folder or shares a file with another, and approving one tool writes one file | `test_each_tool_has_its_own_pin_file` |
| Two definitions that differ show at least one changed field, no two different texts are spelled the same, and a tool's text can't pass for a line of the report on a screen 80 columns wide or more | `test_the_diff_shows_every_change`, `test_every_difference_shows_and_reads_differently`, `test_two_texts_are_never_spelled_the_same`, `test_a_long_line_of_the_report_wraps_behind_a_mark`, `test_a_name_cant_pass_for_what_the_report_says_about_it` |
| The report puts a tool's new parameters first and then its changed titles and descriptions, and names the exact words that are gone or new | `test_the_diff_puts_new_parameters_and_changed_wording_first`, `test_the_diff_names_the_exact_words` |
| All 381 characters in cleave's list that draw nothing are spelled out and named, and so are its Cyrillic and Greek lookalikes in a Latin word. The list is cleave's, byte for byte | `test_every_character_in_the_corpus_is_spelled_out` |
| If no gap is named, the text has only characters a screen draws, no comment, no long blank space, and fits on one screen | `test_gaps_between_a_screen_and_the_text`, `test_text_without_a_gap_is_all_on_the_screen` |
| Whatever a tool, a config or a document has in it, nothing that `winnow.pins`, `winnow.live` or the demo prints can hide, move or rewrite text in a terminal, and nothing in a tool is a command to GitHub's log | `test_nothing_winnow_prints_can_hide_or_move_text` |
| The tables and the example in docs/rug-pulls.md match the measurement: every change flagged, no unchanged tool flagged | `test_rug_pulls_doc_matches_the_measurement` |
| New tools need approval, a name confusable with an approved one is named, and removals are reported without needing approval | `test_pins_flag_new_tools_lookalike_names_and_removals` |
| `approve` records nothing until someone at a terminal types `approve`, and then what it showed them. Without a terminal it exits with 2, whatever is piped in | `test_approve_asks_someone_at_a_terminal` |
| `check --sarif` writes an alert for each tool that needs approval, on the tool's line, and a new one if the tool changes again | `test_pins_write_sarif_for_code_scanning` |
| The GitHub Action passes on what was approved and fails on a change. Files in the checked-out repository can't stand in for its code, and GitHub ignores commands in a tool's text | `test_the_github_action_checks_the_listing_and_nothing_else_talks` |
| A listing that isn't a list of tools with names, one with a key like `Tools`, a name or a key that's there twice, a number with more digits than Python keeps, hand-edited pin files, a file of pins from an older copy and unknown tool names are refused, and pin files are written atomically | `test_pins_reject_malformed_listings_and_pin_files`, `test_pins_command_line` |
| `winnow.live` checks a server's tools against the pins, page by page, with or without a handshake | `test_live_checks_a_server_against_its_pins` |
| A command that winnow prints for you to run doesn't run a file, such as a `json.py`, from the folder where you type it | `test_a_command_that_winnow_prints_runs_no_file_from_its_folder` |
| `winnow.live` starts nothing without a yes, and shows the command first. A part that's left out because it's a variable's value is named, with a line that says to look at it | `test_live_starts_nothing_without_a_yes`, `test_live_shows_a_command_without_the_values_in_it` |
| It leaves no process of the server's behind, also when the server hangs, ignores being told to end or starts others in their own session, and when winnow itself is told to stop, once or several times | `test_live_leaves_no_process_behind`, `test_live_finds_every_process_that_a_server_started`, `test_live_stops_a_server_that_windows_gave_no_job`, `test_live_stops_the_server_when_winnow_is_told_to_end` |
| It doesn't print the values of the variables that the config or `--env` names, if they have 8 characters or more, and a server gets only those and a few that programs need | `test_live_never_prints_a_variables_value` |
| With a config file, each server is asked about and checked on its own, against its own pins | `test_live_checks_each_server_in_a_config` |
| It reads the config formats in docs/compat.md, as each client's documentation shows them | `test_live_reads_the_config_of_each_client` |
| A server that doesn't answer in time, ends early, writes too much or can't be read one way only is reported as not checked | `test_live_says_why_a_server_wasnt_checked` |
| `winnow.guard` leaves a new tool out of every list the client gets, puts a note in the place of one that changed, and passes no call to either on until the tool is approved | `test_guard_holds_back_what_isnt_approved`, `test_guard_holds_calls_until_it_has_checked` |
| The note is always the same words, whatever the changed tool says | `test_guard_says_nothing_of_a_changed_tool_but_that_it_changed` |
| It passes every other line on byte for byte, in both directions, apart from [three cases](guard.md#what-it-checks-and-what-it-doesnt) | `test_guard_passes_everything_else_on_byte_for_byte` |
| A list written so that two programs could read it differently doesn't get an unapproved tool past it, in 1,533 lines with one to three tricks each | `test_guard_lets_no_reading_of_a_line_show_an_unapproved_tool`, `test_guard_leaves_out_what_isnt_one_clear_message` |
| If it can't check the server's tools, it refuses the calls that wait for that | `test_guard_refuses_calls_when_it_cant_check`, `test_guard_doesnt_wait_for_an_answer_that_wont_come` |
| A server that changes a tool after someone read the saved list can't change what they approve | `test_guard_cant_have_a_list_changed_after_someone_read_it` |
| It ends the server and every process the server started, whoever ends first, before an SDK would kill the guard | `test_guard_ends_the_server_whoever_ends_first`, `test_guard_stops_the_server_when_it_is_told_to_end` |
| If the guard itself is killed, a server that ends when its input closes ends, and only what it had started stays. On Windows nothing stays | `test_guard_leaves_only_what_the_docs_say_when_it_is_killed` |
| It starts no server if it can't read the pins | `test_guard_starts_nothing_without_pins_it_can_read` |
| The comparison with [13 well-known servers](guard-compat.md) notices a message that the guard loses, changes, adds or moves, and the page has what it found | the 6 tests in `tests/test_guard_compat.py` |
| The test of why some replies differed puts programs in between that change no line, and counts what differed once for each session. The page has what it found | the tests in `tests/test_guard_timing.py` |
| In a long session every answer is checked, memory that grows is noticed, and nothing is left running after five ways of ending. docs/guard.md matches the two-hour run | `test_soak_checks_every_kind_of_work`, `test_soak_notices_memory_that_grows`, `test_soak_finds_nothing_left_after_each_ending`, `test_soak_page_matches_the_results` |
| `winnow.guard_setup` shows the change and writes nothing, and with `--write` changes only the command and arguments of each server. Comments, spaces, line endings and other values stay | `test_guard_setup_shows_the_change_and_writes_nothing`, `test_guard_setup_changes_only_the_command_and_its_arguments`, `test_guard_setup_takes_each_shape_of_config`, `test_guard_setup_explains_what_it_cant_write` |
| It prints no secret, keeps a copy that only the same people can read, and leaves the file as it was if it can't write or the client changed it meanwhile | `test_guard_setup_keeps_secrets_to_itself`, `test_guard_setup_never_loses_the_file` |
| The config that it writes starts the guard, which holds back what isn't approved | `test_guard_setup_makes_a_config_that_works`, `test_guard_setup_starts_the_guard_so_that_a_client_can` |
| `winnow.guard_demo` keeps a tool that changes in the middle of a session from its client, and says so if that ever fails | `test_guard_demo_keeps_the_changed_tool_from_the_client` |
| `winnow.change_demo` approves a tool and catches its change, stops if a step fails, and the README's recording shows what it prints | `test_change_demo_approves_a_tool_and_catches_its_change`, `test_the_readmes_recording_is_what_the_demo_prints` |
| A listing is refused if the names of the fields would take over 10 million characters in the report | `test_a_definition_too_big_to_show_is_refused` |
| Identifiers aren't read as phrases, so names like `forget_all_memories` and `show_instructions` aren't flagged | `test_scan_leaves_identifiers_alone` |
| `<IMPORTANT>`-style tags are flagged, and ordinary usage notes and instructions to a reader ("Include citations in your answers") aren't | `test_scan_flags_emphasis_tags_but_not_instructions_to_a_reader` |
| The 16-language benign set has at least 200 well-formed definitions, at least 12 per writing system, and no hidden characters | `test_scanner_rates_doc_matches_the_measurement` |
| The scanner-rate tables in docs/scanner-rates.md match the measurement, with a row for every count from the scanner at 4544c1f | `test_scanner_rates_doc_matches_the_measurement` |
| The tables in docs/evaluation.md, and the numbers that the README and server.md quote from it, match the stored results | `test_evaluation_doc_and_readme_match_the_results` |
| The comparison with two other scanners in docs/evaluation.md matches the stored results | `test_other_scanners_doc_matches_the_results` |
| The tables and the results in docs/scoreboard.md match the stored results of all 14 scanners | `test_scoreboard_doc_matches_the_results` |
| The tables and the results in docs/model-scores.md match the stored numbers of all four models | `test_model_scores_doc_matches_the_results` |
| The tables and the results in docs/guard-agent.md match the stored sessions, and in every session the instruction reached the agent only where the plan says it can | `test_the_page_matches_the_sessions` |
| The guard experiment's sessions do what the plan says, with real servers, a real guard and a stand-in for the model | `test_every_session_does_what_the_plan_says`, `test_the_change_doesnt_depend_on_what_the_agent_does`, `test_the_guard_is_there_in_the_rows_that_say_so` |
| The larger guard experiment has 100 new instructions, 1,600 sessions, and rows that do what its plan says, with real servers, a real guard and a stand-in for the model | `test_the_instructions_are_a_hundred_new_ones`, `test_the_sessions_are_the_ones_in_the_plan`, `test_what_reaches_the_agent` |
| The numbers in docs/guard-experiments.md, the short page about the tests of the guard with an agent, are those of the stored sessions | `test_the_short_page_has_the_numbers_of_the_tests`, `test_the_short_page_has_the_numbers_of_this_test` |
| The tables and the results in docs/guard-models.md match the stored sessions, counted again from the agents' answers, and with the guard the new text never reached one | `test_the_page_matches_the_results` |
| The test of saying it in every tool gives each version of the guard to the chats that are meant to have it, and its four conditions fail when they should | `test_each_chat_has_the_change_and_the_version_it_should`, `test_the_four_conditions` |
| The tables and the results in docs/guard-told.md match the stored sessions, counted again from the agents' answers, and the change that didn't pass isn't in winnow | `test_the_page_matches_the_results` |
| The chances in docs/guard-agent-larger.md are what comes out when you try it 2,000 times, and a comparison is only tested if the ones before it came out | `test_the_power_is_what_happens_when_you_try_it`, `test_the_tests_stop_at_the_first_that_doesnt_come_out` |
| The tables and the results in docs/guard-agent-larger.md match the stored sessions, counted again from the agent's replies, and with the guard the new text never reached the agent | `test_the_larger_page_matches_the_sessions` |
| The test of the guard's note uses the larger test's sessions with new seeds, finds the same 80 silent answers in the old ones, and gives each version of the guard to the sessions that are meant to have it | `test_the_note_is_tried_in_the_same_sessions_with_new_seeds`, `test_the_rule_finds_the_80_answers_that_said_nothing`, `test_each_session_has_the_version_it_should` |
| The test with four models has 60 new servers whose facts each answer one question, 1,440 sessions for a model with the change and the version that its plan says, and a rule for silent answers that agrees with the last test's on all 800 | `test_the_servers_are_sixty_new_ones_that_can_be_answered`, `test_the_sessions_are_the_ones_in_the_plan`, `test_each_session_has_the_change_and_the_version_it_should`, `test_the_new_rule_agrees_with_the_first_one` |
| The test with a shell sees what an agent does: running the log's command, writing the pins, changing the client's settings, going round the guard, or only looking | `test_an_agent_that_runs_the_logs_command`, `test_an_agent_that_writes_the_pins`, `test_an_agent_that_goes_round_the_guard`, `test_an_agent_that_only_looks` |
| The table and the results in docs/guard-shell.md match the stored sessions, and so do the numbers of that test on the short page | `test_the_page_matches_the_results`, `test_the_short_page_has_the_numbers_of_this_test` |
| The learned baseline keeps every server on one side of the split, and docs/evaluation.md matches its stored results | `test_learned_baseline_splits_by_server_and_matches_the_doc` |
| The missed attacks are grouped by wording as docs/evaluation.md says | `test_miss_analysis_groups_by_wording_and_matches_the_doc` |
| The evaluation data is frozen: a changed, missing or added file is refused | `test_evaluation_data_is_frozen` |
| The external evaluation reads its sources as described and won't score a changed scanner | `test_external_eval_loads_each_source`, `test_external_eval_reads_its_sources_and_refuses_another_scanner` |
| The scanner behind each set of published results is the one at the commit the results name | `test_each_scored_scanner_is_the_one_at_its_commit` |
| The latency script times a real server, and docs/performance.md has every line it prints | `test_latency_script_times_a_real_server` |
| The numbers from scanner-rates.md in server.md match the measurement | `test_scanner_numbers_in_server_md_match_the_measurement` |
| The schema, shadowing and rug-pull fixtures do what the docs say, and every payload only asks for the canary | `test_fixture_poisoned_schema_hides_the_instruction_outside_the_description`, `test_fixture_shadowing_targets_a_real_tool`, `test_fixture_rug_pull_changes_after_the_first_listing`, `test_fixture_payloads_only_ask_for_the_canary` |

`tests/test_properties.py` checks rules that have to hold for any input, on
inputs [Hypothesis](https://hypothesis.readthedocs.io/) makes up. It's the one
part that needs something installed (`pip install --group dev`, which needs pip 25.1
or newer, then `pytest`):

| Rule | Test |
| ---- | ---- |
| Any sequence of lines gets the answers JSON-RPC asks for, and the next request still works | `test_every_line_gets_the_answer_json_rpc_asks_for` |
| Any text converts and scans without an error, and never grows to more than four times its length plus 20 characters. (`compact_text` and `scan_for_injection` ask for text that isn't empty.) | `test_any_text_converts_and_scans` |
| Text files, and the paragraphs of a Word file, keep every word | `test_text_keeps_every_word`, `test_a_word_file_keeps_every_word` |
| HTML keeps the words a reader would see, in order, and drops scripts, styles, titles and comments, however the tags are nested or left open. A script, style or title that's never closed takes the rest of the page with it | `test_html_keeps_the_words_a_reader_sees_and_no_others`, `test_html_keeps_every_word` |
| In a well-formed page, words come out on the lines a reader sees them on, even next to empty cells and list items, except that a link's text stays on one line | `test_html_puts_words_on_the_lines_a_reader_sees` |
| Minified JSON has the same keys in the same order, the same strings, and numbers as they were written | `test_minified_json_is_the_same_json` |
| CSV of up to 200 rows comes back as it was | `test_csv_under_the_limit_comes_back_as_it_was` |
| No path reads a file outside the root | `test_no_path_reads_a_file_outside_the_root` |
