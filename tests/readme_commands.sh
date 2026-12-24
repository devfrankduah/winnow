#!/usr/bin/env bash
# Runs the README the way a newcomer would: its bash blocks in order, in one
# shell. CI runs this on a bare Ubuntu. The clone comes from this checkout
# instead of GitHub, so a pull request is tested on its own README and code.
set -euo pipefail

name=winnow
repo=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0="url.$repo.insteadOf" \
       GIT_CONFIG_VALUE_0="https://github.com/devfrankduah/$name.git"

# The README has the reader bring a document and a saved tools/list response.
# Both go in right after `cd`, under the names it uses.
bring='mkdir -p path/to; cp LICENSE path/to/file; echo '"'"'[{"name": "lookup", "description": "Looks up a word."}]'"'"' > tools.json'
{
    echo 'set -ex'
    awk '$0 == "```bash" {on = 1; next} $0 == "```" {on = 0} on' "$repo/README.md" |
        awk -v bring="$bring" '{print} $0 == "cd '$name'" {print bring}'
    # Not GitHub's main: the README's clone address has to be the one replaced above.
    echo "test \"\$(git rev-parse HEAD)\" = $(git -C "$repo" rev-parse HEAD)"
} > "$work/commands.sh"

# If the README's layout changes, fail here instead of passing on nothing.
for expected in 'git clone ' 'tools.json' "python -m $name.demo path/to/file" \
                'python tests/test_winnow.py' "python -m $name.pins check"; do
    grep -qF -- "$expected" "$work/commands.sh" || { echo "found no '$expected' in the README"; exit 1; }
done

cd "$work"
bash commands.sh
echo "The README's command blocks ran."
