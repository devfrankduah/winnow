#!/usr/bin/env bash
# Runs the README the way a newcomer would: its bash blocks in order, in one
# shell. CI runs this on a bare Ubuntu, and on Windows in Command Prompt, with the
# two changes the README asks for there. The clone comes from this checkout instead
# of GitHub, so a pull request is tested on its own README and code.
set -euo pipefail

name=winnow
repo=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
windows=
if command -v cygpath > /dev/null; then      # Git's bash on Windows
    windows=yes
    repo=$(cygpath -m "$repo")      # C:/..., which programs outside this shell understand
fi
tr -d '\r' < "$repo/README.md" > "$work/README.md"     # Git writes Windows line ends there
export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0="url.$repo.insteadOf" \
       GIT_CONFIG_VALUE_0="https://github.com/devfrankduah/$name.git"

# The README has the reader bring a document and a saved tools/list response.
# Both go in right after `cd`, under the names it uses.
mkdir -p "$work/mine/path/to"
echo 'Some text.' > "$work/mine/path/to/file"
echo '[{"name": "lookup", "description": "Looks up a word."}]' > "$work/mine/tools.json"
bring='cp -R ../mine/. .'
if [[ $windows ]]; then bring='xcopy /e /q ..\\mine .'; fi

# The commands as a Command Prompt script that stops at the first one that fails.
for_windows() {
    grep -qF 'with `py` instead of `python3`' "$work/README.md"
    grep -qF '`.venv\Scripts\activate` instead of the `source` line' "$work/README.md"
    sed -E -e '/^set -ex$/d' -e 's#^python3 #py #' \
        -e 's#^source \.venv/bin/activate$#call .venv\\Scripts\\activate#' "$work/commands.sh" |
        awk '{print; print "@if %errorlevel% neq 0 exit /b 1"}
             # A computer can have a python of its own, so the rest would run without this too.
             /^call /{print "python -c \"import sys; sys.exit(sys.prefix == sys.base_prefix)\" || exit /b 1"}
             END {print "echo > finished"}'
}

{
    echo 'set -ex'
    awk '$0 == "```bash" {on = 1; next} $0 == "```" {on = 0} on' "$work/README.md" |
        awk -v bring="$bring" '{print} $0 == "cd '$name'" {print bring}' |
        sed "s#^python -m $name\.pins approve#python tests/at_a_terminal.py approve &#"    # it asks a person
    # Not GitHub's main: the README's clone address has to be the one replaced above.
    echo "git diff --exit-code $(git -C "$repo" rev-parse HEAD)"
} > "$work/commands.sh"

# If the README's layout changes, fail here instead of passing on nothing.
for expected in 'git clone ' 'tools.json' "python -m $name.demo path/to/file" \
                'python tests/test_winnow.py' "at_a_terminal.py approve python -m $name.pins approve"; do
    grep -qF -- "$expected" "$work/commands.sh" || { echo "found no '$expected' in the README"; exit 1; }
done

cd "$work"
if [[ $windows ]]; then
    for_windows > commands.cmd
    cmd //c commands.cmd
    test -e "$name/finished" || { echo "the commands stopped early"; exit 1; }
else
    bash commands.sh
fi
echo "The README's command blocks ran."
