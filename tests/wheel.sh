#!/usr/bin/env bash
# Builds the wheel from the last commit, or takes the wheel or source archive that you name,
# installs it alone in a new environment, and uses it from an empty folder, so nothing can
# come from this checkout. pip needs the network once, to get setuptools for the build. On
# Windows it runs in Git's bash.
set -euo pipefail

repo=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
bin=venv/bin
if command -v cygpath > /dev/null; then      # Git's bash on Windows
    repo=$(cygpath -m "$repo") bin=venv/Scripts
    windows_work=$(cygpath -m "$work")      # C:/..., which programs outside this shell understand
fi
mkdir "$work/source" "$work/empty"
git -C "$repo" archive HEAD | tar -x -C "$work/source"
git -C "$repo" ls-tree -r --name-only HEAD winnow > "$work/files.txt"

python3 -m pip wheel --quiet --no-deps --wheel-dir "$work" "${1:-$work/source}"
python3 -m venv "$work/venv"
"$work/$bin/python" -m pip install --quiet --no-index "$work"/winnow_mcp-*.whl
PATH="$work/$bin:$PATH"
cd "$work/empty"

python --version
echo "What's in it:"
python - "${windows_work:-$work}" <<'PY'
import glob, importlib.metadata, pathlib, sys, zipfile
import winnow

work = pathlib.Path(sys.argv[1])
names = zipfile.ZipFile(glob.glob(str(work / "*.whl"))[0]).namelist()
files = (work / "files.txt").read_text().split()
missing = set(files) - set(names)
extra = {name for name in names if ".dist-info/" not in name} - set(files)
assert not missing and not extra, f"missing {missing}, extra {extra}"
assert sum(name.endswith("LICENSE") or name.endswith("UNICODE-LICENSE.txt")
           for name in names if ".dist-info/licenses/" in name) == 2, "a license is missing"
assert (work / "venv").resolve() in pathlib.Path(winnow.__file__).resolve().parents, winnow.__file__
about = importlib.metadata.metadata("winnow-mcp")
assert about["Version"] == winnow.__version__ and not importlib.metadata.requires("winnow-mcp")
print(f"  {len(files)} files, version {about['Version']}, no dependencies")
PY

echo "The server lists its tools:"
printf '%s\n' \
    '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"wheel","version":"1"}}}' \
    '{"jsonrpc":"2.0","method":"notifications/initialized"}' \
    '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' | winnow-mcp 2> log.txt | tail -n 1 > tools.json
python -c 'import json; print("  " + ", ".join(t["name"] for t in json.load(open("tools.json"))["result"]["tools"]))' |
    tr -d '\r' | grep -x '  compact_document, compact_text, scan_for_injection, estimate_tokens'

echo "Its tools can be approved, and a change needs approval:"
python "$repo/tests/at_a_terminal.py" approve winnow-pins approve tools.json --pins pins > approved.txt
winnow-pins check tools.json --pins pins
sed 's/Markdown/markdown/' tools.json > changed.json
status=0; winnow-pins check changed.json --pins pins > changed.txt || status=$?
test "$status" = 1 && grep '^CHANGED' changed.txt

echo "They can be checked straight from the server, too:"
winnow-live --pins pins --yes -- winnow-mcp | grep '4 unchanged, 0 changed, 0 new'

echo "The guard passes a call on if the tool is approved, and only then:"
call='{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"estimate_tokens","arguments":{"text":"hello"}}}'
echo "$call" | winnow-guard --pins pins --save held.json -- winnow-mcp 2>> log.txt | grep 'rough estimate'
echo "$call" | winnow-guard --pins none --save held.json -- winnow-mcp 2>> log.txt | grep "didn't pass this call on"

echo "It can put the guard in front of a server in a client's config, and that works from there:"
echo '{"mcpServers": {"docs": {"command": "winnow-mcp"}}}' > config.json
winnow-guard-setup config.json --pins guarded --write > setup.txt
grep -q '"command": "winnow-mcp"' config.json.before-winnow
winnow-live --config config.json --pins seen --yes | grep '0 unchanged, 0 changed, 0 new'
mkdir -p guarded && python "$repo/tests/at_a_terminal.py" approve winnow-pins approve tools.json --pins guarded/docs > approved.txt
status=0; winnow-live --config config.json --pins seen --yes > seen.txt || status=$?
test "$status" = 1 && grep '0 unchanged, 0 changed, 4 new' seen.txt     # it ends with 1, since they need approval

echo "The demos run:"
python -m winnow.demo | grep 'HIGH risk'
python -m winnow.change_demo | grep '^CHANGED send_invoice'
python -m winnow.guard_demo | grep 'the new description is in none of them'
