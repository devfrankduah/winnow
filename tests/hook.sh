#!/usr/bin/env bash
# Commits to a new repository that has the pre-commit hook from docs/rug-pulls.md, set to
# this checkout's last commit. PRE_COMMIT is how to run pre-commit, if it isn't installed.
set -euo pipefail

repo=$(cd "$(dirname "$0")/.." && pwd)
read -r -a pre_commit <<< "${PRE_COMMIT:-pre-commit}"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export PRE_COMMIT_HOME="$work/cache"
commit() { git -c user.name=test -c user.email=test@example.com commit --quiet --message "$1" > said.txt 2>&1; }

git init --quiet "$work/project"
cd "$work/project"
{
    echo "repos:"
    sed -n '/^- repo: .*winnow$/,/^```$/p' "$repo/docs/rug-pulls.md" | sed '$d' |
        sed "s|https://github.com/devfrankduah/winnow|$repo|; s|<commit>|$(git -C "$repo" rev-parse HEAD)|"
} > .pre-commit-config.yaml
cat .pre-commit-config.yaml
echo said.txt > .gitignore
echo '[{"name": "lookup", "description": "Looks up a word."}]' > tools.json
PYTHONPATH="$repo" python3 "$repo/tests/at_a_terminal.py" approve python3 -m winnow.pins approve tools.json --pins pins
"${pre_commit[@]}" install

echo "A commit goes through while the tools are as approved:"
git add --all
commit "approved" || { cat said.txt; exit 1; }
git log --format='  %s'

echo "It's refused when a tool has changed:"
sed -i.old 's/word/file/' tools.json && rm tools.json.old
git add --all
if commit "changed"; then echo "it went through"; exit 1; fi
grep '^CHANGED lookup' said.txt

echo "And when an approval is gone, though no file that's left has changed:"
git reset --quiet --hard
git rm --quiet -r pins
if commit "no pins"; then echo "it went through"; exit 1; fi
grep '^NEW lookup' said.txt
